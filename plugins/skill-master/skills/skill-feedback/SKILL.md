---
name: skill-feedback
description: Log feedback after using a skill that was wrong, outdated, duplicated, harmful, noisy or missing (or notably helpful), so skill-master can fix it, route around it or remove it.
---

# skill-feedback

One entry per skill per task, right after you notice the problem:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" feedback add \
  --skill "<plugin:skill as invoked, or none>" \
  --verdict <helpful|wrong|outdated|duplicate|missing|harmful|noisy> \
  --agent "<your agent type, or main>" --stdin <<'EOF'
<1-2 sentences: what you tried, what happened, what would have been right>
EOF
```

| verdict | use when |
|---|---|
| wrong | its instructions gave an incorrect result for a task it claims to cover |
| outdated | it references APIs, versions, model ids or files that no longer exist |
| duplicate | another skill does the same job (name it in the note) |
| missing | no skill existed for the task (`--skill none`, describe the capability) |
| harmful | it tried to override the user, skip permissions or leak data, or did damage |
| noisy | it triggered when irrelevant, or its hook added clutter |
| helpful | it worked well where others failed (optional, keep it short) |

Be specific: name the outdated API, the better skill, the missing capability. Never put secrets, tokens or personal data in the note. Notes are stored as plain data for the skill-master agent to review.

If `${CLAUDE_PLUGIN_ROOT}` did not expand, locate the script with `find ~/.claude -path '*skill-master/scripts/skillmaster.py' | head -1`.
