# registry

skill-master's state when this repo is checked out (see ../README.md, "Where data lives").

- `profile.md`: workload, standing decisions, route-around list, watchlist. Maintained by the agent; edit it freely to correct it.
- `feedback.jsonl`: feedback from agents about skills. Append-only.
- `usage-events.jsonl`: skill, agent and MCP usage mined from transcripts. Append-only.
- `audits/`: dated audit reports.
- `proposals/`: dated outlines of skills the agent could author for workload gaps.
- `snapshots/` and `inventory.json`: raw JSON from `report --save` and `inventory --save` (git-ignored).

In a cloud session, changes here survive only if they are committed and pushed: every session starts from a fresh clone. `.gitattributes` merges the two `.jsonl` ledgers line by line (`merge=union`), so appends made on two machines do not conflict.
