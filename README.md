# X Digest

Bi-day X digest for Claude Code, agent skills, context engineering, harnesses, evals, and coding-agent workflow posts.

The production collector uses X recent search with strict author/topic queries to minimize paid post reads. It does not crawl every tracked account timeline by default.

The installed LaunchAgent checks daily at 5:00 AM, but the wrapper passes `--min-interval-hours 36`, so successful collection happens every other day rather than every day.

Each scheduled run also uses `prompts/topic-term-improvement.md` to conservatively extract new agent-harness topic terms from included digest posts. Newly accepted terms are appended to `config/learned-topic-terms.md` and used by later runs.

## Credentials

Create an X developer app and put its Bearer Token here:

```sh
mkdir -p ~/.config/x-digest
cp config/x-api.env.example ~/.config/x-digest/x-api.env
chmod 600 ~/.config/x-digest/x-api.env
```

Then edit `~/.config/x-digest/x-api.env`:

```sh
X_BEARER_TOKEN=your-token-here
```

## Run Manually

```sh
python3 scripts/collect_x_digest.py
```

To preview without writing output or advancing delta state:

```sh
python3 scripts/collect_x_digest.py --dry-run
```

To run the older, more expensive timeline fallback explicitly:

```sh
python3 scripts/collect_x_digest.py --collection-mode timeline --dry-run
```

To diagnose X API billing/access without printing your token:

```sh
python3 scripts/check_x_api.py
```

If this reports `CreditsDepleted`, fix it in `https://console.x.com` by adding X API credits or enabling auto-recharge for the developer account/project tied to the token.

The scheduled collector reads handles from the local cached source list:

`config/claudecode-influencer.md`

That file mirrors the Google Drive source list at:

`/Users/macmini-dofu/Library/CloudStorage/GoogleDrive-darrenfu.us@gmail.com/My Drive/hermes/digest-agent-from-X/claudecode-influencer.md`

It writes markdown digests into that Google Drive folder and stores delta state there in `.claude-code-x-digest-state.json`.

Each digest includes candidate post count and estimated post-read cost at `$0.005/post`.
It also includes how many candidate posts were filtered and the reason counts.

## Schedule

The launchd job checks daily at 5:00 AM local time and collects only when the last successful run was at least 36 hours ago:

`launchd/com.darrenfu.x-digest.plist`
