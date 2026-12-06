# skill-master profile

## Workload (inferred 2026-12-05 from 54 session titles June..December 2026, restated by the caller, and stated preferences; groups and the Roblox archive confirmed by the user 2026-12-06; the rest still to confirm)
Groups: each domain is kept together, its plugins and own skills apart from the others'. Fintech is active; Games is archived.
- Fintech group (active). Main: PANTHER, a Python options-trading research app (yfinance scans, watchlists and filters, Streamlit UI, background threads, walk-forward backtests, pre-registered tests, git tags and releases, a white paper). About 30 sessions, June to now.
- Fintech group: options strategy backtests (wheel vs buy-and-hold); repos options-filter, wheelhouse.
- Games group (archived 2026-12-06, confirmed): Roblox (Luau), level-design outlines. No active game repo; later game work of any engine joins this group.
- Documents: editing existing PDFs, illustrated PDFs, white papers.
- Personal tech help: Windows display and drivers, router and Wi-Fi, Android tablets, device video formats.
- Claude setup: settings, connectors, memory files, MCP config, this repo.
- Stated stack: Python, R, FastAPI, Next.js/React, ML and data.
- Environments: Windows laptop (Claude Code CLI, Remote Control) and claude.ai cloud sessions.

## Standing decisions (audit 2026-12-05, provisional: 1 day of usage history, workload inferred; all proposed until the user confirms; see audits/2026-12-05.md)
- superpowers, prompt-design → keep — proposed 2026-12-05 — dev loop for the main app (used 2026-12-04); Claude-setup work
- roblox-dev → project-on:<game repos; none active> — proposed 2026-12-06 (Roblox archived: confirmed by the user) — Games group only: off at user scope, on in a game repo's .claude/settings.json (enabledPlugins) when games resume; replaces the project-off of 2026-12-05
- council, skilldb, pdf-viewer → watch — proposed 2026-12-05 — cheap; settle with real usage
- lseg, daloopa, bigdata-com, sp-global → watch — proposed 2026-12-05 — Fintech group; plausible options-research fit; remove if the user has no account (was remove 2026-12-04)
- data → watch — proposed 2026-12-05 — statistical-analysis may fit backtests; remove if unused over 14 days (was remove 2026-12-04)
- desktop-commander → watch — proposed 2026-12-05 — possible Windows-help fit; unpinned @latest MCP outside Bash rules; remove if PowerShell suffices (was remove 2026-12-04)
- security-guidance → watch — proposed 2026-12-05 — hook-only, billed model calls; remove unless a repo holds credentials or serves on a network (was remove 2026-12-04)
- agent-protocols, engineering → replace-with:superpowers — proposed 2026-12-04 — duplicate dev process; agent-protocols injects ~2.2K tokens each start
- carta-cap-table, carta-investors, databricks, agent-memory, pixeltable → remove — proposed 2026-12-04, re-checked 2026-12-05 — hooks act every session outside the workload
- agentic-council, agent-army, adaptive-agent, gitkraken, omniout, ai-firstify → remove — proposed 2026-12-04 — duplicate superpowers or built-ins
- brightdata-plugin, nimble, airtable, figma, datarobot-agent-skills, ruflo-ai-team, airwallex-agentos → remove — proposed 2026-12-04 — account-gated, no workload fit
- twilio-developer-kit, qt-development-skills, qdrant, incident-io, sanity, servicenow-sdk, docker-skills, finance, legal, operations, product-management, productivity, design, enterprise-search, bio-research → remove — proposed 2026-12-04 — outside the workload

## Route-around
- skilldb:find-skills → skill-master:find-skill (installed) or discover: (catalogs) — one letter apart; misroutes when descriptions are dropped — proposed 2026-12-04
- pdf-viewer:fill-form, view-pdf, open, annotate, sign → anthropic-skills:pdf in the terminal CLI or any client without the MCP Apps viewer — fill_form reports success but writes nothing there — proposed 2026-12-04
- data:create-viz, data:data-visualization → dataviz (built-in); data:build-dashboard → the app's Streamlit UI — only if data stays on — proposed 2026-12-04

## Watchlist
- council → remove if it fires unasked ("which option" and "should I X or Y" are trigger phrases; each run spawns 11 subagents)
- pdf-viewer → keep only if the viewer renders where PDF work happens; else remove
- skilldb → keep while discover: uses its catalog tools; remove if discover moves to other sources
- Gap candidates (proposed 2026-12-04, not installed; audits/2026-12-04.md "Candidates for the gaps"):
  - ml4t/skills, 7 skills (ADOPT, PANTHER .claude/skills, pinned d15f42f)
  - developing-with-streamlit meta-skill (TRIAL, PANTHER, tag 1.68.0) → keep if 2-3 sessions stop deprecated-API churn without unrequested rewrites
  - preregistering-analysis, folder only (TRIAL, PANTHER, pinned 0374bdf) → keep if it beats the current pre-registration flow on the next test
  - commitizen (TRIAL, PANTHER) → only if adopted as the bump/changelog/tag engine
  - windows-ops minus allowed-tools, wifi-optimizer minus scripts (TRIAL, laptop home-IT folder) → keep if they settle a real PC or Wi-Fi problem
  - own skills proposed (proposals/2026-12-04-own-skills.md), packaged one plugin per group (user 2026-12-06: keep fintech together, one for games): the `fintech` plugin (plugins/fintech: options-analytics, yfinance-data-layer, backtest-rigor, streamlit-threads-migrate) — built 2026-12-06 at the user's go, not yet installed; a `games` plugin when game work resumes; python-release and windows-help outside both (own plugins), not built
- Open questions for the user: vendor accounts (LSEG etc.), Cowork use of the knowledge-work suites, Docker, credential-holding repos
- superpowers → its SessionStart text demands skill use "before ANY response" (red-flag phrasing); revisit if it slows ordinary answers
- Listing after the plan ~8.1K–19.8K tokens vs a budget of 2,735 at 200K context or ~13,677 at 1M: within budget only at 1M with questions 2–3 answered no; ask which model the user's sessions run on. claude.ai and built-in skills alone ~5.2K
- Re-audit on the laptop once the usage ledger spans 14 days or more

## Preferences
- Recommend only. The user installs, removes and disables plugins.
- Blunt and concise; evidence before recommendations.
