---
name: audit
description: Audit installed skills and plugins with the skill-master agent and get a keep / project-off / remove plan backed by usage, overlap, cost and hook evidence.
disable-model-invocation: true
---

Run the `skill-master:skill-master` agent with the prompt `audit $ARGUMENTS`.

When it returns, show the user its action list as written (it is grouped by where they act), then any questions it raised. Do not apply project-level disables unless the user says so; if they do, run the agent again with `apply project-disable <keys> in <repo path>`.
