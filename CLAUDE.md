# claude-skill-master

Plugin marketplace (`.claude-plugin/marketplace.json`) with one plugin, `plugins/skill-master/`, plus `registry/`, which is the skill-master state dir whenever this repo is checked out at `~/claude-skill-master` or `/home/user/claude-skill-master`.

- Tests: `python3 -m unittest discover -s tests -v` (Windows: `py -3 -m unittest discover -s tests -v`). Keep `scripts/skillmaster.py` stdlib-only and Python 3.8 compatible.
- Validate: `claude plugin validate . && claude plugin validate ./plugins/skill-master`.
- Manual runs and tests never touch real state: pass a temp `--state-dir` (global flags go before the command), plus `--claude-home` and `--project` where they matter. Subprocess tests also set `HOME`, `USERPROFILE`, `CLAUDE_CONFIG_DIR` and `SKILL_MASTER_HOME` to temp paths. Never run `usage` or `report` against the real `~/.claude` without `--no-record`.
- Release: bump `version` in `plugins/skill-master/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` together.
- `registry/feedback.jsonl` and `registry/usage-events.jsonl` are append-only records: never rewrite or reorder them.
- The agent prompt (`agents/skill-master.md`), the three skills (`find-skill`, `skill-feedback`, `audit`), the launcher (`scripts/skillmaster.sh`: POSIX sh, LF endings), `README.md` and the script's CLI must stay in sync: renaming a command or flag means updating all of them and the tests. `tests/test_prompts.py` parses every command line in the prompts and docs with the CLI's own parser.
