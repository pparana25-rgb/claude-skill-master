# Own-skill outlines (2026-12-04)

Outlines for the six workload gaps that no vetted third-party skill covers (see `audits/2026-12-04.md`, "Candidates for the gaps").
Written by the discover pass after it rejected or trialled the candidates. Status 2026-12-06: options-analytics, yfinance-data-layer, streamlit-threads-migrate and backtest-rigor are written, in the `fintech` plugin (plugins/fintech/skills/). python-release and windows-help are not written yet.

Where they would live: a small plugin in this repo (reaches the laptop and claude.ai) or the PANTHER repo's `.claude/skills/` (reaches every session in that repo, cloud included). Skills under `~/.claude/skills` on the laptop do not reach cloud sessions.

## Options analytics: `options-analytics`

Name: options-analytics. Keep the source in your claude-skill-master repo (for example a small panther plugin) and enable or copy it for PANTHER (.claude/skills/options-analytics/).

Description (261 characters, about 91 listing tokens): "Options math in Python: Black-Scholes, binomial American pricing, Greeks, implied volatility solving, IV rank and percentile, skew and term structure from yfinance option chains. Use when writing, reviewing or testing PANTHER options pricing or volatility code."

The body must cover:

1. **Conventions, with no silent defaults.** T is in years, from the as-of time to 16:00 ET on expiry, with the intraday fraction so 0DTE works. r is continuous: ^IRX/100, saved with the data and labelled an approximation. q is the dividend yield, or escrowed discrete dividends. State the Greek units: vega per vol point, theta per calendar day, rho per 1%, ×100 multiplier. A missing input raises an error; never fall back to 30% IV or a 5% rate.

2. **Pricing.** Vectorised Black-Scholes-Merton with q (numpy plus scipy.special.ndtr) for European-style ^SPX, ^NDX, ^RUT and VIX options. CRR or Leisen-Reimer binomial with discrete dividends for American equity and ETF options. Checks: price bounds, put-call parity (European only), the tree in European mode against BSM, and an early-exercise premium that is ≥0 and exactly 0 for calls with no dividends.

3. **IV solve.** Check no-arbitrage bounds first, then run scipy.optimize.brentq on [1e-4, 5]. On failure return NaN plus a reason code (no bid, crossed market, below intrinsic, above the upper bound), never a clamped value. Invert the binomial price for American quotes. Recompute IV from the bid/ask mid instead of trusting Yahoo's impliedVolatility column.

4. **yfinance 1.8 chain hygiene.**
   - Use Ticker.options and option_chain(date), which returns calls, puts and the underlying quote. Use that quote rather than calling .info in loops.
   - Filters: bid > 0, ask > 0, a cap on spread/mid, minimum open interest or volume, and a check for a stale lastTradeDate.
   - Quotes are about 15 minutes delayed; cache results and back off on HTTP 429.
   - Keep pricing functions pure, with no I/O, so Streamlit background threads and st.cache_data can call them.
   - Unit tests use saved chain fixtures and never touch the network.

5. **IV rank and percentile.** yfinance has no IV history, so save a daily 30-day constant-maturity ATM IV into PANTHER's own store, interpolating total variance between the two bracketing expiries. IVR = (IV − min)/(max − min). IVP = the share of the prior 252 sessions with IV below today's. Report the window and the sample size, and refuse to compute below a minimum. For indices, ^VIX, ^VXN or ^RVX history can stand in. Never substitute realised vol without labelling it.

6. **Skew and term structure.** F = S·e^((r−q)T) and k = ln(K/F). ATM means at-the-money-forward; say so. Compute the 25-delta risk reversal and butterfly from deltas built on the recomputed IVs, and state the sign convention (put minus call). Term structure is ATM IV per expiry plus 30, 60 and 90-day constant-maturity points. Flag earnings bumps (using Ticker.calendar for the same ticker), backwardation, and calendar arbitrage (total variance falling as T rises at fixed k).

7. **Tests for pre-registered work.**
   - Golden values from Hull: S=42, K=40, r=0.10, σ=0.20, T=0.5 gives a call of 4.76 and a put of 0.81.
   - Put-call parity, Greeks against central finite differences, and an IV round-trip.
   - CRR converging to BSM, and hypothesis property tests (price monotone in σ and T).
   - Fixed as-of dates and stored chain snapshots so walk-forward runs reproduce. Log the data snapshot id and the parameters with each run.

Seed it from the MIT sources and keep their notices: the Greek formulas in staskh's black_scholes.py; from dongzhuoyao, the second-order Greeks table, the binomial checks and the iv-surface filters and arbitrage tests. Leave out the errors listed above.

## yfinance and market data: `yfinance-data-layer`

Name: yfinance-data-layer. Put it in claude-skill-master as a new plugin, e.g. plugins/panther-dev/skills/yfinance-data-layer/SKILL.md listed in .claude-plugin/marketplace.json, so it reaches both the Windows CLI and claude.ai. Or put it in PANTHER/.claude/skills/.

Description (274 chars, ~96 listing tokens): 'Use when code fetches, caches or tests yfinance/Yahoo data: HTTP 429 or YFRateLimitError, empty DataFrames, adjusted vs as-traded prices, splits/dividends, repair=True, option chains with zero bid/ask or bad IV, exchange calendars, DTE, time zones. PANTHER data-layer rules.'

The body must cover:

1. 429s. Ticker.history re-raises YFRateLimitError, but yf.download catches per-ticker errors and returns an empty frame. So treat an empty result as 'unknown': never 'not found', and never cached. Share one process-wide limiter between the Streamlit thread and the background threads. On a 429, cool down for minutes, not seconds. yf.config.network.retries (default 0; backoff 1/2/4 s) covers only timeouts and connection errors, not 429. Never retry a bad-expiry ValueError.

2. Caching is PANTHER's job. yfinance's SQLite cache (%LOCALAPPDATA%\py-yfinance; move it with yf.set_tz_cache_location) holds only time zones, cookies and ISINs. Its in-process LRU (64 entries) memoizes history requests whose end is more than 30 min in the past, so a long-running Streamlit process won't see later re-adjustments. Disk-cache keyed by ticker, interval, window, auto_adjust and repair. Treat closed sessions as immutable until Ticker.actions shows a new split or dividend. Give chains a TTL of minutes while the market is open.

3. Adjustments. Close is split-adjusted even with auto_adjust=False; Adj Close (or auto_adjust=True) also back-adjusts dividends. As-traded prices need the cumulative split factor from Ticker.splits. end is exclusive. repair=True fixes missing split and dividend adjustments and 100x unit errors (US data is the most reliable; it costs extra requests). Store these flags with every dataset. In walk-forward tests, adjusted series leak later dividends and splits.

4. Chains. bid/ask 0.0 means no quote; OI can read 0 off-hours; IV 1e-5 means Yahoo did not compute it; volume can be NaN; lastTradeDate can be days old. IV is invalid whenever either side is 0, not only when it is below 1e-3. A snapshot taken while XNYS is closed is 'market closed', not 'illiquid'. Strikes are as-traded: never join stored pre-split chains with re-downloaded split-adjusted history. Recompute IV only from two-sided mids above intrinsic value, with T measured to the expiry-day close in ET and floored above 0.

5. Calendars and time zones. Use exchange_calendars XNYS: sessions_in_range, sessions_distance for trading-day DTE, early_closes for the 13:00 ET half days, and is_open_on_minute. Count both regular_holidays and adhoc_holidays (e.g. 2025-01-09). Take expiries from Ticker.options, not computed third Fridays: when the Friday is a holiday, such as Good Friday, contracts expire the trading day before. Store UTC, derive trade dates in America/New_York, and read the zone from history_metadata['exchangeTimezoneName'].

6. Threads and versions. download() got a thread-safety fix in 1.2.2 and became reentrant in 1.4.0; threads=N has been honoured since 1.8.0. Ticker.options is cached per Ticker object, so create fresh Tickers for each scan in long-lived processes. Pin yfinance>=1.8,<2 and re-check these notes on every upgrade.

7. Tests. Write pre-registered pytest cases on recorded Yahoo JSON fixtures, with no live network; cloud sessions may block query1/query2.finance.yahoo.com, fc.yahoo.com, guce.yahoo.com and consent.yahoo.com. Cases:
   - a weekend chain with zero quotes
   - a 429 in single and batch fetches
   - a split day (as-traded vs adjusted)
   - a DST switch and an early-close session
   - a holiday-shifted expiry
   - 0DTE

## Streamlit: `streamlit-threads-migrate`

Companion skill to keep in claude-skill-master and copy into PANTHER/.claude/skills/ next to the official loader.

Name: streamlit-threads-migrate.

Description (290 chars): 'Use for Streamlit background threads or jobs, "missing ScriptRunContext", UI freezing during scans or backtests, st.experimental_*, st.cache or use_container_width migration, and "Port 8501 is not available" on Windows. Complements developing-with-streamlit: threads, migration, ports only.'

The body must cover:

1. Scope: check the installed version first (`python -c "import streamlit; print(streamlit.__version__)"`). Defer everything else to developing-with-streamlit. Streamlit 1.66+ needs Python 3.11+. Never upgrade without asking.
2. Migration map, from Streamlit 1.68's own table of removed names (each raises an AttributeError naming the replacement): st.cache -> st.cache_data for data, or st.cache_resource for clients, models and executors (the old allow_output_mutation=True); experimental_memo -> cache_data; experimental_singleton -> cache_resource; experimental_rerun -> st.rerun; experimental_get/set_query_params -> st.query_params (removed in 1.54); experimental_fragment/dialog/data_editor/connection/user -> fragment/dialog/data_editor/connection/user; beta_* -> the unprefixed name; use_container_width=True -> width='stretch', False -> width='content' (keep an integer width). Find every use at once with `rg -n "st\.(experimental_|beta_)|st\.cache\b|use_container_width"`, then run the app headless and read the console for remaining deprecation warnings.
3. Behavior traps: the old query-params API returned lists, while st.query_params[k] returns the last value as a str (use .get_all(k) for lists). cache_data returns a copy; cache_resource returns one object shared by all sessions, so lock it if you mutate it. st.rerun() in a callback halts the callback (1.63+), and st.rerun('<key>') reruns one keyed fragment.
4. Background jobs: one executor under @st.cache_resource (ThreadPoolExecutor for IO such as yfinance; ProcessPoolExecutor for pure-Python CPU-bound backtests). Each worker gets an immutable parameter snapshot and writes only its own job record. Never call st.* or st.session_state in a worker: writes land in a process-global mock state, and the only trace is a 'missing ScriptRunContext!' log line. Never attach add_script_run_ctx to a thread that outlives the run. Poll with @st.fragment(run_every='2s' if running else None) and call st.rerun() when the last job finishes. Catch worker exceptions into the record, and show elapsed time.
5. What these are not: @st.fragment(parallel=True) (1.58+) only overlaps slow fragments within one full run, and refresh_mode='background' (1.61+) only serves stale cached data while it refreshes. Neither lets the user start a scan and walk away.
6. PANTHER specifics: treat yfinance as not thread-safe (yf.download keeps module-level state), so use one fetch worker or a lock, with backoff. Persist finished scans and walk-forward results (parquet or SQLite) keyed by params, git tag and data snapshot, so pre-registered tests are reproducible and survive a browser refresh, which session_state does not. Without a heartbeat, a long job must not be marked stale.
7. Port 8501 on Windows: Streamlit tries 8502 and up only when server.port is unset. If it is set (CLI flag, STREAMLIT_SERVER_PORT or config.toml), Streamlit logs 'Port 8501 is not available' and exits. Find the owner with `Get-NetTCPConnection -LocalPort 8501 -State Listen | Select OwningProcess` or `netstat -ano | findstr :8501`, then `Get-Process -Id <pid>`, and stop an orphaned streamlit/python process only with the user's OK. EACCES means a Windows-reserved port range: check `netsh interface ipv4 show excludedportrange protocol=tcp`. Agent test runs use `--server.headless=true --server.address=127.0.0.1 --server.port=8765` and must be stopped afterwards; skip lsof.
8. Verify: AppTest for migrated pages; a grep check that worker modules contain no `st.`; and a headless run whose console shows no 'missing ScriptRunContext' or deprecation warnings.

## Backtest methodology: `backtest-rigor`

Write one skill to cover what remains after adopting ml4t and trialling preregistering-analysis.

Name: backtest-rigor. Put it in claude-skill-master as a skill in a small 'quant' plugin. Keep the frontmatter to name and description only, so it can also be uploaded to claude.ai.

Description (282 chars): "Backtest, walk-forward, scan or filter tuning, pre-registered test, \"is this edge real\": pre-register first, check look-ahead and survivorship (yfinance, option chains), overlapping-return SEs, trial counts, deflated Sharpe, White RC/SPA. Use before running or judging any backtest."

The body must cover:

1. **Pre-registration before any run.**
   - Fields: mechanism and falsifier, the universe rule, the data snapshot (pull date plus file checksums, because Yahoo revises history), the primary metric, and a decision rule (e.g. DSR >= 0.95, SPA consistent p < 0.05, OOS Sharpe > 0).
   - Also record the trial budget and fixed IS/walk-forward/OOS dates.
   - Freeze it as the file's first commit plus an annotated tag prereg/<slug>; use prereg.sh if installed.
   - Any later change makes the run exploratory, and the OOS period is consumed once.

2. **Look-ahead on this stack.**
   - Decide at t using data up to t, and fill at t+1 or later.
   - Fill options at mid plus a fraction of the spread, never at last price.
   - yfinance has no historical option chains, so backtest options only on forward-collected snapshots or a paid history; never use today's chain or IV.
   - Adjusted prices back-propagate future splits and dividends, which breaks price-level filters and strike moneyness.
   - Require the truncation test and the future-corruption test as pytest regression tests.

3. **Survivorship and universe.**
   - Use the universe as of each date.
   - yfinance lacks delisted names, so a scan universe built from today's list is biased upward. State that, or use a point-in-time source; keep terminal returns for names that delist.

4. **Walk-forward for rules-based scans.**
   - Anchored or rolling windows, with test windows that do not overlap.
   - Re-run the whole selection (thresholds and filters) inside each fold.
   - Purge and embargo at least the holding period at each boundary.
   - Report every fold and how the parameters drift; prefer a pooled plateau to the argmax.

5. **Overlapping returns.**
   - Never t-test overlapping trade returns.
   - Use daily book P&L, non-overlapping subsamples, or Newey-West, e.g. statsmodels .fit(cov_type='HAC', cov_kwds={'maxlags': h-1}) with h the holding period.
   - Report effective N (Kish or ACF), crediting Jimmy7892 effective_n.py (MIT) if you port it.

6. **Data snooping.**
   - Count every configuration tried, including abandoned ones.
   - DSR on per-period Sharpe, with N, the variance of Sharpe across trials, skew, and non-excess kurtosis (scipy kurtosis(fisher=False)).
   - White RC / Hansen SPA via arch.bootstrap.SPA, with losses = -returns against a benchmark. Report the consistent p-value; the upper one is the Reality Check. Use StepM to see which strategies survive.
   - BH-FDR across tickers; PBO via CSCV when choosing among a grid.

7. **Reporting.**
   - Raw and deflated Sharpe, each with its SE: about sqrt(1/years) for a Sharpe annualised from daily returns, not sqrt((1+S^2/2)/years).
   - Trial count, cost break-even, and the verdict against the frozen rule.
   - 'No edge' is a valid result.
   - Point to ml4t-deflated-sharpe and ml4t-purging-embargo for derivations instead of duplicating them.
   - Keep it under about 150 lines, and add 3 trigger evals: a quick-Sharpe question, a t-test on 30-DTE overlapping trades, and a 200-combination filter scan.

## Release flow: `python-release`

Name: python-release (listing about 98 tokens)

Description (279 characters): "Cut a release", "release vX.Y.Z", "bump the version", "tag a release", "publish a GitHub release" in a Python repo with pyproject.toml: one checked flow of preflight, tests, version bump, CHANGELOG, annotated tag, gh release and a rollback note. Not for plain commits or pushes.

The body must cover:

1) Preflight. Read-only; stop at the first failure and print a table.
- Run git fetch --tags origin.
- Check you are on the default branch, the tree is clean, and HEAD equals origin/<branch>.
- Find the last tag with git describe --tags --abbrev=0 --match "v[0-9]*". If there is none, this is a first release: ask, and default to 0.1.0.
- [project].version and any __version__ must equal the last tag.
- The target tag must not exist locally, on origin (git ls-remote --tags origin vX.Y.Z) or on GitHub (gh release view must fail).
- gh auth status must pass.
- --dry-run stops after printing the plan.

2) Test gate.
- Run the repo's own test command on that exact commit. For PANTHER that is pytest plus the pre-registered tests; read the command from CLAUDE.md or pyproject, never guess it.
- Any failure ends the flow before a file is touched.
- Record the SHA and the pass count for the notes.

3) One confirmation.
- Propose X.Y.Z from git log <last>..HEAD: breaking means major, feat means minor, anything else patch. On 0.x a breaking change means minor.
- Show the Keep a Changelog section (## [X.Y.Z] - YYYY-MM-DD; Added/Changed/Fixed/Removed; no empty headings; written for users), the files that will change, the tag, and where it will push and publish.
- Ask once (AskUserQuestion) for version, push and publish. Write nothing before a yes.

4) Write.
- Set the version with uv version X.Y.Z if the repo uses uv (stage uv.lock if it changed), with cz bump if Commitizen is configured, or by editing [project].version.
- Update every other place the version appears: grep for the old version, skipping CHANGELOG history.
- Move [Unreleased] into the new section and save that section as a UTF-8 notes file.
- Make one commit, "chore(release): vX.Y.Z", staging only those files and keeping the repo's attribution rules.

5) Tag.
- git tag -a vX.Y.Z -F <notes>, or -s if signing is set up. Never create a lightweight tag.
- Check that git cat-file -t vX.Y.Z prints "tag" and that git rev-parse "vX.Y.Z^{commit}" equals HEAD.

6) Publish.
- git push origin <branch>, then git push origin vX.Y.Z. Never --tags, never --force.
- gh release create vX.Y.Z --verify-tag --title vX.Y.Z --notes-file <notes>. Without --verify-tag, gh creates the tag itself from the default branch tip.
- Verify with gh release view and git ls-remote.
- On Windows, pass notes only by file, never inline (PowerShell quoting).
- If a push or gh call is refused (for example in a cloud session), stop and print the remaining commands to run on the laptop.

7) Rollback note. Print it with the result and keep it in RELEASING.md.
a) Nothing pushed yet: git tag -d vX.Y.Z, then git reset --hard HEAD~1. Preflight made sure the tree was clean, so this drops only the release commit.
b) Pushed or published: roll forward. Never move, reuse or delete a published tag; with immutable releases on, the name is permanent. Run git revert on the bad commits and release vX.Y.(Z+1) with a CHANGELOG line naming what it reverts. Edit the bad release's notes to warn readers, and mark the previous good one with gh release edit vPREV --latest.
c) To run the old version now: git switch --detach vPREV, reinstall (uv sync --frozen or pip install -e .), restart Streamlit, and restore any data or cache files the new version migrated.
Run gh release delete --cleanup-tag only when you explicitly ask for it and nothing has used the release yet.

8) Guardrails and output.
- Never trigger on plain commit or push requests.
- On any failure, report the current state and the exact recovery command.
- No force pushes and no tag rewrites.
- End with: version, commit SHA, tag type, test result, release URL and the rollback command.

Where it lives: a second plugin in claude-skill-master, for example plugins/release-flow/skills/python-release/SKILL.md, listed in .claude-plugin/marketplace.json. The laptop then gets it through claude plugin install, and claude.ai cloud sessions through Customize > Plugins > Add marketplace <you>/claude-skill-master. Keep any helper script stdlib-only and Python 3.8-safe: read [project].version with a regex, not tomllib.

## Windows and home tech: `windows-help`

Write this even with the two trials: no candidate covers display and scaling, Android setup and reset on Windows, or battery, and one lean skill in your claude-skill-master repo beats several third-party listings.

Name: windows-help

Description (259 characters, about 91 tokens): "Windows laptop and home-IT help in PowerShell: blurry or wrong display scaling, multi-monitor DPI, Wi-Fi drops or slow router, adb/fastboot setup, Android factory reset, battery, disk and crash health checks. Read-only diagnosis first; asks before any change."

The body must cover:

1. Ground rules
- Diagnose read-only first.
- Make one change at a time, and record the before-value and the rollback command.
- Ask before any registry, service, driver, network-stack or router change.
- Never self-elevate; tell the user to open an elevated terminal.
- Note the differences between Windows PowerShell 5.1 and pwsh 7.
- The Bash tool is Git Bash, so call `powershell -NoProfile -Command` or the PowerShell tool.
- Use per-call `-ExecutionPolicy Bypass`, never a machine-wide policy change.

2. Display and scaling
- Open settings with `start ms-settings:display`.
- Scale is set per monitor and per user, and some changes need a sign-out.
- Fix a blurry app through Properties > Compatibility > Change high DPI settings. This writes AppCompatFlags\Layers values: `~ HIGHDPIAWARE`, `~ DPIUNAWARE` or `~ GDIDPISCALING DPIUNAWARE`.
- Take inventory with `Get-CimInstance Win32_VideoController` and `Get-CimInstance -Namespace root\wmi WmiMonitorBasicDisplayParams`.
- Change resolution and refresh rate through Settings or the GPU panel; there is no built-in cmdlet.
- Check the GPU driver version.

3. Wi-Fi and router ladder
- Compare the gateway (`ping -n 100 <gw>`), the internet (`Test-NetConnection <host> -Port 443` to two hosts) and DNS (`Resolve-DnsName` vs `nslookup`).
- Read `netsh wlan show interfaces` (signal, band, channel, rates, BSSID).
- Run `netsh wlan show wlanreport` (admin; the HTML report lands in C:\ProgramData\Microsoft\Windows\WlanReport) and `netsh wlan show drivers`.
- Check adapter power saving, roaming aggressiveness and preferred band with `Get-NetAdapterAdvancedProperty`.
- On the router: the user signs in, record the current settings, and change one group at a time, borrowing wifi-optimizer's evidence rules.
- Use `netsh winsock reset` or `netsh int ip reset` only as a consented last resort; both need a reboot.

4. Android tools on Windows
- Install platform-tools with `winget install -e --id Google.PlatformTools` (or the official zip) and put them on PATH.
- Install the Google USB Driver for Pixels or the OEM driver, and verify with `Get-PnpDevice -PresentOnly | ? FriendlyName -match 'ADB|Android'`.
- Read `adb devices -l` states: 'unauthorized' means accept the RSA prompt on the phone.
- On Android 11+, use `adb pair` and then `adb connect`.
- For fastboot: `adb reboot bootloader`, `fastboot devices`, `fastboot getvar product`, `fastboot getvar unlocked`, `fastboot getvar current-slot`.
- Samsung uses download mode and Odin, not fastboot.

5. Factory reset safety
- Back up photos, chats and authenticator/2FA apps first.
- Remove the Google account, or have its password, to avoid a Factory Reset Protection lock.
- Prefer Settings > System > Reset options or the recovery menu's 'Wipe data/factory reset'.
- `fastboot -w` works only on an unlocked bootloader, and unlocking itself wipes the phone.
- Never relock a bootloader with non-stock images.

6. Health checks
- Battery: `powercfg /batteryreport /output $env:TEMP\battery.html` (design vs full-charge capacity).
- Disks: `Get-PhysicalDisk` and `Get-StorageReliabilityCounter` (admin). In the System log, disk events 7/51/153/154 and reset events (ID 129) from stornvme or storahci.
- Crashes: Kernel-Power 41 (`Properties[0]` is the BugCheck code), WHEA-Logger, and `C:\Windows\Minidump`.
- Reliability: `Get-CimInstance Win32_ReliabilityRecords`.
- System files: `sfc /scannow` and `DISM /Online /Cleanup-Image /RestoreHealth`.
- Posture: `Get-MpComputerStatus` and `winget upgrade`.
- Sleep: `powercfg /sleepstudy`, `/requests` and `/lastwake`.
- Never run `chkdsk /f` on a failing drive; copy the data off first.

7. Output format
- Verdict first, then the evidence.
- Then the next command, marked READ-ONLY or CHANGE, with its rollback.
