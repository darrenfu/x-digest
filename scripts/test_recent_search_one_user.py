#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ENV_FILE = Path.home() / ".config/x-digest/x-api.env"
POST_READ_COST_USD = 0.005

TOPIC_QUERY = (
    '("Claude Code" OR "context engineering" OR MCP OR subagent OR '
    '"agent skill" OR "coding agent" OR harness OR eval)'
)


def load_token() -> str:
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith("X_BEARER_TOKEN="):
                os.environ.setdefault("X_BEARER_TOKEN", line.split("=", 1)[1].strip())
    token = os.environ.get("X_BEARER_TOKEN")
    if not token:
        raise SystemExit(f"Missing X_BEARER_TOKEN in {ENV_FILE}")
    return token


def get_json(path: str, token: str, params: dict) -> tuple[int, dict]:
    query = urllib.parse.urlencode(params)
    url = f"https://api.x.com/2{path}?{query}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "x-digest-recent-search-smoke/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        body = err.read().decode(errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return err.code, parsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test one-user X recent search.")
    parser.add_argument("--handle", default="swyx")
    parser.add_argument("--max-results", type=int, default=10)
    args = parser.parse_args()

    token = load_token()
    query = f"from:{args.handle} {TOPIC_QUERY} -is:retweet -is:reply"
    params = {
        "query": query,
        "max_results": max(10, min(args.max_results, 100)),
        "tweet.fields": "created_at,public_metrics,referenced_tweets,note_tweet",
        "expansions": "author_id",
        "user.fields": "id,name,username",
    }
    status, payload = get_json("/tweets/search/recent", token, params)
    print(f"status={status}")
    print(f"query={query}")

    if status != 200:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 1

    posts = payload.get("data", [])
    print(f"returned_posts={len(posts)}")
    print(f"estimated_post_read_cost=${len(posts) * POST_READ_COST_USD:.4f}")

    users = {
        user["id"]: user
        for user in payload.get("includes", {}).get("users", [])
    }
    for post in posts:
        user = users.get(post.get("author_id"), {})
        metrics = post.get("public_metrics", {})
        text = post.get("note_tweet", {}).get("text") or post.get("text", "")
        text = " ".join(text.split())
        if len(text) > 220:
            text = text[:217].rsplit(" ", 1)[0] + "..."
        print(
            f"- {post.get('created_at')} @{user.get('username', args.handle)} "
            f"{post['id']} likes={metrics.get('like_count', 0)} text={text}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
