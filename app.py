import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from werkzeug.security import check_password_hash, generate_password_hash

from tracker.data_store import DataStore
from tracker.leetcode_client import LeetCodeClient
from tracker.recommender import Recommender
from tracker.sample_problems import PROBLEMS


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "progress.db"

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key")

login_manager = LoginManager(app)
login_manager.login_view = "login"

store = DataStore(str(DB_PATH))
recommender = Recommender(PROBLEMS)


class User(UserMixin):
    def __init__(self, user_id: int, username: str, password_hash: str) -> None:
        self.id = str(user_id)
        self.username = username
        self.password_hash = password_hash


def topic_catalog() -> list:
    topics = {topic for problem in PROBLEMS for topic in problem["topics"]}
    return sorted(topics)


def verify_password(stored_hash: str, candidate: str) -> bool:
    # Support both Werkzeug hashes and the legacy SHA256 hash used for the default demo user.
    if stored_hash.startswith("pbkdf2:"):
        return check_password_hash(stored_hash, candidate)
    if len(stored_hash) == 64:
        return stored_hash == hashlib.sha256(candidate.encode()).hexdigest()
    return False


@login_manager.user_loader
def load_user(user_id: str):
    row = store.get_user_by_id(int(user_id))
    if row:
        return User(row["id"], row["username"], row["password_hash"])
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        if not username or not password:
            flash("Username and password are required.", "error")
        else:
            password_hash = generate_password_hash(password)
            try:
                user_id = store.create_user(username=username, password_hash=password_hash)
            except sqlite3.IntegrityError:
                flash("Username already exists. Pick another.", "error")
            else:
                login_user(User(user_id, username, password_hash))
                flash("Account created.", "success")
                return redirect(url_for("dashboard"))
    return render_template("auth_register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        row = store.get_user_by_username(username)
        if row and verify_password(row["password_hash"], password):
            login_user(User(row["id"], row["username"], row["password_hash"]))
            flash("Welcome back!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials.", "error")
    return render_template("auth_login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Signed out.", "success")
    return redirect(url_for("login"))


@app.route("/", methods=["GET"])
@login_required
def dashboard():
    user_id = int(current_user.id)
    solves = store.list_solves(user_id=user_id)
    topic_stats = store.topic_summary(user_id=user_id)
    difficulty_stats = store.difficulty_breakdown(user_id=user_id)
    weaknesses = recommender.topic_weakness(topic_stats, topic_catalog())[:6]
    recommendations = recommender.recommend(solves, topic_stats)
    return render_template(
        "dashboard.html",
        solves=solves,
        topic_stats=topic_stats,
        difficulty_stats=difficulty_stats,
        weaknesses=weaknesses,
        recommendations=recommendations,
        topics=topic_catalog(),
    )


@app.route("/add", methods=["GET", "POST"])
@login_required
def add_solve():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        difficulty = request.form.get("difficulty", "")
        selected_topics = request.form.getlist("topics")
        custom_topics = [
            t.strip() for t in request.form.get("custom_topics", "").split(",") if t.strip()
        ]
        topics = selected_topics + custom_topics
        source_url = request.form.get("source_url", "").strip()
        if not title:
            flash("Title is required.", "error")
        else:
            try:
                store.add_solve(
                    title=title,
                    difficulty=difficulty,
                    topics=topics,
                    source_url=source_url,
                    user_id=int(current_user.id),
                )
                flash("Solve logged!", "success")
                return redirect(url_for("dashboard"))
            except ValueError as exc:
                flash(str(exc), "error")

    return render_template("add_solve.html", topics=topic_catalog())


@app.route("/sync", methods=["POST"])
@login_required
def sync_leetcode():
    username = request.form.get("lc_username", "").strip()
    session_cookie = request.form.get("lc_session", "").strip() or os.environ.get("LEETCODE_SESSION")
    limit = int(request.form.get("limit", "10"))
    if not username:
        flash("LeetCode username is required to sync.", "error")
        return redirect(url_for("dashboard"))
    client = LeetCodeClient(session_cookie=session_cookie)
    try:
        solves = client.fetch_and_enrich_recent(username=username, limit=limit)
        added = store.bulk_add_solves(user_id=int(current_user.id), solves=solves)
        flash(f"Synced {added} problems from LeetCode.", "success")
    except Exception as exc:
        flash(f"Sync failed: {exc}", "error")
    return redirect(url_for("dashboard"))


@app.get("/api/solves")
@login_required
def api_solves():
    user_id = int(current_user.id)
    return jsonify({"solves": store.list_solves(user_id=user_id)})


@app.post("/api/solves")
@login_required
def api_add_solve():
    payload = request.get_json(force=True, silent=True) or {}
    title = (payload.get("title") or "").strip()
    difficulty = payload.get("difficulty") or "Medium"
    topics = payload.get("topics") or []
    source_url = payload.get("source_url") or ""
    if not title or not topics:
        return jsonify({"error": "title and topics are required"}), 400
    try:
        store.add_solve(
            title=title,
            difficulty=difficulty,
            topics=topics,
            source_url=source_url,
            user_id=int(current_user.id),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"status": "ok"})


@app.get("/api/recommendations")
@login_required
def api_recommendations():
    user_id = int(current_user.id)
    solves = store.list_solves(user_id=user_id)
    topic_stats = store.topic_summary(user_id=user_id)
    recs = recommender.recommend(solves, topic_stats)
    return jsonify({"recommendations": recs})


@app.get("/api/topics")
@login_required
def api_topics():
    user_id = int(current_user.id)
    return jsonify(
        {
            "topic_stats": store.topic_summary(user_id=user_id),
            "difficulty_breakdown": store.difficulty_breakdown(user_id=user_id),
        }
    )


@app.template_filter("dt")
def format_dt(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return value


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
