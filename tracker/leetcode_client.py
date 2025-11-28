import os
from datetime import datetime, timezone
from typing import Dict, List, Optional

import requests


class LeetCodeClient:
    """Minimal GraphQL client to fetch recent submissions and question details."""

    ENDPOINT = "https://leetcode.com/graphql"

    def __init__(self, session_cookie: Optional[str] = None) -> None:
        self.session = requests.Session()
        self.session_cookie = session_cookie or os.environ.get("LEETCODE_SESSION")
        if self.session_cookie:
            self.session.cookies.set("LEETCODE_SESSION", self.session_cookie)
        self.session.headers.update(
            {
                "Referer": "https://leetcode.com",
                "Content-Type": "application/json",
                "User-Agent": "leetcode-practice-tracker/0.1",
            }
        )

    def _post(self, payload: Dict) -> Dict:
        resp = self.session.post(self.ENDPOINT, json=payload, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get("errors"):
            raise RuntimeError(data["errors"][0].get("message", "Unknown LeetCode error"))
        return data.get("data", {})

    def recent_submissions(self, username: str, limit: int = 10) -> List[Dict]:
        payload = {
            "query": """
                query recentAcSubmissions($username: String!, $limit: Int!) {
                    recentAcSubmissionList(username: $username, limit: $limit) {
                        title
                        titleSlug
                        timestamp
                    }
                }
            """,
            "variables": {"username": username, "limit": limit},
        }
        data = self._post(payload)
        return data.get("recentAcSubmissionList", []) or []

    def question_detail(self, title_slug: str) -> Optional[Dict]:
        payload = {
            "query": """
                query questionData($titleSlug: String!) {
                    question(titleSlug: $titleSlug) {
                        title
                        titleSlug
                        difficulty
                        topicTags { name slug }
                    }
                }
            """,
            "variables": {"titleSlug": title_slug},
        }
        data = self._post(payload)
        return data.get("question")

    def fetch_and_enrich_recent(self, username: str, limit: int = 10) -> List[Dict]:
        submissions = self.recent_submissions(username=username, limit=limit)
        enriched = []
        for sub in submissions:
            detail = self.question_detail(sub["titleSlug"])
            topics = [t["name"] for t in detail.get("topicTags", [])] if detail else []
            difficulty = (detail.get("difficulty") if detail else "Medium") if detail else "Medium"
            solved_at = datetime.fromtimestamp(int(sub["timestamp"]), tz=timezone.utc).isoformat()
            enriched.append(
                {
                    "title": sub["title"],
                    "difficulty": difficulty,
                    "topics": topics or ["General"],
                    "source_url": f"https://leetcode.com/problems/{sub['titleSlug']}/",
                    "solved_at": solved_at,
                }
            )
        return enriched

