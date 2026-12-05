# skill-master

A Claude Code plugin that owns your skill set. It routes tasks to the right skill, audits what is installed, vets new skills before you add them, and collects feedback from the agents that use them.

## Why

With dozens of plugins installed, Claude Code cannot fit every skill description into its always-on listing (the budget is about 1% of the context window). It keeps the names and drops most descriptions, so agents pick skills by name alone. skill-master searches the full SKILL.md files instead, and its audits shrink the set toward the listing budget. By default that budget is 8,000 characters at a 200K context (40,000 on a 1M-context model), so with many plugins even the names alone may not fit.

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

**This machine only (no claude.ai sync).** The repo is private, and Claude Code clones it with the git credentials your machine already holds, with every git prompt turned off. Over SSH, which it tries first, your key must work without a passphrase prompt (for example because it is loaded in `ssh-agent`), and github.com must already be in `~/.ssh/known_hosts`. Over HTTPS the credential must already be stored: run `gh auth login`, then `gh auth setup-git`. On a machine with no GitHub SSH key, set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` in the environment Claude Code starts from (your shell profile, say): it skips the SSH probe, and plugin updates fail without it. Check first that git reaches the repo with its prompts off, as Claude Code runs it (Git Bash on Windows; for HTTPS, use `https://github.com/pparana25-rgb/claude-skill-master.git`):

```bash
GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=never GIT_SSH_COMMAND='ssh -o BatchMode=yes' git ls-remote git@github.com:pparana25-rgb/claude-skill-master.git
```

It should list refs; if it fails, so would Claude Code. Then:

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
- Edit project settings beyond that one key. `project-disable` keeps the file's indentation, key order and line endings, and refuses your home folder, a folder that holds the Claude config dir, a folder that does not exist and a symlinked `.claude` or `settings.json`.
- Commit or push. It never commits or pushes; in a cloud session it lists the files it changed so you can.

## Where data lives

`sh plugins/skill-master/scripts/skillmaster.sh paths`, run from a checkout of this repo, prints it as `state_dir`, with the rule that chose it as `state_dir_source`. The first match wins:

1. `--state-dir <dir>`
2. `skill-master/` in the Claude config dir given with `--claude-home`, so a run against a test home never writes to your real ledgers
3. `$SKILL_MASTER_HOME`
4. `registry/` of a checkout of this repo at `~/claude-skill-master` or, outside Windows, `/home/user/claude-skill-master` (cloud sessions with this repo attached)
5. `skill-master/` in the Claude config dir: `$CLAUDE_CONFIG_DIR`, else `~/.claude`

Contents: `profile.md` (workload, standing decisions, route-around list, watchlist), `feedback.jsonl` and `usage-events.jsonl` (append-only ledgers), `audits/` (dated reports), `snapshots/` and `inventory.json` (raw JSON from `report --save` and `inventory --save`, git-ignored; `paths` creates `snapshots/` so big output can be redirected there). New state dirs, those `paths` creates included, are created private (0700) and new ledgers 0600; existing files keep their modes. While a run appends to a ledger it holds a `<ledger>.lock` file beside it for a moment (git-ignored; one left by a killed run is broken after 30 seconds).

Each ledger line is one UTF-8 JSON object:

- `usage-events.jsonl`: `kind` (`skill`, `agent`, `mcp` or `session`), `name`, `source` (`user` or `model`; empty for session markers), `ts`, `session` and `project` (the folder name as Claude Code stores it, `~` for the home folder). Only plugin MCP calls (`mcp__plugin_*`) are recorded, never calls to other connectors. A `session` record is a coverage marker, one per session per UTC day, so sessions without a skill call still count toward the history span and the session totals.
- `feedback.jsonl`: `id`, `ts`, `skill`, `verdict`, `note`, `agent`, `task`, `session`, `project` (`~` for the home folder) and `known_skill`. The note, task and agent are redacted before they are written: tokens, private keys, passwords and `key=`/`sig=` parameters in URLs, an Authorization header's credential (after a scheme word such as Bearer, Basic or Bot), key=value secrets (also `key: value`, `key: Type = value`, `:=`, `?=` and `=>`, passphrases, PowerShell's `-Password:value`, names ending in _PASS or _PWD, a quoted `pass=` form field and a Kubernetes env name/value pair), the value after a flag named for a password, token or key (such as --password, --api-key or openssl's -passin; a quoted value whole, past a quote escaped inside it; also in a YAML flow sequence, [--password, x]), the password in a name:password after -u or --user (a quoted one whole; also after a `%VAR%` or `${VAR:-x}` name, inside a `${VAR:-name:password}` default, and when it repeats the name; a numeric uid:gid is kept, and so is a user:group whose group repeats the name or is a number among the options of docker, podman or nerdctl run, exec or create, or of docker compose run or exec, but not in the command they run), `aws configure set` secrets, PowerShell `ConvertTo-SecureString` literals (in any argument order, over a backtick line continuation, or piped in), e-mail addresses, phone numbers and long opaque strings. Placeholders stay: `<pw>`, `{a,b}`, a variable or command substitution that names where the secret comes from (`$TOKEN`, `${TOKEN}`, `$(cat f)`, `%TOKEN%`; not a default such as `${TOKEN:-x}`, nor a substitution that prints, hashes or decodes a literal, such as `$(echo pw | base64)`; in single quotes or before a sentence's `.`, `:` or `?` only `${TOKEN}`, `$(...)`, `%TOKEN%` or an ALL-CAPS `$TOKEN`; in .mcp.json args only `${TOKEN}`, which Claude Code expands, and `%TOKEN%`, which `cmd /c` does), a flag's type as Go prints it (`-token string`), and, right after `[` or a backtick, an ALL-CAPS word that names what goes there (`[-u USER:PASS]`, YOUR_API_KEY, a glued APIKEY or STOREPASS; an ALL-CAPS word that names nothing is redacted). A one-letter flag such as mysql's -p, a Windows `/pass:` switch and a password passed by position (`net use`) are not recognised.

Usage is mined from Claude Code transcripts (`projects/**/*.jsonl` in the Claude config dir), including subagent transcripts and Workflow-tool agent transcripts (`subagents/workflows/`; their `journal.jsonl` is skipped). Claude Code deletes transcripts after `cleanupPeriodDays` (30 by default), so `usage` and `report` record every transcript still present, whatever `--days` says (unless given `--no-record`), and the ledger keeps the history. `usage` and `report` also read Claude Code's own lifetime counters, `skillUsage` and `pluginUsage`, from `.claude.json` (`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`, or the legacy `.config.json`; with a `--claude-home` other than `~/.claude`, only files inside it). Only those two blocks are read: the same file holds account details and MCP secrets, and nothing else from it is printed or saved. `paths` shows which file that is (`claude_counters_file`). The ledgers hold skill names, timestamps, session ids and project folder names, so keep this repo private.

Cloud containers are wiped when a session ends, and every cloud session starts from a fresh clone. With this repo attached, changes in `registry/` survive only if you commit and push them; without it, everything skill-master writes in a cloud session is lost. `.gitattributes` merges the two ledgers line by line (`merge=union`), so appends from this machine and a cloud session do not conflict when git merges them. GitHub's merge button may not apply that rule, so before you push a branch that changed a ledger, merge the default branch into it locally (`git fetch origin`, then `git merge origin/<default branch>`). On this machine, `git pull --autostash` merges incoming ledger changes even while local appends are uncommitted.

## What it reads

- Plugins and skills: marketplace installs (under `plugins/` in the Claude config dir, or the folder `CLAUDE_CODE_PLUGIN_CACHE_DIR` names; `paths` shows it as `plugins_root`), plugins and skills synced from claude.ai, `~/.claude/skills/`, and the project's `.claude/` skills, commands and agents. Each skill, command and agent file is parsed up to 256 KB; its full size still counts toward its cost.
- Settings: user, project and local settings, this OS's managed settings file and its `managed-settings.d/*.json` drop-ins. Each plugin's on/off state follows Claude Code's rules, and `report` says why (`enabled_reason`): a `true` only in a project's `.claude/settings.json` does not load a plugin that is not installed, and the reason then gives the `claude plugin install <key> --scope project` command. When two origins hold a plugin of the same name, one copy loads and `shadowed_by` names it on the others. An id in managed `enabledPlugins`, `true` or `false`, installed or not, holds its name: no `~/.claude/skills` or synced copy of that name loads (except a synced copy whose sidecar names the marketplace of one of those ids while every id of that name is `true`: Claude Code turns that copy on, whatever its `defaultEnabled` or the project's settings say, unless user or local settings set `<name>@synced` to `false` and claude.ai does not mark it required), and `shadowed_by` names the id. A marketplace plugin that a settings file names, `true` or `false`, and that is installed for this project or served in place from a directory marketplace also holds its manifest `name`, matched exactly (letter case included), so no `~/.claude/skills` copy of that name loads. Two marketplace copies both load, and when managed settings turn on one with a hooks config (any event Claude Code knows, even with an empty list), `hooks_held_by` names it on the other copy, whose hooks do not run. `disableAllHooks` (from the highest-precedence file that sets it) and `allowManagedHooksOnly` (from managed settings only) keep plugins on but stop their hooks, except those of plugins set `true` in managed `enabledPlugins`, and a managed `disableAllHooks` stops those too; `hooks_disabled_by` gives the setting. The report's hooks list holds only plugins that are on, without the copies whose hooks do not run; its MCP list holds every plugin that is on, both marketplace copies included. A hooks file without its top-level `hooks` object is not loaded, and hooks under an event name Claude Code does not know (`sessionStart`) do not run: the plugin gets a `hooks-not-loaded` issue. A hooks entry Claude Code cannot load that may hold `PreToolUse`, `PermissionRequest` or `PreSkillShellCommand` hooks, or a hooks file whose `hooks` is anything but an object or null (a list, a string, a number or a boolean), makes Claude Code refuse the whole plugin: none of its skills, commands, agents, hooks or MCP servers load, `report` shows it off, and it gets a `plugin-not-loaded` issue. A `syncClaudeAiPlugins` or `syncClaudeAiSkills` false counts only from user, local or managed settings. MDM policies (macOS profiles, the Windows registry) and claude.ai server-managed settings are not read: where your organization uses them, cross-check with `claude plugin list --json`.
- The project root is `$CLAUDE_PROJECT_DIR`, else the git top level, else the current folder. git is run only from an absolute `PATH` entry other than the current folder, so a git reachable only through a relative `PATH` entry is ignored; pass `--project <repo>` before the command to set the root yourself.
- Known gaps: plugins under a project's `.claude/skills` are not found; when `plugins/synced` holds folders of more than one claude.ai account, the plugins of all of them are counted, while Claude Code loads only the signed-in account's (tables tell such copies apart by the account folder); hooks a hooks file loads through `modules` are not listed; the hook event names are those of Claude Code 2.1.337, so hooks under an event that a later version adds are reported as not loaded; `PreToolUse` or `PermissionRequest` hooks declared outside `hooks` in a plugin.json, over which Claude Code also refuses the plugin, are not checked; `strictPluginOnlyCustomization` and `strictKnownMarketplaces` blocking skills-dir plugins, a SKILL.md at a plugin's root, a marketplace entry's own skill lists and `skillOverrides` are not modelled; `--add-dir` and `--settings` sources are not read; LSP servers (`lspServers`) are not counted as something a plugin can be used for.

Everything it reads is treated as data: its output starts with a notice saying so, and text quoted from installed files is printed escaped.

## Development

```bash
python3 -m unittest discover -s tests -v
```

On Windows: `py -3 -m unittest discover -s tests -v`. `tests/test_prompts.py` parses every command line in the prompts and these docs with the CLI's own parser and runs the launcher against emulated Windows PATHs.

```bash
claude plugin validate . && claude plugin validate ./plugins/skill-master
```

Bump `version` in `plugins/skill-master/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` together when releasing.
