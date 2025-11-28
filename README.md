# LeetCode Practice Tracker & Recommender

Track solved LeetCode-style problems, surface weak topics, and get targeted recommendations for what to solve next. Now supports multi-user logins, JSON APIs, and optional LeetCode sync.

## Features
- Multi-user auth (register/login/logout) with per-user solves.
- Log solves with difficulty, topics, and optional source URL.
- Topic coverage and difficulty breakdown to highlight gaps.
- Lightweight recommendation engine that prioritizes problems in weak areas while keeping difficulty near your current average.
- Optional LeetCode sync: pull recent accepted submissions via the public GraphQL API (set `LEETCODE_SESSION` if your profile is private).
- JSON API endpoints for solves, topics, and recommendations.
- Simple Flask UI (dashboard + log form + sync panel), backed by a local SQLite database (`data/progress.db`).
- Curated sample problem bank to get started without API keys.

## Quick start
```bash
cd leetcode-tracker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the app
flask --app app run  # or: python app.py
```
Open http://127.0.0.1:5000 to view the dashboard.

## Usage
- Register/login; each account keeps its own solves and stats.
- Dashboard shows total solves, difficulty mix, weakest topics, recommendations, and the recent log.
- Log a solve via “Log Solve”; pick topics from the curated list or add your own (comma-separated).
- Sync recent submissions from LeetCode (dashboard form). For private profiles, provide your `LEETCODE_SESSION` cookie in the form or as an environment variable.
- Recommendations exclude solved titles and rank problems by (a) topic weakness and (b) closeness to your average difficulty.
- JSON API (authenticated): `GET /api/solves`, `POST /api/solves`, `GET /api/recommendations`, `GET /api/topics`.

## How it works
- **Storage:** `tracker/data_store.py` manages `users` and `solves` tables with JSON-encoded topics.
- **Auth:** `flask_login` handles sessions; passwords are hashed via Werkzeug. A default `demo` user is created for existing databases.
- **Scoring:** `tracker/recommender.py` computes a weakness score per topic relative to your average coverage, then ranks sample problems (`tracker/sample_problems.py`) that hit the weakest areas without jumping too far in difficulty.
- **Templates:** `templates/dashboard.html` and `templates/add_solve.html` render the UI; styles live in `static/style.css`.
- **LeetCode sync:** `tracker/leetcode_client.py` uses LeetCode’s GraphQL endpoint to pull recent accepted submissions and enrich them with topic tags/difficulty.

## Notes
- The app ships with a small built-in problem catalog; you can expand `tracker/sample_problems.py` or swap in an API-backed list.
- Delete `data/progress.db` to reset progress.
- Network access to leetcode.com is required for sync; the app will surface errors if the request fails.
- Legacy/default user (for old DBs): username `demo`, password `demo-password`.
