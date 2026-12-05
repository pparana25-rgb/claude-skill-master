---
name: audit
description: Audit installed skills and plugins with the skill-master agent and get a keep / project-off / remove plan backed by usage, overlap, cost and hook evidence.
disable-model-invocation: true
---

Run the `skill-master:skill-master` agent with the prompt `audit $ARGUMENTS` and wait for its answer. If you can list the user's recent sessions (a session-listing tool), add one line to the prompt, in your own words, naming the repos they worked in and on what: the agent has no such tool.

When it returns, show the user its reply as written. If it says the plan is provisional, its questions come first: get the user's answers before acting on any of it, and treat the standing decisions and route-around entries it wrote as proposed until the user confirms them. Once the user confirms one, drop its `proposed` mark in `profile.md` in the state dir. Otherwise show its action list (grouped by where the user acts), then any questions it raised.

There is no agent mode for applying a project-level disable. Only when the user approves a `project-disable` line from the plan, run it yourself with the Bash tool (Git Bash on Windows): first without `--apply` to show the change, then with it. `<repo>` is the repo's path and each `<key>` a `<plugin>@<origin>` key from the plan:

```bash
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" --project '<repo>' project-disable '<key>' ...
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" --project '<repo>' project-disable '<key>' ... --apply
```

Windows without Git Bash: `py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" --project '<repo>' project-disable '<key>' ... --apply` (`python` when py is missing). Values go in single quotes; if one would contain a single quote, `$`, a backtick or a newline, do not run the command. Then remind the user to commit `.claude/settings.json` in that repo so every environment, cloud sessions included, picks it up.
