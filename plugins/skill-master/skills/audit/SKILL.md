---
name: audit
description: Audit installed skills and plugins with the skill-master agent and get a keep / project-off / remove plan backed by usage, overlap, cost and hook evidence.
disable-model-invocation: true
---

Run the `skill-master:skill-master` agent with the prompt `audit $ARGUMENTS` and wait for its answer. If you can list the user's recent sessions (a session-listing tool), add one line to the prompt, in your own words, naming the repos they worked in and on what: the agent has no such tool.

When it returns, show the user its reply as written. It never calls a hook-only plugin (`no_invocation_signal_plugins`) unused, since hooks leave no sign of use; it may ask the user about such plugins instead. If it says the plan is provisional, its questions come first: get the user's answers before acting on any of it, and treat the standing decisions and route-around entries it wrote as proposed until the user confirms them. Once the user confirms one, drop its `proposed` mark in `profile.md` in the state dir. Otherwise show its action list (grouped by where the user acts), then any questions it raised.

There is no agent mode for applying a project-level disable. Only when the user approves a `project-disable` line from the plan, run it yourself with the Bash tool (Git Bash on Windows): first without `--apply` to show the change, then with it. `<repo>` is the repo's path and each `<key>` a `<plugin>@<origin>` key from the plan:

```bash
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" project-disable '<key>' ... --project-dir '<repo>'
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" project-disable '<key>' ... --project-dir '<repo>' --apply
```

Windows without Git Bash, the same pair with the PowerShell tool (`python` instead of `py -3` when py is missing):

```powershell
py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" project-disable '<key>' ... --project-dir '<repo>'
py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" project-disable '<key>' ... --project-dir '<repo>' --apply
```

Values go in single quotes. If a key would contain a single quote, `$`, a backtick or a newline, do not run the command. A path may contain a single quote: write each `'` as `'\''` in Bash and as `''` in PowerShell. Never run one that contains a newline.

What it prints:
- `no change:` the keys are already off; nothing was written.
- `written:` and a request to commit: remind the user to commit `.claude/settings.json` in that repo so every environment, cloud sessions included, picks it up. If it says the folder is `not in a git repo`, tell the user that only sessions on this machine see the change.
- The file `changed while this ran`, or is `locked by another run`: nothing was written; run it once more.

`project-disable` refuses (exit 2) the home folder, a folder that holds the Claude config dir, a folder that does not exist and a symlinked `.claude` or `settings.json`. Tell the user why, and never edit the file by hand instead. It keeps the file's indentation, key order and line endings, so the diff shows only the keys it changed.
