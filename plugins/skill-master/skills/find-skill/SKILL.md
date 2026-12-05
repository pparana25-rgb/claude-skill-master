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

- Phrase the query as the capability you need ("test driven development", "review a pull request"), not only the project's nouns. If the top hits look wrong, try one more phrasing.
- Invoke the top hit if its description fits. If two are close, read the SKILL.md paths shown and pick one. Use the id exactly as printed (`plugin:skill`).
- Hits flagged `NEG-FEEDBACK` or `issues` are risky: prefer an alternative unless nothing else fits.
- No good fit: say so. For a recurring gap, ask the `skill-master:skill-master` agent: `discover: <need>`.
- If a skill turns out wrong, outdated or incomplete, log it with `skill-master:skill-feedback`.
- Exit 127 means the launcher found no Python 3.8 or newer: say so instead of picking a skill by name.
