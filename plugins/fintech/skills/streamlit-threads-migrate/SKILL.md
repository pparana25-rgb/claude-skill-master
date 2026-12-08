---
name: streamlit-threads-migrate
description: "Moves slow Streamlit work into background jobs and migrates removed APIs. Use for \"missing ScriptRunContext\", UI freezing during scans or backtests, st.experimental_*, st.cache or use_container_width migration, and \"Port 8501 is not available\" on Windows. Complements developing-with-streamlit."
---

# streamlit-threads-migrate

Threads, API migration and ports only. Everything else about Streamlit (layout, widgets, theming, deployment): defer to the developing-with-streamlit skill if it is installed. Facts below were checked against the Streamlit 1.68.0 and yfinance 1.8.0 sources.

## 1. Scope first

- Read the installed version before advising: `python -c "import streamlit; print(streamlit.__version__)"`. Several APIs below exist only from a given release; say which. Streamlit 1.66+ requires Python 3.11+ (1.65 allowed 3.10).
- Never upgrade Streamlit, Python or yfinance without asking.

## 2. Migration map

In 1.68 every `st.*` name below is gone; `st.<old>` raises `AttributeError` whose message names the replacement.

| Old | New |
|---|---|
| `st.cache` | `st.cache_data` for data (DataFrames, dicts); `st.cache_resource` for clients, models, executors (the old `allow_output_mutation=True`) |
| `st.experimental_memo` / `experimental_singleton` | `st.cache_data` / `st.cache_resource` |
| `st.experimental_rerun` | `st.rerun` |
| `st.experimental_get_query_params` / `experimental_set_query_params` | `st.query_params` (both removed in 1.54) |
| `st.experimental_fragment`, `_dialog`, `_data_editor`, `_connection`, `_user`, `_audio_input` | `st.fragment`, `dialog`, `data_editor`, `connection`, `user`, `audio_input` |
| `st.experimental_show` | `st.write` |
| `st.beta_columns`, `beta_container`, `beta_expander`, `beta_secrets`, `beta_set_page_config`, `beta_color_picker` | the unprefixed name |
| `st.bokeh_chart` | the `streamlit-bokeh` component |
| `use_container_width=True` | `width="stretch"` |
| `use_container_width=False` | `width="content"`; if an integer `width` is also passed, just delete it (`st.map`, `st.pydeck_chart`: pass an integer `width`) |

`use_container_width` still works in 1.68 but is deprecated. Find every use at once, then run the app headless (section 7) and read the console for what remains:

```bash
rg -n "st\.(experimental_|beta_)|st\.cache\b|st\.bokeh_chart|use_container_width" --type py
```

## 3. Behavior traps after migrating

- Query params: the old getter returned `{key: [values]}`. `st.query_params[k]` returns the **last** value as `str`; use `st.query_params.get_all(k)` for a list. Fix every `params[k][0]`.
- `st.cache_data` pickles: every caller gets its own copy, so mutating the result is safe and returns must be picklable. `st.cache_resource` returns **one object shared by every session and thread**: make it immutable or guard mutation with a `threading.Lock`.
- `st.rerun()` inside a widget callback halts the callback at that line (1.63+); code after it does not run.
- `st.rerun("<key>")` (1.63+) reruns only the fragment declared `@st.fragment(key="<key>")`, and only when called from an `on_click`/`on_change` callback; elsewhere it raises `StreamlitAPIException`.

## 4. Background jobs

Rules:
- One executor per process, created inside `@st.cache_resource`. `ThreadPoolExecutor` for IO (yfinance). `ProcessPoolExecutor` for pure-Python CPU-bound backtests; its worker function must live in an importable module (not the page script) and take picklable arguments.
- A worker gets an immutable parameter snapshot and returns its result. It never touches shared state, `st.*` or `st.session_state`. Without a script context, `st.session_state` in a thread silently uses a process-global mock state, and the only trace is a `Thread '<name>': missing ScriptRunContext!` log warning. Do not paper over that with `add_script_run_ctx`: a thread outliving the run then writes into a dead or wrong session.
- Futures carry exceptions: show them, do not let them vanish. Show elapsed time.
- Poll with a fragment whose `run_every` is set only while a job is active; a full `st.rerun()` when the last job ends re-creates the fragment with polling off.

Worker side (no `streamlit` import in these modules):

```python
# jobs.py
import threading, time, traceback, uuid
from concurrent.futures import Executor, Future
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable

@dataclass
class Job:
    id: str
    kind: str
    params: MappingProxyType          # frozen snapshot taken at submit time
    submitted: float
    future: Future
    finished: float | None = None

    @property
    def status(self) -> str:
        if not self.future.done():
            return "running" if self.future.running() else "queued"
        return "error" if self.future.exception() else "done"

    def error_text(self) -> str | None:
        exc = self.future.exception() if self.future.done() else None
        return "".join(traceback.format_exception(exc)) if exc else None

class JobRegistry:
    def __init__(self, executor: Executor):
        self.executor, self.jobs, self._lock = executor, {}, threading.Lock()

    def submit(self, kind: str, fn: Callable[..., Any], params: dict) -> str:
        snap = MappingProxyType(dict(params))
        fut = self.executor.submit(fn, **snap)          # plain values only
        job = Job(uuid.uuid4().hex[:8], kind, snap, time.time(), fut)
        fut.add_done_callback(lambda f, j=job: setattr(j, "finished", time.time()))
        with self._lock:                                # shared by all sessions
            self.jobs[job.id] = job
        return job.id
```

Page side (`run_scan(tickers)` lives in `scan.py` and returns a DataFrame):

```python
import time
from concurrent.futures import ThreadPoolExecutor
import streamlit as st
from jobs import JobRegistry
from scan import run_scan

@st.cache_resource
def registry() -> JobRegistry:
    return JobRegistry(ThreadPoolExecutor(max_workers=1, thread_name_prefix="scan"))

reg = registry()
mine = st.session_state.setdefault("job_ids", [])
tickers = st.text_input("Tickers", "SPY,QQQ,IWM")
if st.button("Start scan"):
    params = {"tickers": tuple(t.strip().upper() for t in tickers.split(",") if t.strip())}
    mine.append(reg.submit("scan", run_scan, params))

active = any(reg.jobs[i].status in ("queued", "running") for i in mine)

@st.fragment(run_every="2s" if active else None)
def job_panel():
    still_active = False
    for jid in reversed(mine):
        job = reg.jobs[jid]
        st.write(f"{job.kind} {jid}: {job.status}, {(job.finished or time.time()) - job.submitted:.0f}s")
        if job.status == "done":
            st.dataframe(job.future.result(), width="stretch")
        elif job.status == "error":
            st.code(job.error_text())
        still_active |= job.status in ("queued", "running")
    if active and not still_active:
        st.rerun()

job_panel()
```

Session state is per browser tab and lost on refresh; the registry survives refreshes but not a server restart. Anything worth keeping goes to disk (section 6). Swap in `ProcessPoolExecutor` for backtests: the same registry works because the result and exception come back through the future.

## 5. What these are not

- `@st.fragment(parallel=True)` (1.58+) only runs slow fragments concurrently during one full app run.
- `st.cache_data(ttl=..., refresh_mode="background")` (1.61+) only returns the expired cached value while it recomputes. Neither lets the user start a scan and walk away; use section 4.

## 6. PANTHER specifics

- yfinance: before 1.4.0, `yf.download` collected results in module-level dicts (`yfinance.shared._DFS`), so concurrent calls could mix results. From 1.4.0 each call has its own state, but all threads still share one session and cookie (`YfData` is a singleton) and one Yahoo rate limit. Keep one fetch worker (`max_workers=1`) or a module lock around fetches, and back off with jitter on `yfinance.exceptions.YFRateLimitError`.
- Persist finished scans and walk-forward results keyed by parameters, code version and data snapshot, so pre-registered tests are reproducible and survive a browser refresh:

```python
import hashlib, json, subprocess, time
from pathlib import Path
import pandas as pd

def run_key(params: dict, data_snapshot: str) -> tuple[str, str]:
    code = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"],
                          capture_output=True, text=True, check=True).stdout.strip()
    blob = json.dumps({"params": params, "code": code, "data": data_snapshot}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16], code

def save_result(df: pd.DataFrame, params: dict, data_snapshot: str, root=Path("results")) -> Path:
    key, code = run_key(params, data_snapshot)
    out = root / key
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "result.parquet")                 # pyarrow ships with streamlit
    (out / "meta.json").write_text(json.dumps({"params": params, "code": code,
        "data": data_snapshot, "saved": time.time()}, default=str, indent=1))
    return out

def load_result(params: dict, data_snapshot: str, root=Path("results")) -> pd.DataFrame | None:
    f = root / run_key(params, data_snapshot)[0] / "result.parquet"
    return pd.read_parquet(f) if f.exists() else None
```

  A `-dirty` code version means uncommitted changes to tracked files (untracked files do not set it: check `git status --porcelain` for new, unadded source files): refuse to record a pre-registered test from it. Check `load_result` before submitting a job.
- Mark a job stale only from a missed heartbeat (the worker touching a file or timestamp it owns). Without a heartbeat, a long walk-forward is just long: never mark it stale or resubmit it on elapsed time.

## 7. Port 8501 on Windows

- Streamlit tries the next port (up to 100 more) only when `server.port` is unset. If it is set (`--server.port`, `STREAMLIT_SERVER_PORT`, `.streamlit/config.toml`), it logs `Port 8501 is not available` and exits with code 1.
- Find the owner (PowerShell): `Get-NetTCPConnection -LocalPort 8501 -State Listen | Select-Object OwningProcess`, or `netstat -ano | findstr :8501`; then `Get-Process -Id <pid>`. Stop an orphaned streamlit/python process only with the user's OK.
- No process owns it: Windows may have reserved the port (Streamlit treats that `EACCES` the same as in-use). Check `netsh interface ipv4 show excludedportrange protocol=tcp` and pick a port outside the ranges.
- Agent test runs: `streamlit run app.py --server.headless=true --server.address=127.0.0.1 --server.port=8765`, run in the background, and stop the process afterwards. Do not use `lsof` (absent on Windows).

## 8. Verify

- AppTest for migrated pages and the job panel (no network: stub the worker):

```python
import time
from streamlit.testing.v1 import AppTest

def test_scan_job_finishes():
    at = AppTest.from_file("app.py", default_timeout=10).run()
    at.button[0].click().run()
    time.sleep(1.0); at.run()  # let the worker finish, then rerender
    assert not at.exception
    assert any(": done," in m.value for m in at.markdown)
```

- Worker modules never import Streamlit: `rg -n "import streamlit|from streamlit|\bst\." jobs.py scan.py` prints nothing.
- Headless run (section 7), exercise the page, and the console shows no `missing ScriptRunContext` and no deprecation warnings.
