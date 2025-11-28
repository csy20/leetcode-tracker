import hashlib
import json
import os
import sqlite3
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple


DIFFICULTY_WEIGHTS = {"Easy": 1, "Medium": 2, "Hard": 3}


class DataStore:
    """SQLite-backed storage for users and solved problems."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS solves (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    topics TEXT NOT NULL,
                    source_url TEXT,
                    solved_at TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
                """
            )
            # Backfill user_id column for older DBs if needed.
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(solves)")}
            if "user_id" not in columns:
                conn.execute("ALTER TABLE solves ADD COLUMN user_id INTEGER DEFAULT 1")
                conn.execute("UPDATE solves SET user_id = 1 WHERE user_id IS NULL")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS solves_user_title_idx
                ON solves(user_id, title)
                """
            )
            self._ensure_default_user(conn)
            conn.commit()

    def _ensure_default_user(self, conn: sqlite3.Connection) -> None:
        """Create a default user for legacy data and quick starts."""
        exists = conn.execute("SELECT id FROM users WHERE username = ?", ("demo",)).fetchone()
        if exists:
            return
        fallback_hash = hashlib.sha256("demo-password".encode()).hexdigest()
        conn.execute(
            """
            INSERT INTO users (username, password_hash, created_at)
            VALUES (?, ?, ?)
            """,
            ("demo", fallback_hash, datetime.utcnow().isoformat()),
        )

    def create_user(self, username: str, password_hash: str) -> int:
        username = username.strip().lower()
        if not username:
            raise ValueError("Username is required.")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO users (username, password_hash, created_at)
                VALUES (?, ?, ?)
                """,
                (username, password_hash, datetime.utcnow().isoformat()),
            )
            conn.commit()
            return cur.lastrowid

    def get_user_by_username(self, username: str) -> Optional[sqlite3.Row]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash FROM users WHERE username = ?",
                (username.strip().lower(),),
            ).fetchone()
        return row

    def get_user_by_id(self, user_id: int) -> Optional[sqlite3.Row]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        return row

    def add_solve(
        self,
        title: str,
        difficulty: str,
        topics: Iterable[str],
        source_url: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> None:
        difficulty = difficulty.title()
        if difficulty not in DIFFICULTY_WEIGHTS:
            raise ValueError(f"Unsupported difficulty '{difficulty}'.")
        topic_list = [t.strip() for t in topics if t.strip()]
        if not topic_list:
            raise ValueError("At least one topic is required.")
        if user_id is None:
            raise ValueError("user_id is required.")
        payload = (
            title.strip(),
            difficulty,
            json.dumps(topic_list),
            source_url or "",
            datetime.utcnow().isoformat(),
            user_id,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO solves (title, difficulty, topics, source_url, solved_at, user_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                payload,
            )
            conn.commit()

    def list_solves(self, user_id: int, limit: Optional[int] = None) -> List[Dict]:
        query = "SELECT id, title, difficulty, topics, source_url, solved_at FROM solves WHERE user_id = ? ORDER BY datetime(solved_at) DESC"
        if limit:
            query += " LIMIT ?"
            params: Tuple = (user_id, limit)
        else:
            params = (user_id,)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        results = []
        for rid, title, difficulty, topics, url, solved_at in rows:
            results.append(
                {
                    "id": rid,
                    "title": title,
                    "difficulty": difficulty,
                    "topics": json.loads(topics),
                    "source_url": url,
                    "solved_at": solved_at,
                }
            )
        return results

    def solved_titles(self, user_id: int) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT title FROM solves WHERE user_id = ?", (user_id,)).fetchall()
        return [r["title"] for r in rows]

    def topic_summary(self, user_id: int) -> Dict[str, Dict[str, int]]:
        """Return counts and weighted score per topic."""
        stats: Dict[str, Dict[str, int]] = {}
        for solve in self.list_solves(user_id=user_id):
            weight = DIFFICULTY_WEIGHTS.get(solve["difficulty"], 1)
            for topic in solve["topics"]:
                bucket = stats.setdefault(topic, {"count": 0, "weight": 0})
                bucket["count"] += 1
                bucket["weight"] += weight
        return stats

    def difficulty_breakdown(self, user_id: int) -> Dict[str, int]:
        counts = {d: 0 for d in DIFFICULTY_WEIGHTS}
        for solve in self.list_solves(user_id=user_id):
            counts[solve["difficulty"]] = counts.get(solve["difficulty"], 0) + 1
        return counts

    def bulk_add_solves(self, user_id: int, solves: Iterable[Dict]) -> int:
        """Add many solves; skips duplicates via UNIQUE index on (user_id, title)."""
        inserted = 0
        with self._connect() as conn:
            for solve in solves:
                topic_list = solve.get("topics", [])
                if not topic_list:
                    continue
                try:
                    before = conn.total_changes
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO solves (title, difficulty, topics, source_url, solved_at, user_id)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            solve["title"].strip(),
                            solve.get("difficulty", "Medium").title(),
                            json.dumps(topic_list),
                            solve.get("source_url", ""),
                            solve.get("solved_at") or datetime.utcnow().isoformat(),
                            user_id,
                        ),
                    )
                    inserted += conn.total_changes - before
                except sqlite3.IntegrityError:
                    continue
            conn.commit()
        return inserted
