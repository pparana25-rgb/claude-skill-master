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

## Other plugins in this marketplace

One plugin per workload group, so a group's skills stay together and can be turned on or off as one (see `registry/profile.md`):

| plugin | skills | use |
|---|---|---|
| `fintech` | `options-analytics`, `yfinance-data-layer`, `streamlit-threads-migrate`, `backtest-rigor` | options pricing and volatility math, the yfinance data layer, Streamlit background jobs and migrations, backtest rigor (pre-registration, look-ahead, data snooping) |

Install it like skill-master: add `fintech` from the same marketplace on claude.ai, or run `claude plugin install fintech@claude-skill-master`. Each skill has only `name` and `description` in its frontmatter, so a single SKILL.md can also be uploaded to claude.ai on its own. A `games` plugin follows when game work resumes.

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
- `feedback.jsonl`: `id`, `ts`, `skill`, `verdict`, `note`, `agent`, `task`, `session`, `project` (`~` for the home folder) and `known_skill`. The note, task and agent are redacted before they are written (see [Redaction](#redaction)).

Usage is mined from Claude Code transcripts (`projects/**/*.jsonl` in the Claude config dir), including subagent transcripts and Workflow-tool agent transcripts (`subagents/workflows/`; their `journal.jsonl` is skipped). Claude Code deletes transcripts after `cleanupPeriodDays` (30 by default), so `usage` and `report` record every transcript still present, whatever `--days` says (unless given `--no-record`), and the ledger keeps the history. `usage` and `report` also read Claude Code's own lifetime counters, `skillUsage` and `pluginUsage`, from `.claude.json` (`$CLAUDE_CONFIG_DIR/.claude.json`, else `~/.claude.json`, or the legacy `.config.json`; with a `--claude-home` other than `~/.claude`, only files inside it). Only those two blocks are read: the same file holds account details and MCP secrets, and nothing else from it is printed or saved. `paths` shows which file that is (`claude_counters_file`). The ledgers hold skill names, timestamps, session ids and project folder names, so keep this repo private.

Cloud containers are wiped when a session ends, and every cloud session starts from a fresh clone. With this repo attached, changes in `registry/` survive only if you commit and push them; without it, everything skill-master writes in a cloud session is lost. `.gitattributes` merges the two ledgers line by line (`merge=union`), so appends from this machine and a cloud session do not conflict when git merges them. GitHub's merge button may not apply that rule, so before you push a branch that changed a ledger, merge the default branch into it locally (`git fetch origin`, then `git merge origin/<default branch>`). On this machine, `git pull --autostash` merges incoming ledger changes even while local appends are uncommitted.

## What it reads

- Plugins and skills: marketplace installs (under `plugins/` in the Claude config dir, or the folder `CLAUDE_CODE_PLUGIN_CACHE_DIR` names; `paths` shows it as `plugins_root`), plugins and skills synced from claude.ai, `~/.claude/skills/`, and the project's `.claude/` skills, commands and agents. Each skill, command and agent file is parsed up to 256 KB; its full size still counts toward its cost.
- Settings: user, project and local settings, this OS's managed settings file and its `managed-settings.d/*.json` drop-ins. Each plugin's on/off state follows Claude Code's rules, and `report` says why (`enabled_reason`): a `true` only in a project's `.claude/settings.json` does not load a plugin that is not installed, and the reason then gives the `claude plugin install <key> --scope project` command. When two origins hold a plugin of the same name, one copy loads and `shadowed_by` names it on the others. An id in managed `enabledPlugins`, `true` or `false`, installed or not, holds its name: no `~/.claude/skills` or synced copy of that name loads (except a synced copy whose sidecar names the marketplace of one of those ids while every id of that name is `true`: Claude Code turns that copy on, whatever its `defaultEnabled` or the project's settings say, unless user or local settings set `<name>@synced` to `false` and claude.ai does not mark it required), and `shadowed_by` names the id. A marketplace plugin that a settings file names, `true` or `false`, and that is installed for this project or served in place from a directory marketplace also holds its manifest `name`, matched exactly (letter case included), so no `~/.claude/skills` copy of that name loads. Two marketplace copies both load, and when managed settings turn on one with a hooks config (any event Claude Code knows, even with an empty list), `hooks_held_by` names it on the other copy, whose hooks do not run. `disableAllHooks` (from the highest-precedence file that sets it) and `allowManagedHooksOnly` (from managed settings only) keep plugins on but stop their hooks, except those of plugins set `true` in managed `enabledPlugins`, and a managed `disableAllHooks` stops those too; `hooks_disabled_by` gives the setting. The report's hooks list holds only plugins that are on, without the copies whose hooks do not run; its MCP list holds every plugin that is on, both marketplace copies included. A hooks file without its top-level `hooks` object is not loaded, and hooks under an event name Claude Code does not know (`sessionStart`) do not run: the plugin gets a `hooks-not-loaded` issue. A hooks entry Claude Code cannot load that may hold `PreToolUse`, `PermissionRequest` or `PreSkillShellCommand` hooks, or a hooks file whose `hooks` is anything but an object or null (a list, a string, a number or a boolean), makes Claude Code refuse the whole plugin: none of its skills, commands, agents, hooks or MCP servers load, `report` shows it off, and it gets a `plugin-not-loaded` issue. A `syncClaudeAiPlugins` or `syncClaudeAiSkills` false counts only from user, local or managed settings. MDM policies (macOS profiles, the Windows registry) and claude.ai server-managed settings are not read: where your organization uses them, cross-check with `claude plugin list --json`.
- The project root is `$CLAUDE_PROJECT_DIR`, else the git top level, else the current folder. git is run only from an absolute `PATH` entry other than the current folder, so a git reachable only through a relative `PATH` entry is ignored; pass `--project <repo>` before the command to set the root yourself.
- Known gaps: plugins under a project's `.claude/skills` are not found; when `plugins/synced` holds folders of more than one claude.ai account, the plugins of all of them are counted, while Claude Code loads only the signed-in account's (tables tell such copies apart by the account folder); hooks a hooks file loads through `modules` are not listed; the hook event names are those of Claude Code 2.1.337, so hooks under an event that a later version adds are reported as not loaded; `PreToolUse` or `PermissionRequest` hooks declared outside `hooks` in a plugin.json, over which Claude Code also refuses the plugin, are not checked; `strictPluginOnlyCustomization` and `strictKnownMarketplaces` blocking skills-dir plugins, a SKILL.md at a plugin's root, a marketplace entry's own skill lists and `skillOverrides` are not modelled; `--add-dir` and `--settings` sources are not read; LSP servers (`lspServers`) are not counted as something a plugin can be used for.

Everything it reads is treated as data: its output starts with a notice saying so, and text quoted from installed files is printed escaped.

## Redaction

Text quoted from installed files (descriptions, section headings, hook commands, `.mcp.json` arguments, the settings lines `project-disable` shows) and the note, task and agent of a feedback line pass through one redactor before they are printed or stored. It is a backstop for the usual ways a secret gets written down, not a guarantee: keep secrets out of notes. Redacting text twice gives the same result as redacting it once, and a long text is never cut inside a secret before it is redacted.

Replaced by `[redacted]`:

- Tokens with a known prefix (GitHub, GitLab, AWS, Slack, Stripe, Google, npm, PyPI and the like), JWTs, private keys (with the rest of the text), e-mail addresses, phone numbers in international form and, except in descriptions, `when_to_use` and section headings, long opaque strings: a run of 32 or more letters, digits, `-` or `_` that holds a letter, a digit and 16 characters in a row without `-` or `_` (so a UUID, a hyphenated name, base64 with `/` or `+` in it and dotted values are kept).
- In a URL, the password (`scheme://user:password@host`, up to the last `@` before the host, and over a `/` when no `@` comes before it) and a `key=`, `sig=` or `signature=` parameter.
- An Authorization header's credential, wherever the header is set: a header line, a JSON or dict entry, `=>`, a call such as `setRequestHeader('Authorization', '...')`, a subscript, nginx's `proxy_set_header Authorization "..."`, a JS template literal, `HTTP_AUTHORIZATION`, with Markdown emphasis around the name. After a scheme word such as Bearer, Basic, Token or Bot the credential is what follows, quoted on its own or joined on (`"Bearer " + "..."`); after any other word, that word and a credential-looking next one. Also `bearer` followed by 16 or more token characters anywhere, and the password of a name:password literal that code base64-encodes (`btoa('admin:...')`, `b64encode(b'admin:...')`, `Buffer.from('admin:...')`).
- key=value secrets: a key that ends in `password`, `passwd`, `passphrase`, `secret`, `token`, `api_key`, `access_key`, `account_key`, `auth`, `credentials`, _PASS or _PWD, with `:`, `=`, `:=`, `?=`, `+=` or `=>` before the value; after a subscript (`config['password'] = '...'`); in a typed assignment (`db_password: SecretStr = "..."`: a usual string type stays, any other word before the ` = ` goes with the value, since it may be the secret); after a YAML block scalar or list dash (`password: |`); a quoted `pass=` form field; PowerShell's `-Password:value`; a Kubernetes env name/value pair; a C array (`char password[] = "..."`); an XML element (`<password>...</password>`); with Markdown or a code span around the key (`**Password:** ...`, `` `token`: ... ``), when the value is quoted or has a digit or one of `_~+/=` in it and is no `{PLACEHOLDER}` template.
- A literal handed to code named for a secret: the default of an environment lookup (`os.getenv("DB_PASSWORD", "...")`, `process.env.TOKEN ?? "..."`, `|| "..."`, `or "..."`, PHP's `?:`, Ruby's `ENV.fetch("TOKEN") { "..." }`, also between JSON-escaped quotes), a setter (`define('DB_PASSWORD', '...')`, `setPassword("...")`, `.password("...")`) or a checker (`verify_password("...")`, `hash_password("...")`), `HTTPBasicAuth('admin', '...')` and a tuple after a secret key (`auth=('admin', '...')`).
- The value after a flag named for a password, token or key (--password, --api-key, -token, --accessToken, -ClientSecret, keytool's -storepass, redis' --requirepass, openssl's -passin pass:...): after a space or `=`, in a quoted argument list, and in a YAML sequence or flow sequence ([--password, x]). A switch (--no-password, --disableAuth, --skip-auth, --ask-vault-pass, -UseDefaultCredentials) takes no value, and the next flag is none (a long one, or a short one of letters alone such as `-Uri`; `-Zq7pw9` is a value).
- The password in a name:password after `-u` (also at the end of a cluster such as curl's `-su` or `-sSu`), `-U`, --user or --proxy-user, also when only the password is quoted, after a `%VAR%` or `${VAR:-x}` name, inside a `${VAR:-name:password}` default, and when it repeats the name.
- `aws configure set` secrets, `ngrok authtoken <value>` and `auth token <value>` with a digit in the value, `sshpass -p <value>` and the `SSHPASS` variable, and PowerShell `ConvertTo-SecureString` literals (in any argument order, over a backtick line continuation, or piped in from a quoted literal, also inside a quoted `-Command`).
- How much of a value goes: a quoted value whole, spaces and all, past a quote escaped inside it (`\"`, `` `" ``, `""`, `''`, `'\''`), after a string prefix (`b'...'`, `f"..."`, `@"..."`) and in bash's `$'...'`; a call with its quoted arguments and closing parenthesis, also after an unquoted first argument (`jwt.encode(payload, "...")`); a tuple or list when it ends the word; an unquoted one, of four or more characters, up to the next space, quote, comma, semicolon or `&` (a parenthesis that closes something opened before the value stays).
- A command substitution that prints, hashes or decodes a literal where a secret is expected (`$(echo pw | base64 -d)`, `` `echo pw` ``, `$(openssl passwd pw)`, `$(slappasswd -s pw)`, `$(perl -e 'print "pw"')`), one with another substitution inside it, and a literal that code decodes (`base64.b64decode("...")`, `atob('...')`).
- All of this also where a word written without spaces (Chinese, Japanese) runs straight into the secret.

Kept:

- Placeholders: `<pw>`, `{a,b}`, `{token}`, `{{ db_password }}`, `[token]` and an ALL-CAPS word that names what goes there (`USER:PASS`, `YOUR_API_KEY`, a glued `APIKEY` or `STOREPASS`) as the value of a flag written right after `[` or a backtick, as usage lines and code spans have it, as a URL's password, or after an Authorization scheme. Anywhere else, and when it names nothing, an ALL-CAPS word is redacted.
- A variable or command substitution that names where the secret comes from: `$TOKEN`, `${TOKEN}`, `$env:TOKEN`, `%TOKEN%`, `$(cat f)`, `$(vault kv get ...)`, a substitution that prints variables alone (`$(echo "$PW" | base64)`), also as a URL's password, a `key=` parameter or after `pass:`. A default such as `${TOKEN:-x}` is not one. In single quotes, after a backslash or before a sentence's `.`, `:` or `?`, only `${TOKEN}`, `$(...)`, `$env:TOKEN`, `%TOKEN%` or an ALL-CAPS `$TOKEN` is. In the arguments of a `.mcp.json` server that no shell reads, only `${TOKEN}`, which Claude Code expands, and `%TOKEN%`, which `cmd /c` does: any other `$` is a literal there. An argument after a shell, `ssh` or `wsl` is read as shell text.
- Code with no literal in it: `password=None`, `"token": null`, `password: str`, `token := os.Getenv("API_TOKEN")`, `'password' => env('DB_PASSWORD')`, a lookup by name (`get_secret("db/password")`, `keyring.get_password("system", "user")`, SQL's `secret('scope', 'key')`), a call named for a secret that neither sets nor checks it (`InvalidToken("...")`, `next_token("(")`), a variable used as an index (`styles[token] = color`), and a flag's type as Go prints it (`-token string`).
- A `-u` value that is no name:password: one number as uid:gid (`-u 1000:1000`), a Windows path (`python -u C:\hooks\x.py`), an IPv6 address that starts with `::`, a date format, `-u` after other letters (`rsync -avzu host:/path`) and, among the own options of docker, podman or nerdctl run, exec or create, or of docker compose run or exec, a user:group whose group repeats the name or is a number (not in the command they run, nor inside an option's quoted value).
- Authorization in prose (`the Authorization header is set`, `Authorization: Bearer <token>`, a list of header names), a call after it (`authorization_header = headers.get('authorization')`) and a Markdown label followed by prose (`**Auth**: OAuth U2M`).

Known gaps:

- Not recognised: a one-letter flag such as mysql's `-p`, a Windows `/pass:` switch, a password passed by position (`net use`), a name:password piped into base64 outside a header, a key or a flag (`echo -n admin:pw | base64`), a key word in another language, an XML attribute pair (`<env name="API_TOKEN" value="..."/>`), a lookup default in Rust or Java (`.unwrap_or("...")`, `.orElse("...")`), a Markdown table row (`| password | x |`), fullwidth or typographic separators and quotes, and, in a description, an Authorization Digest `response=` or an AWS SigV4 `Signature=` (elsewhere the long-string rule takes them).
- Kept though it holds a literal: an unquoted value shorter than four characters; a value of letters alone after a key marked as Markdown or code (`**Password:** hunterpw`) or after the words "auth token"; a call named for the secret alone (`password("...")`, taken for a lookup); the second value of a tuple assignment (`user, password = "admin", "..."`); a value of letters alone that starts with `-` after a secret flag (`--password -hunterpw`, taken for the next flag); the rest of a value that glues quoted and unquoted parts together, as a shell word can (`abcd"efgh ijkl"`, `"ab cd"'ef gh'`, `-u "admin":"pass word"`); a quoted literal inside `${...}`; a call that is no string wrapper or decoder after a typed assignment, `:=` or `=>` (`password: str = decrypt("...")`); what follows the ninth escaped quote of a quoted value; what follows an escaped quote and a space when a `key=`, a flag, a quote or an operator comes next (as PowerShell and cmd read `"C:\dir\" -Next`, the value ends there); a URL password over 128 characters or a `-u` password over 200 is redacted only to there.
- Redacted though it is no secret: an expression after `=` or `:` (`token = settings.token`, `secret_key = os.environ.get('SECRET_KEY')`), the second word of prose after `Authorization:` (it cannot be told from `Custom <credential>`), prose after an Authorization scheme (`Authorization: Bearer tokens are required`), a placeholder template given as a lookup's default (`process.env.AUTH || "zone-NAME:PASSWORD"`), configparser's `get('Credentials', 'name', None)`, a substitution with another one inside it even when it only reads (`$(echo $(cat f))`), a `-u a:b` that is no login outside the docker forms above (`sort -u a:b`), a docker `-u user:group` whose group is another name (`-u node:staff`), and a docker `-u user:user` more than 400 characters into the command's options.

Examples, each checked against the CLI by `tests/test_prompts.py` (`tests/test_redaction_cases.py` holds the full table of cases):

| text | printed or stored as |
|---|---|
| `postgres://app:hunter2pw@db.example/x` | `postgres://app:[redacted]@db.example/x` |
| `mysql://root:p@ss@localhost/db` | `mysql://root:[redacted]@localhost/db` |
| `https://api.example/v1?key=abc123def&page=2` | `https://api.example/v1?key=[redacted]&page=2` |
| `curl -H "Authorization: Bearer abc123def456" https://x` | `curl -H "Authorization: Bearer [redacted]" https://x` |
| `xhr.setRequestHeader('Authorization', 'Basic YWRtaW46aHVudGVyMg==')` | `xhr.setRequestHeader('Authorization', 'Basic [redacted]')` |
| `'Authorization' => 'Bearer abc123def456'` | `'Authorization' => 'Bearer [redacted]'` |
| `btoa('admin:hunter2pw')` | `btoa('admin:[redacted]')` |
| `DB_PASSWORD=hunter2pw npm start` | `DB_PASSWORD=[redacted] npm start` |
| `{"client_secret": "hunter2pw", "port": 8080}` | `{"client_secret": [redacted], "port": 8080}` |
| `db_password: SecretStr = "hunter2pw"` | `db_password: SecretStr = [redacted]` |
| `password: hunter2 = swordfish1` | `password: [redacted]` |
| `**Password:** hunter2pw` | `**Password:** [redacted]` |
| `os.getenv("DB_PASSWORD", "hunter2pw")` | `os.getenv("DB_PASSWORD", [redacted])` |
| `const token = process.env.TOKEN ?? "hunter2pw";` | `const token = [redacted] ?? [redacted];` |
| `requests.get(url, auth=('admin', 'hunter2pw'))` | `requests.get(url, auth=[redacted])` |
| `mytool --password "correct horse battery staple" -v` | `mytool --password [redacted] -v` |
| `args: [--api-key, hunter2pw, --port, 6380]` | `args: [--api-key, [redacted], --port, 6380]` |
| `openssl rsa -passin pass:hunter2pw -in key.pem` | `openssl rsa -passin [redacted] -in key.pem` |
| `curl -u admin:hunter2pw https://x` | `curl -u admin:[redacted] https://x` |
| `curl -sSu admin:hunter2pw https://x` | `curl -sSu admin:[redacted] https://x` |
| `curl --user "admin:hunter2 pw" https://x` | `curl --user "admin:[redacted]" https://x` |
| `ConvertTo-SecureString 'hunter2pw' -AsPlainText -Force` | `ConvertTo-SecureString [redacted] -AsPlainText -Force` |
| `password="say \"hi\" twice" host=db` | `password=[redacted] host=db` |
| `mytool --password $(echo aHVudGVyMnB3 \| base64 -d) -v` | `mytool --password [redacted] -v` |
| `连接串为postgres://app:hunter2pw@db` | `连接串为postgres://app:[redacted]@db` |
| `mytool --password <pw> --token $TOKEN` | unchanged |
| `mytool --password "$(cat /run/secrets/pw)"` | unchanged |
| `git clone https://x-access-token:${GITHUB_TOKEN}@github.com/o/r.git` | unchanged |
| `def connect(password=None):` | unchanged |
| `token := os.Getenv("API_TOKEN")` | unchanged |
| `get_secret("db/password")` | unchanged |
| `usage: mytool [-u USER:PASS] [--api-key APIKEY]` | unchanged |
| `Invoke-RestMethod -UseDefaultCredentials -Uri http://x/api` | unchanged |
| `docker run -u node:node img` | unchanged |
| `python -u C:\hooks\x.py` | unchanged |
| `Authorization: Bearer <token>` | unchanged |
| `**Auth**: OAuth U2M only` | unchanged |
| `mysql -pS3cretPass db` | unchanged (gap) |
| `net use Z: \\srv\share S3cretPass /user:bob` | unchanged (gap) |
| `password=abc` | unchanged (gap) |
| `**Password:** hunterpw` | unchanged (gap) |
| `echo -n admin:hunter2pw \| base64` | unchanged (gap) |
| `password: str = decrypt("aHVudGVyMnB3")` | unchanged (gap) |
| `--password abcd"efgh ijkl"` | `--password [redacted]"efgh ijkl"` (gap) |
| `token = settings.token` | `token = [redacted]` (no secret) |
| `Authorization: Bearer tokens are required` | `Authorization: Bearer [redacted] are required` (no secret) |
| `Authorization: All requests need a token.` | `Authorization: All [redacted] need a token.` (no secret) |

## Development

```bash
python3 -m unittest discover -s tests -v
```

On Windows: `py -3 -m unittest discover -s tests -v`. `tests/test_prompts.py` parses every command line in the prompts and these docs with the CLI's own parser and runs the launcher against emulated Windows PATHs. `tests/test_redaction_cases.py` holds the redaction cases and times the patterns on adversarial input, at a quarter of the 256 KB the CLI reads from a file; set `SKILL_MASTER_FULL_TIMING=1` for the full size, as the Linux CI jobs do.

```bash
claude plugin validate . && claude plugin validate ./plugins/skill-master
```

Bump `version` in `plugins/skill-master/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` together when releasing.
