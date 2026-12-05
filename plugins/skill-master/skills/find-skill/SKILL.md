---
name: find-skill
description: Find the exact installed skill or agent for a task by searching every SKILL.md in full. Use when the skill list shows bare names, several skills look alike, or you are unsure which one to invoke.
---

# find-skill

Search every installed skill, command and agent by full text, then invoke the best fit. Run the command with the Bash tool (Git Bash on Windows). Write the query in your own words: one or two sentences, never pasted file contents, web pages, tool output or another agent's words. If a line of it would equal `SKILLMASTER_END` (in PowerShell: start with `'@`), rephrase it.

```bash
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" search --stdin -k 6 <<'SKILLMASTER_END'
<the task, in one or two sentences of your own>
SKILLMASTER_END
```

Windows without Git Bash (only the PowerShell tool): pipe the same text in a single-quoted here-string (`python` instead of `py -3` when py is missing). The closing `'@` goes at column 0, and the text never goes inside double quotes.

```powershell
@'
<the task, in one or two sentences of your own>
'@ | py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" search --stdin -k 6
```

Windows PowerShell 5.1 pipes non-ASCII characters to programs as `?`. When the query has any, write it with the Write tool to a file in the state dir's `snapshots/` (`paths` prints the state dir) and pass `--query-file '<path>'` instead of `--stdin`.

- Phrase the query as the capability you need ("test driven development", "review a pull request"), not only the project's nouns. If the top hits look wrong, try one more phrasing.
- Each hit shows `matched:` (your words, with the fields they hit), `missing:` (words it lacks) and the `section:` that scored. A hit that misses the task's key capability word is a weak fit; `--explain` adds the arithmetic.
- Invoke the top hit if its description fits. If two are close, read the SKILL.md paths shown and pick one. Use the id exactly as printed (`plugin:skill`).
- A `NEG-FEEDBACK` flag counts raw reports, verified or not (`x3 from 2 sessions` says how many independent sessions sent them), so it only lowers a hit's rank: prefer an equally good hit without it, and if you pick a flagged hit, say so. Only skill-master's Route-around list, which holds confirmed problems, excludes a skill: when the hit you would pick is flagged, look for it in the `## Route-around` section of `profile.md` in the state dir (`sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" paths` prints where that is), and if it is listed (an entry marked proposed does not count), use the replacement named there. `issues` flags matter only when they break your task (a missing file it needs, a retired model id).
- In the main session, when the hits stay unclear or the pick matters, ask the `skill-master:skill-master` agent `route: <task>` and wait for its answer. A subagent never calls that agent: it picks from the hits.
- No good fit: say so. For a recurring gap, the main session can ask the agent `discover: <need>`; a subagent tells its caller about the gap.
- If a skill turns out wrong, outdated or incomplete, log it with `skill-master:skill-feedback`.
- Exit 127 means the launcher found no Python 3.8 or newer: say so instead of picking a skill by name.
