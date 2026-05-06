#!/usr/bin/env python3
"""
Delta collector for a Claude Code / agent-skills X digest.

Uses the official X API v2 with app Bearer Token auth. Credentials are read from:
1. process environment
2. --env-file, if present

Required:
  X_BEARER_TOKEN=...
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_HANDLES_FILE = PROJECT_DIR / "config/claudecode-influencer.md"
DEFAULT_OUTPUT_DIR = Path(
    "/Users/macmini-dofu/Library/CloudStorage/GoogleDrive-darrenfu.us@gmail.com/"
    "My Drive/hermes/digest-agent-from-X"
)
DEFAULT_STATE_FILE = DEFAULT_OUTPUT_DIR / ".claude-code-x-digest-state.json"
DEFAULT_ENV_FILE = Path.home() / ".config/x-digest/x-api.env"
DEFAULT_LEARNED_TERMS_FILE = PROJECT_DIR / "config/learned-topic-terms.md"
DEFAULT_TOPIC_PROMPT_FILE = PROJECT_DIR / "prompts/topic-term-improvement.md"

API_BASE = "https://api.x.com/2"
FALLBACK_API_BASE = "https://api.twitter.com/2"
RECENT_SEARCH_QUERY_LIMIT = 512
POST_READ_COST_USD = 0.005

TOPIC_TERMS = [
    '"Claude Code"',
    '"context engineering"',
    '"context pointers"',
    'MCP',
    'subagent',
    '"agent skill"',
    '"coding agent"',
    'harness',
    'eval',
    'agents.md',
    'claude.md',
    '"model context protocol"',
]

PRIMARY_SIGNALS = {
    "claude code": "Claude Code",
    "claude-code": "Claude Code",
    "claude_code": "Claude Code",
    "coding agent": "Coding agents",
    "coding agents": "Coding agents",
    "agentic coding": "Coding agents",
    "software engineering agent": "Coding agents",
    "software engineering agents": "Coding agents",
    "subagent": "Agent skills",
    "subagents": "Agent skills",
    "agent skill": "Agent skills",
    "agent skills": "Agent skills",
    "context engineering": "Context engineering",
    "context pointers": "Context engineering",
    "mcp": "Harnesses, Evals, Tooling",
    "model context protocol": "Harnesses, Evals, Tooling",
    "agents.md": "Agent skills",
    "claude.md": "Claude Code",
}

CONTEXTUAL_PATTERNS = [
    (re.compile(r"\b(agent|agents|claude|coding agent|coding agents)\b.*\b(eval|evals|evaluation|harness|benchmark|benchmarks)\b", re.I), "Harnesses, Evals, Tooling"),
    (re.compile(r"\b(eval|evals|evaluation|harness|benchmark|benchmarks)\b.*\b(agent|agents|claude|coding agent|coding agents)\b", re.I), "Harnesses, Evals, Tooling"),
    (re.compile(r"\b(agent|agents|claude|claude code|coding)\b.*\b(prompt|prompts|prompting|context window|context management)\b", re.I), "Context Engineering / Prompting"),
    (re.compile(r"\b(prompt|prompts|prompting|context window|context management)\b.*\b(agent|agents|claude|claude code|coding)\b", re.I), "Context Engineering / Prompting"),
    (re.compile(r"\b(tool use|tool calling|tools)\b.*\b(agent|agents|claude|claude code|coding)\b", re.I), "Harnesses, Evals, Tooling"),
    (re.compile(r"\b(agent|agents|claude|claude code|coding)\b.*\b(tool use|tool calling|tools)\b", re.I), "Harnesses, Evals, Tooling"),
    (re.compile(r"\b(hook|hooks|slash command|slash commands|memory|skills)\b.*\b(claude|agent|agents|coding)\b", re.I), "Claude Code / Agent Skills"),
]

SECTION_ORDER = [
    "Top Signals",
    "Claude Code / Agent Skills",
    "Context Engineering / Prompting",
    "Harnesses, Evals, Tooling",
    "Watchlist",
]

EDUCATIONAL_SIGNALS = [
    (label, re.compile(pattern, re.I))
    for label, pattern in [
        ("how-to", r"\bhow to\b"),
        ("guide", r"\bguide\b"),
        ("tutorial", r"\btutorial\b"),
        ("walkthrough", r"\bwalkthrough\b"),
        ("pattern", r"\bpattern\b"),
        ("recipe", r"\brecipe\b"),
        ("example", r"\bexample\b"),
        ("concept", r"\bconcept\b"),
        ("principle", r"\bprinciple\b"),
        ("tip", r"\btip\b"),
        ("lesson", r"\blesson\b"),
        ("usage guidance", r"\buse\b"),
        ("usage guidance", r"\busing\b"),
        ("avoidance guidance", r"\bavoid\b"),
        ("explanation", r"\bbecause\b"),
        ("explanation", r"\bwhy\b"),
        ("conditional guidance", r"\bwhen\b"),
        ("tradeoff", r"\btrade-?off\b"),
        ("benchmark", r"\bbenchmark\b"),
        ("eval", r"\beval\b"),
        ("harness", r"\bharness\b"),
        ("prompting", r"\bprompt\b"),
        ("context", r"\bcontext\b"),
        ("workflow", r"\bworkflow:\b"),
        ("checklist", r"\bchecklist\b"),
        ("codebase", r"\bcodebase\b"),
        ("release", r"\brelease(d)?\b"),
        ("open source", r"\bopen[- ]?sourc(ed|e)\b"),
        ("new technical artifact", r"\bnew\b.*\b(feature|tool|model|api|release)\b"),
    ]
]

NON_INFORMATIVE_PATTERNS = [
    re.compile(pattern, re.I)
    for pattern in [
        r"\bsee you\b",
        r"\bsee y'all\b",
        r"\bsee you all\b",
        r"\blooking forward\b",
        r"\bexcited to\b",
        r"\bcan't wait\b",
        r"\bjoin me\b",
        r"\bcome (see|join|hang)\b",
        r"\bsoon\b",
        r"\bstay tuned\b",
        r"\bannouncements? (ahead|soon|coming)\b",
        r"\bwill be recorded\b",
        r"\beverything will be recorded\b",
        r"\buploaded\b",
        r"\bconference\b",
        r"\bworkshop\b",
        r"\btalk\b",
        r"\bpanel\b",
    ]
]


@dataclass(frozen=True)
class SourceAccount:
    handle: str
    name: str


@dataclass(frozen=True)
class SearchQuery:
    query_id: str
    query: str
    handles: list[str]


@dataclass
class DigestItem:
    section: str
    handle: str
    author_name: str
    tweet_id: str
    created_at: str
    text: str
    metrics: dict
    score: int
    matched_signals: list[str]

    @property
    def url(self) -> str:
        return f"https://x.com/{self.handle}/status/{self.tweet_id}"


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_iso(value: str) -> dt.datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def iso_z(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_accounts(path: Path) -> list[SourceAccount]:
    text = path.read_text()
    accounts: list[SourceAccount] = []
    for line in text.splitlines():
        match = re.match(r"\s*@([A-Za-z0-9_]{1,15})\s*(?:[—-]\s*(.*))?$", line)
        if not match:
            continue
        handle = match.group(1)
        name = (match.group(2) or handle).strip()
        accounts.append(SourceAccount(handle=handle, name=name))
    if not accounts:
        raise RuntimeError(f"No X handles found in {path}")
    return accounts


def topic_query() -> str:
    return "(" + " OR ".join(TOPIC_TERMS) + ")"


def normalize_topic_term(term: str) -> str:
    term = term.strip().strip('"').strip("'").lower()
    term = re.sub(r"\s+", " ", term)
    return term


def format_query_term(term: str) -> str:
    if re.search(r"\s", term) or "." in term or "-" in term:
        return f'"{term}"'
    return term


def load_learned_topic_terms(path: Path) -> list[str]:
    if not path.exists():
        return []
    terms: list[str] = []
    for line in path.read_text().splitlines():
        match = re.search(r"`([^`]+)`", line)
        if not match:
            continue
        term = normalize_topic_term(match.group(1))
        if term and term not in terms:
            terms.append(term)
    return terms


def effective_topic_terms(learned_terms_file: Path | None = None) -> list[str]:
    terms = [normalize_topic_term(term) for term in TOPIC_TERMS]
    if learned_terms_file:
        for term in load_learned_topic_terms(learned_terms_file):
            if term not in terms:
                terms.append(term)
    return [format_query_term(term) for term in terms]


def topic_query_for_terms(terms: list[str]) -> str:
    return "(" + " OR ".join(terms) + ")"


def build_search_query(handles: list[str], terms: list[str] | None = None) -> str:
    terms = terms or effective_topic_terms()
    handle_clause = "(" + " OR ".join(f"from:{handle}" for handle in handles) + ")"
    return f"{handle_clause} {topic_query_for_terms(terms)} -is:retweet -is:reply"


def query_id_for(query: str) -> str:
    return hashlib.sha256(query.encode()).hexdigest()[:16]


def plan_search_queries(accounts: list[SourceAccount], terms: list[str] | None = None) -> list[SearchQuery]:
    terms = terms or effective_topic_terms()
    queries: list[SearchQuery] = []
    current: list[str] = []
    for account in accounts:
        candidate = current + [account.handle]
        if len(build_search_query(candidate, terms)) <= RECENT_SEARCH_QUERY_LIMIT:
            current = candidate
            continue
        if not current:
            raise RuntimeError(f"Single handle query exceeds X search limit: @{account.handle}")
        query = build_search_query(current, terms)
        queries.append(SearchQuery(query_id=query_id_for(query), query=query, handles=current))
        current = [account.handle]
    if current:
        query = build_search_query(current, terms)
        queries.append(SearchQuery(query_id=query_id_for(query), query=query, handles=current))
    return queries


def load_state(path: Path) -> dict:
    if not path.exists():
        return {"seen_tweet_ids": []}
    return json.loads(path.read_text())


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def first_run_start(now: dt.datetime) -> dt.datetime:
    # Delta-only behavior still needs a bootstrap window. For first run, collect
    # the previous local calendar day through the current run boundary.
    local_tz = dt.datetime.now().astimezone().tzinfo
    local_now = now.astimezone(local_tz)
    previous_day = (local_now - dt.timedelta(days=1)).date()
    local_start = dt.datetime.combine(previous_day, dt.time.min, tzinfo=local_tz)
    return local_start.astimezone(dt.timezone.utc)


def api_get(path: str, bearer_token: str, params: dict | None = None, retries: int = 4) -> dict:
    query = urllib.parse.urlencode(params or {}, doseq=True)
    last_error: Exception | None = None
    for base in (API_BASE, FALLBACK_API_BASE):
        url = f"{base}{path}"
        if query:
            url += f"?{query}"
        for attempt in range(retries):
            request = urllib.request.Request(
                url,
                headers={
                    "Authorization": f"Bearer {bearer_token}",
                    "User-Agent": "x-digest-collector/1.0",
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as err:
                body = err.read().decode(errors="replace")
                if err.code == 404 and base == API_BASE:
                    last_error = RuntimeError(f"X API 404 from {base}: {body[:240]}")
                    break
                if err.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                    wait = int(err.headers.get("x-rate-limit-reset", "0") or "0") - int(time.time())
                    time.sleep(max(5, min(wait, 60)) if err.code == 429 else 2 + attempt * 3)
                    continue
                if err.code == 402 and "CreditsDepleted" in body:
                    raise RuntimeError(
                        "X API credits are depleted. The token is valid, but the "
                        "Developer Console account needs prepaid API credits or "
                        "auto-recharge before timeline/user requests will run. "
                        f"Raw response: {body[:500]}"
                    ) from err
                raise RuntimeError(f"X API HTTP {err.code}: {body[:500]}") from err
            except Exception as err:
                last_error = err
                if attempt + 1 < retries:
                    time.sleep(2 + attempt * 3)
                    continue
                break
    raise RuntimeError(str(last_error) if last_error else "X API request failed")


def batched(values: list[SourceAccount], size: int) -> Iterable[list[SourceAccount]]:
    for index in range(0, len(values), size):
        yield values[index : index + size]


def resolve_users(accounts: list[SourceAccount], bearer_token: str) -> tuple[dict[str, dict], list[str]]:
    users: dict[str, dict] = {}
    errors: list[str] = []
    by_handle = {account.handle.lower(): account for account in accounts}
    for batch in batched(accounts, 100):
        usernames = ",".join(account.handle for account in batch)
        data = api_get(
            "/users/by",
            bearer_token,
            {
                "usernames": usernames,
                "user.fields": "id,name,username",
            },
        )
        for user in data.get("data", []):
            users[user["username"].lower()] = user
        for error in data.get("errors", []):
            errors.append(f"user lookup: {error.get('value') or error.get('detail') or error}")
    for handle in by_handle:
        if handle not in users:
            errors.append(f"user lookup: @{by_handle[handle].handle} not returned by API")
    return users, errors


def users_from_state(accounts: list[SourceAccount], state: dict) -> tuple[dict[str, dict], list[SourceAccount]]:
    cached = state.get("users", {})
    users: dict[str, dict] = {}
    missing: list[SourceAccount] = []
    for account in accounts:
        record = cached.get(account.handle.lower())
        if record and record.get("id") and record.get("username"):
            users[account.handle.lower()] = record
        else:
            missing.append(account)
    return users, missing


def fetch_user_tweets(user_id: str, bearer_token: str, start: dt.datetime, end: dt.datetime) -> list[dict]:
    tweets: list[dict] = []
    pagination_token = None
    while True:
        params = {
            "max_results": 100,
            "exclude": "retweets,replies",
            "start_time": iso_z(start),
            "end_time": iso_z(end),
            "tweet.fields": "created_at,public_metrics,entities,referenced_tweets,note_tweet",
            "expansions": "author_id",
        }
        if pagination_token:
            params["pagination_token"] = pagination_token
        data = api_get(f"/users/{user_id}/tweets", bearer_token, params)
        tweets.extend(data.get("data", []))
        pagination_token = data.get("meta", {}).get("next_token")
        if not pagination_token:
            break
    return tweets


def fetch_recent_search(
    search: SearchQuery,
    bearer_token: str,
    start: dt.datetime,
    end: dt.datetime,
    since_id: str | None,
) -> tuple[list[dict], dict[str, dict]]:
    tweets: list[dict] = []
    users: dict[str, dict] = {}
    pagination_token = None
    while True:
        params = {
            "query": search.query,
            "max_results": 100,
            "tweet.fields": "created_at,public_metrics,referenced_tweets,note_tweet",
            "expansions": "author_id",
            "user.fields": "id,name,username",
        }
        if since_id:
            params["since_id"] = since_id
        else:
            params["start_time"] = iso_z(start)
            params["end_time"] = iso_z(end)
        if pagination_token:
            params["next_token"] = pagination_token
        data = api_get("/tweets/search/recent", bearer_token, params)
        tweets.extend(data.get("data", []))
        for user in data.get("includes", {}).get("users", []):
            users[user["id"]] = user
        pagination_token = data.get("meta", {}).get("next_token")
        if not pagination_token:
            break
    return tweets, users


def clean_text(text: str) -> str:
    text = re.sub(r"https://t\.co/\S+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_full_text(tweet: dict) -> str:
    note = tweet.get("note_tweet", {})
    if isinstance(note, dict) and note.get("text"):
        return note["text"]
    return tweet.get("text", "")


def classify(text: str) -> tuple[str | None, int, list[str]]:
    lower = text.lower()
    matched: list[str] = []
    category_counts: dict[str, int] = {}
    score = 0

    for signal, category in PRIMARY_SIGNALS.items():
        if signal in lower:
            matched.append(signal)
            category_counts[category] = category_counts.get(category, 0) + 1
            score += 10

    for pattern, category in CONTEXTUAL_PATTERNS:
        if pattern.search(text):
            matched.append(pattern.pattern)
            category_counts[category] = category_counts.get(category, 0) + 1
            score += 6

    if not matched:
        return None, 0, []

    if "claude code" in lower or "claude-code" in lower or "claude.md" in lower:
        section = "Claude Code / Agent Skills"
        score += 8
    elif "context engineering" in lower or "context pointers" in lower or "prompt" in lower or "context window" in lower:
        section = "Context Engineering / Prompting"
    elif "mcp" in lower or "eval" in lower or "harness" in lower or "tool" in lower:
        section = "Harnesses, Evals, Tooling"
    elif "agent" in lower or "skill" in lower or "subagent" in lower:
        section = "Claude Code / Agent Skills"
    else:
        section = max(category_counts.items(), key=lambda item: item[1])[0]

    unique_matches = []
    for item in matched:
        display = item if len(item) < 40 else "contextual pattern"
        if display not in unique_matches:
            unique_matches.append(display)
    return section, score, unique_matches


def summarize(text: str) -> str:
    text = clean_text(text)
    first_sentence = re.split(r"(?<=[.!?])\s+", text)[0]
    candidate = first_sentence if 40 <= len(first_sentence) <= 220 else text
    if len(candidate) > 240:
        candidate = candidate[:237].rsplit(" ", 1)[0] + "..."
    return candidate


def educational_filter(text: str) -> tuple[bool, list[str]]:
    clean = clean_text(text)
    positive = []
    for label, pattern in EDUCATIONAL_SIGNALS:
        if pattern.search(clean) and label not in positive:
            positive.append(label)
    negative = [pattern.pattern for pattern in NON_INFORMATIVE_PATTERNS if pattern.search(clean)]

    # Event/promotional posts need concrete instructional detail to pass. A
    # future workshop announcement that only says content is coming should stay
    # out of the digest even if it mentions Claude Code.
    if negative and not positive:
        return False, ["excluded: announcement/event teaser without actionable detail"]
    if negative and len(positive) < 2:
        return False, ["excluded: mostly event/promo language", *negative[:3]]
    if not positive:
        return False, ["excluded: no educational/informative signal"]
    return True, positive[:3]


def build_item_with_reason(tweet: dict, user: dict, seen: set[str]) -> tuple[DigestItem | None, str | None]:
    tweet_id = tweet["id"]
    if tweet_id in seen:
        return None, "already seen in previous digest"
    if tweet.get("referenced_tweets"):
        # `exclude=retweets,replies` should already handle these, but keep this
        # guard to avoid quote/reply edge cases in API responses.
        ref_types = {ref.get("type") for ref in tweet["referenced_tweets"]}
        if "retweeted" in ref_types or "replied_to" in ref_types:
            return None, "retweet or reply"

    raw_text = get_full_text(tweet)
    section, score, matched = classify(raw_text)
    if not section:
        return None, "no strict topic signal"
    is_educational, educational_signals = educational_filter(raw_text)
    if not is_educational:
        return None, educational_signals[0] if educational_signals else "not educational/informative"

    metrics = tweet.get("public_metrics", {})
    score += min(10, int(metrics.get("like_count", 0)) // 50)
    score += min(8, int(metrics.get("retweet_count", 0)) // 20)
    score += min(4, int(metrics.get("reply_count", 0)) // 20)

    return DigestItem(
        section=section,
        handle=user["username"],
        author_name=user.get("name", user["username"]),
        tweet_id=tweet_id,
        created_at=tweet["created_at"],
        text=clean_text(raw_text),
        metrics=metrics,
        score=score,
        matched_signals=[*matched, *educational_signals],
    ), None


def build_item(tweet: dict, user: dict, seen: set[str]) -> DigestItem | None:
    item, _reason = build_item_with_reason(tweet, user, seen)
    return item


def section_for_top(item: DigestItem, top_threshold: int) -> str:
    if item.score >= top_threshold:
        return "Top Signals"
    return item.section if item.section in SECTION_ORDER else "Watchlist"


def render_markdown(
    items: list[DigestItem],
    start: dt.datetime,
    end: dt.datetime,
    errors: list[str],
    collection_time: dt.datetime,
    stats: dict | None = None,
) -> str:
    title_date = collection_time.astimezone().strftime("%Y-%m-%d")
    lines = [
        f"# Claude Code X Digest - {title_date}",
        "",
        f"Collection window: `{iso_z(start)}` to `{iso_z(end)}`",
        "",
        "Scope: delta collection from the configured X accounts. Original posts only; retweets and replies are excluded at the API layer and checked again during rendering.",
        "",
    ]

    by_section: dict[str, list[DigestItem]] = {section: [] for section in SECTION_ORDER}
    for item in sorted(items, key=lambda value: (value.score, value.created_at), reverse=True):
        by_section[section_for_top(item, top_threshold=24)].append(item)

    for section in SECTION_ORDER:
        lines.extend([f"## {section}", ""])
        section_items = by_section.get(section, [])
        if not section_items:
            lines.append("- No matching posts in this delta window.")
            lines.append("")
            continue
        for item in section_items:
            metrics = item.metrics or {}
            metric_text = (
                f"{metrics.get('like_count', 0)} likes, "
                f"{metrics.get('retweet_count', 0)} reposts, "
                f"{metrics.get('reply_count', 0)} replies, "
                f"{metrics.get('quote_count', 0)} quotes"
            )
            lines.extend(
                [
                    f"- **@{item.handle}** - {summarize(item.text)}",
                    f"  - Link: {item.url}",
                    f"  - Posted: `{item.created_at}` | Metrics: {metric_text} | Score: {item.score}",
                    f"  - Why it matters: relevant to {item.section.lower()} for Claude Code and coding-agent practice.",
                    f"  - Matched signals: {', '.join(item.matched_signals)}",
                    "",
                ]
            )

    lines.extend(["## Collection Notes", ""])
    lines.append(f"- Collected at: `{iso_z(collection_time)}`")
    stats = stats or {}
    lines.append("- Official X API v2 endpoint used for normal collection: `GET /2/tweets/search/recent`.")
    if stats:
        lines.append(f"- Search query chunks: `{stats.get('query_count', 0)}`")
        lines.append(f"- Candidate posts returned by X: `{stats.get('candidate_post_count', 0)}`")
        lines.append(f"- Digest items included after dedupe/validation: `{stats.get('included_post_count', 0)}`")
        lines.append(f"- Candidate posts filtered out: `{stats.get('filtered_post_count', 0)}`")
        estimated_cost = stats.get("estimated_post_read_cost_usd", 0.0)
        lines.append(f"- Estimated post-read cost at $0.005/post: `${estimated_cost:.4f}`")
        reason_counts = stats.get("filtered_reason_counts", {})
        if reason_counts:
            lines.append("- Filter reasons:")
            for reason, count in sorted(reason_counts.items(), key=lambda item: (-item[1], item[0])):
                lines.append(f"  - {reason}: `{count}`")
        learned_terms = stats.get("learned_topic_terms", [])
        if learned_terms:
            lines.append("- Learned topic terms appended for future runs:")
            for term in learned_terms:
                lines.append(f"  - `{term}`")
    lines.append("- Inclusion is strict: a post must match Claude Code, coding-agent, agent-skill, context-engineering, MCP, eval, harness, prompt/context, or tool-use signals.")
    if errors:
        lines.append("- Fetch issues:")
        for error in errors:
            lines.append(f"  - {error}")
    return "\n".join(lines).rstrip() + "\n"


def write_digest(output_dir: Path, content: str, collection_time: dt.datetime) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{collection_time.astimezone().strftime('%Y-%m-%d')}-claude-code-x-digest.md"
    path = output_dir / filename
    if path.exists():
        timestamp = collection_time.astimezone().strftime("%Y-%m-%d-%H%M%S")
        path = output_dir / f"{timestamp}-claude-code-x-digest.md"
    path.write_text(content)
    return path


def load_topic_prompt(path: Path | None) -> str:
    if not path or not path.exists():
        return ""
    return path.read_text()


def extract_candidate_topic_terms(texts: list[str], prompt: str = "") -> list[str]:
    terms: list[str] = []
    prompt_examples = re.findall(r"`([a-z][a-z0-9 ._-]{2,40})`", prompt.lower())
    patterns = [
        r"\bcontext pointers?\b",
        r"\bcontext windows?\b",
        r"\bcontext management\b",
        r"\bcodebase navigation\b",
        r"\bagent harness(?:es)?\b",
        r"\beval harness(?:es)?\b",
        r"\bprompt harness(?:es)?\b",
        r"\btool calling\b",
        r"\btool use\b",
        r"\bslash commands?\b",
        r"\bhooks?\b",
        r"\bmemory\b",
        r"\bskills?\b",
        r"\bskill\\.md\b",
        r"\bagents\\.md\b",
        r"\bmcp\b",
        r"\bmodel context protocol\b",
        r"\bsubagents?\b",
    ]
    for example in prompt_examples:
        normalized = normalize_topic_term(example)
        if normalized and normalized not in {"ai", "coding", "model", "claude", "agent", "context", "prompt"}:
            patterns.append(r"\b" + re.escape(normalized) + r"\b")
    for text in texts:
        clean = clean_text(text).lower()
        for pattern in patterns:
            match = re.search(pattern, clean, re.I)
            if not match:
                continue
            phrase = normalize_topic_term(match.group(0))
            if phrase in {"skill", "skills", "memory", "hook", "hooks"}:
                continue
            if phrase not in terms:
                terms.append(phrase)
    return terms[:12]


def append_learned_topic_terms(path: Path, terms: list[str], source: str, collection_time: dt.datetime) -> list[str]:
    existing = set(load_learned_topic_terms(path))
    existing.update(normalize_topic_term(term) for term in TOPIC_TERMS)
    new_terms = [term for term in terms if normalize_topic_term(term) not in existing]
    if not new_terms:
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        if path.stat().st_size == 0:
            handle.write("# Learned Topic Terms\n\n")
            handle.write("Conservative terms extracted from included/candidate posts. The collector reads this file on future runs.\n\n")
        handle.write(f"\n## {iso_z(collection_time)}\n\n")
        handle.write(f"Source: {source}\n\n")
        for term in new_terms:
            handle.write(f"- `{normalize_topic_term(term)}`\n")
    return new_terms


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect delta X posts for a Claude Code digest.")
    parser.add_argument("--handles-file", type=Path, default=DEFAULT_HANDLES_FILE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--state-file", type=Path, default=DEFAULT_STATE_FILE)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--learned-terms-file", type=Path, default=DEFAULT_LEARNED_TERMS_FILE)
    parser.add_argument("--topic-prompt", type=Path, default=DEFAULT_TOPIC_PROMPT_FILE)
    parser.add_argument(
        "--collection-mode",
        choices=("search", "timeline"),
        default="search",
        help="Use optimized recent search by default; timeline is a costly fallback.",
    )
    parser.add_argument(
        "--min-interval-hours",
        type=float,
        default=0,
        help="Skip collection if the last successful collection was less than this many hours ago.",
    )
    parser.add_argument(
        "--learn-topic-terms",
        action="store_true",
        help="Append conservative agent-harness topic terms extracted from post contents for future runs.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    load_env_file(args.env_file)
    bearer_token = os.environ.get("X_BEARER_TOKEN")
    if not bearer_token:
        print(
            f"Missing X_BEARER_TOKEN. Add it to {args.env_file} or the process environment.",
            file=sys.stderr,
        )
        return 2

    now = utc_now()
    end = now - dt.timedelta(minutes=2)
    state = load_state(args.state_file)
    if args.min_interval_hours > 0 and state.get("last_success_collection_time"):
        last_collection = parse_iso(state["last_success_collection_time"])
        elapsed_hours = (now - last_collection).total_seconds() / 3600
        if elapsed_hours < args.min_interval_hours:
            print(
                "Skipping collection: "
                f"{elapsed_hours:.2f} hours since last success, "
                f"minimum is {args.min_interval_hours:.2f} hours."
            )
            return 0
    if state.get("last_success_end_time"):
        start = parse_iso(state["last_success_end_time"])
    else:
        start = first_run_start(now)

    if start + dt.timedelta(seconds=60) >= end:
        print(f"No delta window to collect: start={iso_z(start)} end={iso_z(end)}")
        return 0

    accounts = load_accounts(args.handles_file)
    errors: list[str] = []
    seen = set(state.get("seen_tweet_ids", []))
    items: list[DigestItem] = []
    stats = {
        "query_count": 0,
        "candidate_post_count": 0,
        "included_post_count": 0,
        "filtered_post_count": 0,
        "filtered_reason_counts": {},
        "learned_topic_terms": [],
        "estimated_post_read_cost_usd": 0.0,
    }
    search_query_state = state.get("search_queries", {})
    updated_query_state = dict(search_query_state)

    if args.collection_mode == "search":
        topic_terms = effective_topic_terms(args.learned_terms_file)
        searches = plan_search_queries(accounts, topic_terms)
        stats["query_count"] = len(searches)
        for search in searches:
            try:
                query_state = search_query_state.get(search.query_id, {})
                tweets, users_by_id = fetch_recent_search(
                    search,
                    bearer_token,
                    start,
                    end,
                    query_state.get("newest_id"),
                )
            except Exception as err:
                print(f"Failed search query {search.query_id}: {err}", file=sys.stderr)
                return 1

            stats["candidate_post_count"] += len(tweets)
            newest_id = query_state.get("newest_id")
            for tweet in tweets:
                tweet_id = tweet["id"]
                if newest_id is None or int(tweet_id) > int(newest_id):
                    newest_id = tweet_id
                user = users_by_id.get(tweet.get("author_id")) or {
                    "username": tweet.get("author_id", "unknown"),
                    "name": tweet.get("author_id", "unknown"),
                }
                item, reason = build_item_with_reason(tweet, user, seen)
                if item:
                    items.append(item)
                else:
                    reason = reason or "filtered"
                    stats["filtered_reason_counts"][reason] = stats["filtered_reason_counts"].get(reason, 0) + 1
            updated_query_state[search.query_id] = {
                "query": search.query,
                "handles": search.handles,
                "newest_id": newest_id,
                "last_success_end_time": iso_z(end),
            }
            time.sleep(0.2)
    else:
        users, missing_accounts = users_from_state(accounts, state)
        if missing_accounts:
            try:
                resolved_users, errors = resolve_users(missing_accounts, bearer_token)
                users.update(resolved_users)
            except Exception as err:
                print(f"Failed to resolve X users: {err}", file=sys.stderr)
                return 1
        account_by_handle = {account.handle.lower(): account for account in accounts}
        stats["query_count"] = len(users)
        for handle_lower, user in users.items():
            try:
                tweets = fetch_user_tweets(user["id"], bearer_token, start, end)
            except Exception as err:
                original = account_by_handle.get(handle_lower)
                errors.append(f"@{original.handle if original else handle_lower}: {err}")
                continue
            stats["candidate_post_count"] += len(tweets)
            for tweet in tweets:
                item, reason = build_item_with_reason(tweet, user, seen)
                if item:
                    items.append(item)
                else:
                    reason = reason or "filtered"
                    stats["filtered_reason_counts"][reason] = stats["filtered_reason_counts"].get(reason, 0) + 1
            time.sleep(0.2)

    stats["included_post_count"] = len(items)
    stats["filtered_post_count"] = sum(stats["filtered_reason_counts"].values())
    stats["estimated_post_read_cost_usd"] = stats["candidate_post_count"] * POST_READ_COST_USD
    learned_candidates: list[str] = []
    if args.learn_topic_terms:
        prompt = load_topic_prompt(args.topic_prompt)
        learned_candidates = extract_candidate_topic_terms([item.text for item in items], prompt)
        if not args.dry_run:
            stats["learned_topic_terms"] = append_learned_topic_terms(
                args.learned_terms_file,
                learned_candidates,
                source="included digest posts",
                collection_time=now,
            )

    content = render_markdown(items, start, end, errors, now, stats)
    if args.dry_run:
        print(content)
        return 0

    output_path = write_digest(args.output_dir, content, now)
    seen.update(item.tweet_id for item in items)
    recent_seen = sorted(seen)[-5000:]
    state.update(
        {
            "last_success_end_time": iso_z(end),
            "last_success_collection_time": iso_z(now),
            "last_output_path": str(output_path),
            "seen_tweet_ids": recent_seen,
            "search_queries": updated_query_state,
        }
    )
    if args.collection_mode == "timeline":
        state["users"] = {handle: users[handle] for handle in sorted(users)}
    save_state(args.state_file, state)
    print(f"Wrote {len(items)} digest items to {output_path}")
    if errors:
        print(f"Completed with {len(errors)} fetch issue(s). See Collection Notes in the digest.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
