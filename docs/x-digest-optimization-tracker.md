# X Digest Optimization Tracker

## Goal

Minimize paid X API post reads for the daily Claude Code / agent-skills digest. X charges by post read, so the collector should avoid broad timeline crawling and only retrieve posts likely to be included.

Schedule update: the installed job now runs as a bi-day digest. Launchd wakes the job daily at 5:00 AM, and the collector skips unless at least 36 hours have elapsed since the last successful collection.

## Current Problem

Resolved. The original collector used `GET /2/users/:id/tweets` for every tracked account. Even with `exclude=retweets,replies`, that could return unrelated original posts. At `$0.005 / post read`, daily cost scaled with all original posts from the account list, not with useful digest candidates.

## Target Strategy

Use `GET /2/tweets/search/recent` as the primary collector.

Search query shape:

```text
(from:handle1 OR from:handle2 OR ...) ("Claude Code" OR "context engineering" OR MCP OR subagent OR "agent skill" OR "coding agent" OR harness OR eval) -is:retweet -is:reply
```

Expected result: only candidate posts matching strict digest topics are read.

Second-stage quality filter: after keyword search, include only posts with educational or informative value. Event teasers, conference promotion, "see you soon", "stay tuned", and announcement-only posts are excluded unless they contain concrete technical guidance or enough instructional detail.

Self-improvement loop: scheduled runs load `prompts/topic-term-improvement.md`, extract conservative agent-harness topic terms from included posts, append accepted terms to `config/learned-topic-terms.md`, and include those terms in future X recent-search queries.

## Implementation Plan

1. [x] Validate one-user recent search before changing the production collector.
   - Use one handle, likely `swyx` or `bcherny`.
   - Query strict keywords.
   - Confirm X API accepts the query syntax.
   - Confirm response includes `created_at`, `author_id`, `public_metrics`, `referenced_tweets`, and full text or note text.
   - Record number of posts returned and estimated read cost.

2. [x] Add query planner.
   - Chunk handles under X recent-search query limit.
   - Chunk topic terms if needed.
   - Produce deterministic query IDs for state tracking.

3. [x] Add per-query delta state.
   - Store `since_id` per query ID.
   - Store seen post IDs as a second dedupe guard.
   - Only advance state after successful digest write.

4. [x] Switch production collector to recent search by default.
   - Keep timeline collector as an optional fallback flag.
   - Default fallback off.

5. [x] Request minimal fields.
   - `tweet.fields=created_at,public_metrics,referenced_tweets,note_tweet`
   - `expansions=author_id`
   - `user.fields=id,name,username`

6. [x] Add cost reporting.
   - Report number of returned candidate posts.
   - Estimate cost as `post_count * $0.005`.
   - Include this in `Collection Notes`.

7. [deferred] Optional later: add counts preflight.
   - Use `/2/tweets/counts/recent` with the same query chunks to estimate post reads before fetching.
   - Keep optional until we know whether counts have meaningful cost.

## Acceptance Criteria

- [x] Daily run does not crawl every account timeline by default.
- [x] Reposts and replies are excluded in the X query and still checked in code.
- [x] Strict topic filtering happens before paid post reads wherever possible.
- [x] State is per query chunk, not only global run time.
- [x] Markdown digest still writes to the Google Drive folder.
- [x] Launchd schedule remains daily at 5:00 AM America/Los_Angeles.
- [x] Bi-day cadence is enforced by `--min-interval-hours 36`.
- [x] Non-educative event/announcement posts are excluded after candidate retrieval.
- [x] Filter reason counts are rendered in Collection Notes.
- [x] Scheduled run uses a markdown prompt for conservative learned topic terms.

## Open Questions

- Exact Developer Console rate for `/2/tweets/search/recent` and `/2/tweets/counts/recent`.
- Whether recent search reliably returns posts from all tracked accounts with `from:` OR chunks.
- Whether `note_tweet` is returned on the current access level for long posts.

## Test Log

- 2026-05-06: One-user recent search smoke test passed for `@swyx`.
  - Query accepted by X API:
    `from:swyx ("Claude Code" OR "context engineering" OR MCP OR subagent OR "agent skill" OR "coding agent" OR harness OR eval) -is:retweet -is:reply`
  - Returned posts: `0`
  - Estimated post-read cost: `$0.0000`
  - Script: `scripts/test_recent_search_one_user.py`
- 2026-05-06: Query planner validation passed.
  - Source accounts used: `29`
  - Skipped invalid local entry: `@isabella-anthropic`
  - Search chunks generated: `2`
  - Query lengths: `494`, `406`, both below X's `512` character recent-search limit.
- 2026-05-06: Optimized collector dry-run passed.
  - Endpoint used: `GET /2/tweets/search/recent`
  - Query chunks: `2`
  - Candidate posts returned: `2`
  - Digest items included: `2`
  - Estimated post-read cost: `$0.0100`
- 2026-05-06: Real production e2e collection wrote Google Drive digest.
  - Output: `/Users/macmini-dofu/Library/CloudStorage/GoogleDrive-darrenfu.us@gmail.com/My Drive/hermes/digest-agent-from-X/2026-05-06-claude-code-x-digest.md`
  - State file updated with `2` seen post IDs and `2` query chunks.
- 2026-05-06: Fixed rerun/state bug.
  - X rejects `since_id` combined with `start_time` or `end_time`; collector now uses `since_id` alone for query chunks that have prior state.
  - Immediate reruns with sub-minute delta windows now exit cleanly without API reads.
- 2026-05-06: Synthetic delta-state dry-run passed after the fix.
  - Query chunks: `2`
  - Candidate posts returned: `1`
  - Included posts after seen-ID dedupe: `0`
  - Estimated post-read cost: `$0.0050`
- 2026-05-06: Added same-day clobber protection.
  - If `YYYY-MM-DD-claude-code-x-digest.md` already exists, manual reruns write `YYYY-MM-DD-HHMMSS-claude-code-x-digest.md`.
  - Restored the original 2-item `2026-05-06-claude-code-x-digest.md` after the rerun exposed this issue.
- 2026-05-06: Final post-fix temp e2e write passed.
  - Temp state and output directory used, production state left intact.
  - Query chunks: `2`
  - Candidate posts returned: `1`
  - Included posts after seen-ID dedupe: `0`
  - Estimated post-read cost: `$0.0050`
  - Output write verified.
- 2026-05-06: Real all-user test wrote to local `output/` folder.
  - Command: `python3 scripts/collect_x_digest.py --output-dir output --state-file output/test-all-users-state.json`
  - Output: `output/2026-05-06-claude-code-x-digest.md`
  - Query chunks: `2`
  - Candidate posts returned: `2`
  - Included posts: `2`
  - Estimated post-read cost: `$0.0100`
  - State verified: `2` seen post IDs, `2` query chunks.
  - Markdown self-checks passed: recent-search endpoint noted, cost noted, 2 links, no `RT @`, no unknown author.
- 2026-05-06: Added educational/informative filter and bi-day cadence.
  - `@trq212` conference/workshop teaser is excluded as an announcement/event teaser without actionable detail.
  - `@mattpocockuk` Context Pointers post remains included as educational context/codebase guidance.
  - LaunchAgent now points at `/Users/macmini-dofu/git/x-digest` with label `com.darrenfu.x-digest`.
  - Wrapper uses `--min-interval-hours 36`.
- 2026-05-06: Renamed project from `agent-digest` to `x-digest`.
  - Local project path: `/Users/macmini-dofu/git/x-digest`
  - Config path: `~/.config/x-digest/x-api.env`
  - Installed LaunchAgent replaced with `~/Library/LaunchAgents/com.darrenfu.x-digest.plist`.
  - Final local output test after rename/filter: 2 candidates, 1 included item, `@trq212` excluded, friendly matched-signal labels verified.
- 2026-05-06: Added auditable filter reasons and topic-term learning prompt.
  - Current 5-candidate run filtered 4 posts: 2 announcement/event teasers, 2 posts with no educational/informative signal.
  - `scripts/run_daily_digest.sh` now passes `--topic-prompt prompts/topic-term-improvement.md`, `--learned-terms-file config/learned-topic-terms.md`, and `--learn-topic-terms`.
  - Learned-term extraction is conservative and blocks generic single words like `skills`, `memory`, and `hooks`.
  - Dry runs do not mutate learned-term files.
