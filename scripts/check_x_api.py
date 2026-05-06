#!/usr/bin/env python3
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ENV_FILE = Path.home() / ".config/x-digest/x-api.env"


def load_token() -> str:
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith("X_BEARER_TOKEN="):
                os.environ.setdefault("X_BEARER_TOKEN", line.split("=", 1)[1].strip())
    token = os.environ.get("X_BEARER_TOKEN")
    if not token:
        raise SystemExit(f"Missing X_BEARER_TOKEN in {ENV_FILE}")
    return token


def get_json(url: str, token: str):
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "x-digest-api-check/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as err:
        body = err.read().decode(errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return err.code, parsed


def main() -> int:
    token = load_token()

    usage_status, usage = get_json("https://api.x.com/2/usage/tweets", token)
    print(f"usage_status={usage_status}")
    print(json.dumps(usage, indent=2, sort_keys=True))

    params = urllib.parse.urlencode({"usernames": "swyx", "user.fields": "id,name,username"})
    lookup_status, lookup = get_json(f"https://api.x.com/2/users/by?{params}", token)
    print(f"user_lookup_status={lookup_status}")
    print(json.dumps(lookup, indent=2, sort_keys=True))

    if lookup_status == 402 and lookup.get("title") == "CreditsDepleted":
        print(
            "\nDiagnosis: token and project are reachable, but X API prepaid "
            "credits are depleted. Add credits or enable auto-recharge in "
            "https://console.x.com before running the digest."
        )
        return 1
    return 0 if usage_status == 200 and lookup_status == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
