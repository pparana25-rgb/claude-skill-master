# skill-master

A Claude Code plugin that owns your skill set. It routes tasks to the right skill, audits what is installed, vets new skills before you add them, and collects feedback from the agents that use them.

## Why

With dozens of plugins installed, Claude Code cannot fit every skill description into its always-on listing (the budget is about 1% of the context window). It keeps the names and drops most descriptions, so agents pick skills by name alone. skill-master searches the full SKILL.md files instead, and its audits shrink the set until the listing fits again.

## What is in the plugin

| piece | who uses it | what it does |
|---|---|---|
| agent `skill-master:skill-master` | main session, other agents | `route:`, `feedback:`, `audit`, `discover:`, `author:` (below) |
| skill `skill-master:find-skill` | any agent | full-text search for the right skill, no agent spawn |
| skill `skill-master:skill-feedback` | any agent | log that a skill was wrong, outdated, duplicated, missing, harmful or noisy |
| command `/skill-master:audit` | you | full audit: keep / project-off / remove plan with evidence |
| `scripts/skillmaster.py` | all of the above | inventory, search, usage mining, feedback ledger, overlap detection, reports |

No hooks, no MCP servers, no dependencies (stdlib Python 3.8+).

## Install

**Everywhere (recommended).** claude.ai → Customize → Plugins → Add → Add marketplace → `pparana25-rgb/claude-skill-master`. The repo is private, so connect GitHub and give the Claude GitHub App access to it when asked. Then add the `skill-master` plugin. It syncs into cloud sessions and into Claude Code on your machine (v2.1.273+, signed in with the same claude.ai account; start a new session or run `/reload-plugins`).

**This machine only (no claude.ai sync):**

```bash
claude plugin marketplace add pparana25-rgb/claude-skill-master
```

```bash
claude plugin install skill-master@claude-skill-master
```

Pick one route, not both, or you get the plugin twice (`skill-master@synced` and `skill-master@claude-skill-master`).

## Use

- **Route** before multi-step work, from the main session or any agent: ask the `skill-master` agent `route: add rate limiting to the FastAPI service`. It answers with the exact skills and agents to use, what to avoid, and any gap.
- **Find** (cheaper, inline): invoke `skill-master:find-skill`.
- **Feedback**: after a skill misbehaves, invoke `skill-master:skill-feedback`, or send the agent `feedback: <skill> - <what happened>`.
- **Audit**, monthly or after installing plugins: `/skill-master:audit`.
- **Discover** a capability you lack: `discover: <need>`. You get a shortlist with provenance and a security read. You install; it never does.

To make routing automatic, add this line to `~/.claude/CLAUDE.md`, or to a repo's `CLAUDE.md` for cloud sessions:

> Before multi-step work or dispatching agents, ask the skill-master agent "route: <task>" and use the skills it names.

## What it will not do

- Remove or edit plugins synced from claude.ai. You turn those off at claude.ai → Customize → Plugins; it tells you which and why. It can turn a plugin off for one project (`"<plugin>@synced": false` in that repo's `.claude/settings.json`) when you ask it to apply.
- Turn off a single skill inside a plugin. Claude Code has no switch for that, so it routes around bad skills instead.
- Install anything.

## Where data lives

`sh plugins/skill-master/scripts/skillmaster.sh paths`, run from a checkout of this repo, prints it. The first match wins:

1. `$SKILL_MASTER_HOME`
2. `registry/` of a checkout of this repo at `~/claude-skill-master` or `/home/user/claude-skill-master` (cloud sessions with this repo attached)
3. `~/.claude/skill-master/`

Contents: `profile.md` (workload, standing decisions, route-around list, watchlist), `feedback.jsonl` and `usage-events.jsonl` (append-only ledgers), `audits/` (dated reports), `snapshots/` (raw report JSON, git-ignored).

Usage is mined from Claude Code transcripts (`~/.claude/projects/**/*.jsonl`, subagents included). Claude Code deletes transcripts after 30 days by default; the ledger keeps the history. The ledgers hold skill names, timestamps, session ids and project folder names, so keep this repo private.

Cloud containers are wiped when a session ends. Anything written outside an attached checkout of this repo is lost.

## Development

```bash
python3 -m unittest discover -s tests -v
```

On Windows: `py -3 -m unittest discover -s tests -v`.

```bash
claude plugin validate . && claude plugin validate ./plugins/skill-master
```

Bump `version` in `plugins/skill-master/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` together when releasing.
