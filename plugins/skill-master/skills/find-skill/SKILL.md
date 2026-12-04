---
name: find-skill
description: Find the exact installed skill or agent for a task by searching every SKILL.md in full. Use when the skill list shows bare names, several skills look alike, or you are unsure which one to invoke.
---

# find-skill

Search every installed skill, command and agent by full text, then invoke the best fit.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" search --stdin -k 6 <<'EOF'
<the task, in one or two sentences>
EOF
```

- Phrase the query as the capability you need ("test driven development", "review a pull request"), not only the project's nouns. If the top hits look wrong, try one more phrasing.
- Invoke the top hit if its description fits. If two are close, read the SKILL.md paths shown and pick one. Use the id exactly as printed (`plugin:skill`).
- Hits flagged `NEG-FEEDBACK` or `issues` are risky: prefer an alternative unless nothing else fits.
- No good fit: say so. For a recurring gap, ask the `skill-master:skill-master` agent: `discover: <need>`.
- If a skill turns out wrong, outdated or incomplete, log it with `skill-master:skill-feedback`.

If `${CLAUDE_PLUGIN_ROOT}` did not expand, locate the script with `find ~/.claude -path '*skill-master/scripts/skillmaster.py' | head -1`.
