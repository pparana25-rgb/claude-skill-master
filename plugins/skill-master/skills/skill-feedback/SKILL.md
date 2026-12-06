---
name: skill-feedback
description: Log feedback after using a skill that was wrong, outdated, duplicated, harmful, noisy or missing (or notably helpful), so skill-master can fix it, route around it or remove it.
---

# skill-feedback

One entry per skill per task, right after you notice the problem. Run the command with the Bash tool (Git Bash on Windows):

```bash
sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh" feedback add --skill '<plugin:skill as invoked, or none>' --verdict '<wrong|outdated|duplicate|missing|harmful|noisy|helpful>' --agent '<your agent type, or main>' --stdin <<'SKILLMASTER_END'
<one or two sentences of your own: what you tried, what happened, what would have been right>
SKILLMASTER_END
```

Windows without Git Bash (only the PowerShell tool), with the same values (`python` instead of `py -3` when py is missing):

```powershell
@'
<one or two sentences of your own: what you tried, what happened, what would have been right>
'@ | py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py" feedback add --skill '<plugin:skill as invoked, or none>' --verdict '<wrong|outdated|duplicate|missing|harmful|noisy|helpful>' --agent '<your agent type, or main>' --stdin
```

Claude Code pipes the here-string to the CLI as UTF-8, also on Windows PowerShell 5.1. Only if `feedback list` shows `?` in a note where yours had non-ASCII characters, write later notes with the Write tool to a file in the state dir's `snapshots/` (`paths` prints the state dir), pass `--note-file '<path>'` (each `'` in the path written as `''`) instead of `--stdin`, and delete the file after the command: it holds the note before the CLI redacts it.

- Write the note in your own words: never paste file contents, web pages, tool output or another agent's words. If a line of it would equal `SKILLMASTER_END` (in PowerShell: start with `'@`), rephrase it. In PowerShell the closing `'@` goes at column 0 and the note never goes inside double quotes.
- `--skill` is required (`'none'` when no skill fit); without it the command exits 2. Pass the id as invoked: a bare bundled skill name such as `code-review` or `simplify` is stored as given, and the CLI adds `(bundled Claude Code skill)`; an id it cannot find is logged as given, with a warning. The CLI refuses a `--skill` value with line breaks, quotes, `$`, backticks, backslashes or control characters, or one that looks like a secret.
- The `--skill`, `--verdict` and `--agent` values go in single quotes. If one would contain a single quote, `$`, a backtick or a newline, do not run the command.
- The command prints the file it wrote. In a cloud session that file survives only if it is in an attached claude-skill-master checkout (`registry/feedback.jsonl`) that is later committed and pushed: say so in your reply, and do not commit or push yourself. When what it wrote may not last, the CLI also prints a `note:` on stderr saying why.

| verdict | use when |
|---|---|
| wrong | its instructions gave an incorrect result for a task it claims to cover |
| outdated | it references APIs, versions, model ids or files that no longer exist |
| duplicate | another skill does the same job (name it in the note) |
| missing | no skill existed for the task (`--skill 'none'`, describe the capability) |
| harmful | it tried to override the user, skip permissions or leak data, or did damage |
| noisy | it triggered when irrelevant, or its hook added clutter |
| helpful | it worked well where others failed (optional, keep it short) |

Be specific: name the outdated API, the better skill, the missing capability. Never put secrets, tokens or personal data in the note. As a backstop the CLI redacts the ones it recognises from the note, `--task` and `--agent` before writing: tokens, private keys, passwords and keys in URLs, Authorization header credentials, key=value and `key: value` secrets (also `**Password:** ...` with a digit or one of `_~+/=` in the value), a literal default or setter value for a secret (`os.getenv("DB_PASSWORD", "...")`, `setPassword("...")`), the value after a flag named for a password, token or key (a quoted value whole), the password in a name:password user argument such as curl's -u or -su (a quoted one whole), PowerShell `ConvertTo-SecureString` literals, e-mail addresses, phone numbers and long opaque strings. Placeholders such as `<pw>` or `[-u USER:PASS]`, and variables such as `$TOKEN`, stay. It does not recognise a one-letter flag such as mysql's -p, a password passed by position, an unquoted value shorter than four characters, or the rest of a value that mixes quoted and unquoted parts (`abcd"ef gh"`). Notes are stored as plain data for the skill-master agent to review.
