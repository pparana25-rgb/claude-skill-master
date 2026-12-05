# skill-master

A Claude Code plugin that owns your skill set. It routes tasks to the right skill, audits what is installed, vets new skills before you add them, and collects feedback from the agents that use them.

## Why

With dozens of plugins installed, Claude Code cannot fit every skill description into its always-on listing (the budget is about 1% of the context window). It keeps the names and drops most descriptions, so agents pick skills by name alone. skill-master searches the full SKILL.md files instead, and its audits shrink the set until the listing fits again.

## What is in the plugin

| piece | who uses it | what it does |
|---|---|---|
| skill `skill-master:find-skill` | any agent, subagents included | full-text search for the right skill, no agent spawn |
| agent `skill-master:skill-master` | the main session | `route:`, `feedback:`, `audit`, `discover:`, `author:` (below) |
| skill `skill-master:skill-feedback` | any agent | log that a skill was wrong, outdated, duplicated, missing, harmful or noisy |
| command `/skill-master:audit` | you | full audit: keep / project-off / remove plan with evidence |
| `scripts/skillmaster.sh` | all of the above | launcher: runs the CLI with the first Python 3.8+ it finds |
| `scripts/skillmaster.py` | the launcher | inventory, search, usage mining, feedback ledger, overlap detection, reports |

No hooks, no MCP servers, no dependencies beyond the Python standard library.

## Requirements

- Python 3.8+; on Windows the launcher finds python or py -3 (it tries python3, then python, then py -3).
- The prompts run the launcher with the Bash tool, which on Windows is Git Bash. Where only the PowerShell tool is available, they give a PowerShell form that runs the script directly.

## Install

**Everywhere (recommended).** claude.ai → Customize → Plugins → Add → Add marketplace → `pparana25-rgb/claude-skill-master`. The repo is private, so connect GitHub and give the Claude GitHub App access to it when asked. Then add the `skill-master` plugin. It syncs into cloud sessions and into Claude Code on your machine (v2.1.273+, signed in with the same claude.ai account; start a new session or run `/reload-plugins`).

**This machine only (no claude.ai sync).** The repo is private, and Claude Code clones it with the git credentials you already have, without prompting for any. Check first that `git clone` of the repo works in your terminal: over HTTPS after `gh auth login`, or over SSH with a key GitHub knows and github.com in `~/.ssh/known_hosts`. Then:

```bash
claude plugin marketplace add pparana25-rgb/claude-skill-master
```

```bash
claude plugin install skill-master@claude-skill-master
```

Pick one route. If both are on, Claude Code loads the copy installed on this machine (`skill-master@claude-skill-master`) and reports the claude.ai copy (`skill-master@synced`) as not loaded, so this machine stays on the version you installed locally. Disable or remove one of them.

## Use

- **Find** first, from any agent: invoke `skill-master:find-skill`. It searches inline, with no agent spawn.
- **Route**, from the main session only, when find-skill's hits are unclear or the pick matters: ask the `skill-master` agent `route: add rate limiting to the FastAPI service` and wait for its answer before you start (it may run in the background). It answers with the exact skills and agents to use, what to avoid, and any gap.
- **Feedback**: after a skill misbehaves, invoke `skill-master:skill-feedback`, or send the agent `feedback: <skill> - <what happened>`.
- **Audit**, monthly or after installing plugins: `/skill-master:audit`. With little usage history or a workload you have not confirmed, the plan is provisional and starts with questions for you.
- **Discover** a capability you lack: `discover: <need>`. You get a shortlist with provenance and a security read. You install; it never does.

To make this automatic, add this line to `~/.claude/CLAUDE.md`, or to a repo's `CLAUDE.md` for cloud sessions:

> Before multi-step work, find skills with skill-master:find-skill; in the main session, ask the skill-master agent "route: <task>" when its hits are unclear or the pick matters, and wait for the answer. Subagents use skill-master:find-skill, never the agent.

## What it will not do

- Remove or edit plugins synced from claude.ai. You turn those off at claude.ai → Customize → Plugins; it tells you which and why. To turn a plugin off for one project (`"<plugin>@synced": false` in that repo's `.claude/settings.json`), `/skill-master:audit` shows the `project-disable` command and runs it only after you approve.
- Turn off a single skill inside a plugin. Claude Code has no switch for that, so it routes around bad skills instead.
- Install anything.
- Commit or push. It never commits or pushes; in a cloud session it lists the files it changed so you can.

## Where data lives

`sh plugins/skill-master/scripts/skillmaster.sh paths`, run from a checkout of this repo, prints it. The first match wins:

1. `$SKILL_MASTER_HOME`
2. `registry/` of a checkout of this repo at `~/claude-skill-master` or `/home/user/claude-skill-master` (cloud sessions with this repo attached)
3. `~/.claude/skill-master/`

Contents: `profile.md` (workload, standing decisions, route-around list, watchlist), `feedback.jsonl` and `usage-events.jsonl` (append-only ledgers), `audits/` (dated reports), `snapshots/` and `inventory.json` (raw JSON from `report --save` and `inventory --save`, git-ignored).

Usage is mined from Claude Code transcripts (`~/.claude/projects/**/*.jsonl`, subagents included). Claude Code deletes transcripts after 30 days by default; the ledger keeps the history. The ledgers hold skill names, timestamps, session ids and project folder names, so keep this repo private.

Cloud containers are wiped when a session ends, and every cloud session starts from a fresh clone. With this repo attached, changes in `registry/` survive only if you commit and push them; without it, everything skill-master writes in a cloud session is lost. `.gitattributes` merges the two ledgers line by line (`merge=union`), so appends from this machine and a cloud session do not conflict when git merges them. GitHub's merge button may not apply that rule, so before you push a branch that changed a ledger, merge the default branch into it locally (`git fetch origin`, then `git merge origin/<default branch>`). On this machine, `git pull --autostash` merges incoming ledger changes even while local appends are uncommitted.

## Development

```bash
python3 -m unittest discover -s tests -v
```

On Windows: `py -3 -m unittest discover -s tests -v`. `tests/test_prompts.py` parses every command line in the prompts and these docs with the CLI's own parser and runs the launcher against emulated Windows PATHs.

```bash
claude plugin validate . && claude plugin validate ./plugins/skill-master
```

Bump `version` in `plugins/skill-master/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` together when releasing.
