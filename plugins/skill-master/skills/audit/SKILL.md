---
name: audit
description: Audit installed skills and plugins with the skill-master agent and get a keep / project-off / remove plan backed by usage, overlap, cost and hook evidence.
disable-model-invocation: true
---

Run the `skill-master:skill-master` agent with the prompt `audit $ARGUMENTS`.

When it returns, show the user its action list as written (it is grouped by where they act), then any questions it raised.

There is no agent mode for applying a project-level disable. Only when the user approves a `project-disable` line from the plan, run it yourself with the Bash tool (Git Bash on Windows): first without `--apply` to show the change, then with it. `<repo>` is the repo's path and each `<key>` a `<plugin>@<origin>` key from the plan:

```bash
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" --project '<repo>' project-disable '<key>' ...
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" --project '<repo>' project-disable '<key>' ... --apply
```

Windows without Git Bash: `py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" --project '<repo>' project-disable '<key>' ... --apply` (`python` when py is missing). Values go in single quotes; if one would contain a single quote, `$`, a backtick or a newline, do not run the command. Then remind the user to commit `.claude/settings.json` in that repo so every environment, cloud sessions included, picks it up.
