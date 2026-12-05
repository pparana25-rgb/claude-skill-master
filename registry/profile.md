# skill-master profile

## Workload (inferred 2026-12-04 from 54 session titles 2026-06-06..2026-12-04 and stated preferences; confirm with the user)
- Main: PANTHER, a Python options-trading research app (yfinance scans, watchlists and filters, Streamlit UI, background threads, walk-forward backtests, pre-registered tests, git tags and releases, a white paper). About 30 sessions, June to now.
- Options strategy backtests (wheel vs buy-and-hold); repos options-filter, wheelhouse.
- Game design and development: Roblox (Luau), level-design outlines.
- Documents: editing existing PDFs, illustrated PDFs, white papers.
- Personal tech help: Windows display and drivers, router and Wi-Fi, Android tablets, device video formats.
- Claude setup: settings, connectors, memory files, MCP config, this repo.
- Stated stack: Python, R, FastAPI, Next.js/React, ML and data.
- Environments: Windows laptop (Claude Code CLI, Remote Control) and claude.ai cloud sessions.

## Standing decisions (audit 2026-12-04; usage history insufficient, so workload fit only; all proposed until the user confirms; see audits/2026-12-04.md)
- superpowers, prompt-design → keep — proposed 2026-12-04 — dev loop for the main app; Claude-setup work
- roblox-dev → keep; project-off:<PANTHER and other non-Roblox repos> — proposed 2026-12-04 — only Luau coverage; noise elsewhere
- council, skilldb, pdf-viewer → watch — proposed 2026-12-04 — cheap; settle with real usage
- agent-protocols, engineering → replace-with:superpowers — proposed 2026-12-04 — duplicate dev process; agent-protocols injects ~2.2K tokens each start
- carta-cap-table, carta-investors, databricks, security-guidance, agent-memory, pixeltable → remove — proposed 2026-12-04 — hooks act every session outside the workload
- agentic-council, agent-army, adaptive-agent, desktop-commander, gitkraken, omniout, ai-firstify → remove — proposed 2026-12-04 — duplicate superpowers or built-ins
- lseg, daloopa, bigdata-com, sp-global, brightdata-plugin, nimble, airtable, figma, datarobot-agent-skills, ruflo-ai-team, airwallex-agentos → remove unless the user has the account — proposed 2026-12-04 — account-gated
- twilio-developer-kit, qt-development-skills, qdrant, incident-io, sanity, servicenow-sdk, docker-skills, data, finance, legal, operations, product-management, productivity, design, enterprise-search, bio-research → remove — proposed 2026-12-04 — outside the workload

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
  - own skills proposed (proposals/2026-12-04-own-skills.md): options-analytics, yfinance-data-layer, streamlit-threads-migrate, backtest-rigor, python-release, windows-help; waiting on the user's pick
- Open questions for the user: vendor accounts (LSEG etc.), Cowork use of the knowledge-work suites, Docker, credential-holding repos
- Re-audit on the laptop once the usage ledger spans 14 days or more

## Preferences
- Recommend only. The user installs, removes and disables plugins.
- Blunt and concise; evidence before recommendations.
