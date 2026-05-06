# Topic Term Improvement Prompt

Use this prompt as the policy for enriching X Digest topic terms after each successful run.

## Objective

Extract only high-signal terms that help future X searches find educational or informative posts about Claude Code, coding agents, agent harnesses, context engineering, evals, tool use, and agent workflow design.

## Include

Add a term only when it is:

- A compact phrase that appears in an included digest post.
- Specific enough to improve search recall without pulling broad unrelated AI chatter.
- Related to agent harness practice, for example:
  - `context pointers`
  - `agent harness`
  - `tool calling`
  - `context window`
  - `context management`
  - `eval harness`
  - `prompt harness`
  - `skills`
  - `slash commands`
  - `hooks`
  - `memory`
  - `codebase navigation`

## Exclude

Do not add:

- Generic words like `AI`, `coding`, `model`, `Claude`, `agent`, `context`, or `prompt` by themselves.
- Event promotion phrases like `conference`, `workshop`, `see you`, `join me`, `stay tuned`, or `announcement`.
- Product names unless the post teaches a reusable agent workflow or harness technique.
- Engagement bait, sentiment, or scheduling language.

## Output Format

Append newly learned terms to `config/learned-topic-terms.md` as markdown bullets:

```md
- `term here`
```

The collector reads that file on future runs and combines those terms with the built-in `TOPIC_TERMS`.
