---
name: yfinance-data-layer
description: Gives PANTHER's yfinance data-layer rules and code. Use when code fetches, caches or tests yfinance/Yahoo data: HTTP 429 or YFRateLimitError, empty DataFrames, adjusted vs as-traded prices, splits/dividends, repair=True, option chains with zero bid/ask or bad IV, exchange calendars, DTE, time zones.
---

# yfinance-data-layer

Rules for PANTHER's market-data layer on yfinance. Facts below were checked against the yfinance 1.8.0 source and exchange_calendars 4.13; pin `yfinance>=1.8,<2` and re-check them (read the installed source, not memory) on every upgrade.

## 1. Rate limits: an empty result is "unknown"

- `Ticker.history()` re-raises `YFRateLimitError` (other errors are logged and give an empty frame). `yf.download()` catches every per-ticker exception, logs it, and returns that ticker as all-NaN columns (an empty frame for a single ticker). So in a batch a 429 looks exactly like "no data".
- Treat empty or all-NaN as `unknown`: never "not found", never "delisted", never cached.
- `yf.config.network.retries` (default 0; sleeps 1, 2, 4 s) retries only timeouts and connection errors, never a 429. On a 429 stop all Yahoo traffic for minutes (15 is a sane default), not seconds.
- `option_chain(date)` raises `ValueError` for a date not in `Ticker.options`. If `Ticker.options` is empty, Yahoo returned nothing (`unknown`); otherwise it is a caller bug: never retry it.
- Share one limiter across the Streamlit script thread and every background thread. Define it in an imported module (Streamlit re-executes the main script on each rerun; imported modules persist).

```python
import threading, time
from dataclasses import dataclass
import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

class YahooGate:
    """One per process. Every Yahoo call from any thread goes through acquire()."""
    def __init__(self, min_interval=0.5, cooldown=900.0):
        self._lock = threading.Lock()
        self._next = self._blocked_until = 0.0
        self.min_interval, self.cooldown = min_interval, cooldown
    def acquire(self) -> bool:
        with self._lock:
            now = time.monotonic()
            if now < self._blocked_until:
                return False                        # cooling down: fail fast, don't extend it
            slot = max(now, self._next)
            self._next = slot + self.min_interval
        time.sleep(slot - now)
        return True
    def trip(self):
        with self._lock:
            self._blocked_until = time.monotonic() + self.cooldown

GATE = YahooGate()

@dataclass(frozen=True)
class Fetch:
    status: str                      # "ok" | "unknown"
    df: pd.DataFrame | None = None
    reason: str = ""

def history(sym, **kw) -> Fetch:
    if not GATE.acquire():
        return Fetch("unknown", reason="cooling_down")
    try:
        df = yf.Ticker(sym).history(**kw)
    except YFRateLimitError:
        GATE.trip()
        return Fetch("unknown", reason="rate_limited")
    return Fetch("ok", df) if not df.empty else Fetch("unknown", reason="empty")

def download(syms, **kw) -> dict[str, Fetch]:
    if not GATE.acquire():           # one slot per batch: keep batches small
        return {s: Fetch("unknown", reason="cooling_down") for s in syms}
    df = yf.download(syms, group_by="ticker", progress=False, threads=4, **kw)
    out = {}
    for s in syms:
        k = s.upper()                # download() upper-cases symbols
        sub = df[k].dropna(how="all") if k in df.columns.get_level_values(0) else None
        out[s] = Fetch("ok", sub) if sub is not None and not sub.empty else Fetch("unknown", reason="empty_in_batch")
    if syms and all(f.status == "unknown" for f in out.values()):
        GATE.trip()                  # whole batch empty: assume a 429
    return out
```
Prefer `history()` per ticker in scans: it is the only path that tells a 429 apart from missing data.

## 2. Caching is PANTHER's job

- yfinance's disk cache (`py-yfinance` under `platformdirs.user_cache_dir()`: `%LOCALAPPDATA%\py-yfinance` on Windows, `~/.cache/py-yfinance` on Linux) holds only time zones, cookies and ISIN lookups, never prices. Move it with `yf.set_tz_cache_location(path)` before the first fetch (it moves all three).
- In-process, yfinance memoizes chart requests in an LRU of 64 entries (shared process-wide; `YfData` is a singleton) whenever the request's `end` is 30+ minutes in the past (and always for its one-day time-zone probe). A long-running Streamlit process then keeps returning the first answer for identical requests, missing Yahoo's later re-adjustments. Clear it with `yfinance.data.YfData.cache_get.cache_clear()` when you refresh.
- Disk-cache prices yourself, keyed by ticker, interval, start, end, auto_adjust, repair and `yf.__version__`; store those flags in the dataset's metadata.
- Treat closed daily sessions as immutable until `Ticker.actions` (or the `Dividends`/`Stock Splits` columns of a fresh fetch) shows a new event; then refetch the whole series, since every earlier adjusted price changes.
- Option chains: TTL of minutes while XNYS is open; a snapshot taken while closed is valid until the next open.

## 3. Adjustments

- `auto_adjust=False`: `Close` is already split-adjusted (Yahoo's own data; repair treats unadjusted pre-split prices as an error); `Adj Close` is split- and dividend-adjusted. `auto_adjust=True` (default in both `history` and `download`) scales OHLC by `Adj Close / Close` and drops `Adj Close`.
- As-traded prices need the cumulative split factor. `history(actions=True)` (the default) carries a `Stock Splits` column (0 = none):

```python
def as_traded(px: pd.Series, splits: pd.Series) -> pd.Series:
    """px: Close from history(auto_adjust=False); splits: Ticker.splits (all dates: later splits adjust px too)."""
    factor = pd.Series(1.0, index=px.index)
    for ex_day, ratio in splits[splits > 0].items():
        factor[px.index < ex_day.normalize()] *= ratio
    return px * factor
```

- `end` is exclusive (`end="2025-01-10"` stops at 2025-01-09). String dates are read in the exchange's time zone.
- `repair=True` fixes missing split and dividend adjustments, split-like level shifts and 100x currency-unit errors. It fetches extra (finer-interval) data, so it costs requests; yfinance's docs say only US data "appears perfect". Store the flag with the data.
- Walk-forward: today's adjusted series embeds dividends and splits that happen after each test date. Use as-traded prices (or adjust only with events known at the decision time) for signals, fills and strikes.

## 4. Option chains

- `option_chain(date)` returns `(calls, puts, underlying)`; all three are `None` when Yahoo returns nothing. Fields Yahoo omits come back NaN, because the frame is reindexed to fixed columns: fill `volume` NaN with 0 only after you record that it was missing.
- Observed Yahoo behaviour, not verified from source (confirm against your recorded fixtures): bid/ask 0.0 when there is no quote, notably off-hours; `openInterest` 0 off-hours; `impliedVolatility` about 1e-5 when Yahoo did not compute it; `lastTradeDate` days old on illiquid strikes.
- Yahoo IV is unusable whenever either side is 0, not only when it is below 1e-3.
- A one-sided snapshot taken while XNYS is closed is `market_closed`, not illiquid.
- Strikes are as-traded. Never join stored pre-split chains with re-downloaded (split-adjusted) history; convert one side with the split factor.
- `Ticker.options` is cached on the Ticker object: build a fresh `Ticker` per scan in long-lived processes.
- Recompute IV only from two-sided mids above intrinsic value, with T to the expiry-day close (an instant; ET via the calendar) and floored above 0.

```python
import math, numpy as np
import exchange_calendars as xc
from scipy.optimize import brentq
from scipy.stats import norm

XNYS = xc.get_calendar("XNYS", start="2000-01-01", end=pd.Timestamp.today().normalize() + pd.DateOffset(years=4))  # default -20y..+1y misses LEAPS
YEAR_S = 365.0 * 24 * 3600

def years_to_expiry(now_utc: pd.Timestamp, expiry: str, floor_s=60.0) -> float:
    close = XNYS.session_close(pd.Timestamp(expiry))  # 18:00 UTC = 13:00 ET on half days
    return max((close - now_utc).total_seconds(), floor_s) / YEAR_S

def implied_vol(mid, S, K, T, r, q, call):
    df_r, df_q = math.exp(-r * T), math.exp(-q * T)
    lo = max(0.0, S * df_q - K * df_r if call else K * df_r - S * df_q)
    if not lo < mid < (S * df_q if call else K * df_r):
        return None                                   # outside no-arbitrage bounds
    def price(v):
        d1 = (math.log(S / K) + (r - q + v * v / 2) * T) / (v * math.sqrt(T)); d2 = d1 - v * math.sqrt(T)
        return (S * df_q * norm.cdf(d1) - K * df_r * norm.cdf(d2)) if call else (K * df_r * norm.cdf(-d2) - S * df_q * norm.cdf(-d1))
    try:
        return brentq(lambda v: price(v) - mid, 1e-4, 10.0, xtol=1e-8)
    except ValueError:
        return None

def clean_chain(df, spot, call, snap_utc):
    out = df.copy()
    two = (out.bid > 0) & (out.ask > 0) & (out.ask >= out.bid)
    out["mid"] = ((out.bid + out.ask) / 2).where(two)
    intrinsic = (spot - out.strike if call else out.strike - spot).clip(lower=0)
    out["mid_usable"] = two & (out.mid > intrinsic)
    out["yahoo_iv"] = out.impliedVolatility.where(two & (out.impliedVolatility > 1e-3))
    out["volume_missing"] = out.volume.isna()
    is_open = XNYS.is_open_on_minute(snap_utc.floor("min"))   # pass tz-aware UTC
    out["quote_state"] = np.where(two, "two_sided", "one_sided" if is_open else "market_closed")
    return out
```

## 5. Calendars and time zones

- Use exchange_calendars `XNYS`: `sessions_in_range`, `sessions_distance` (counts both ends), `early_closes` (13:00 ET half days, e.g. 2025-11-28), `is_open_on_minute`, `session_close`. Holidays are `regular_holidays` plus `adhoc_holidays` (2025-01-09, the Carter day of mourning, is ad hoc); `is_session` already covers both.
- Trading-day DTE, 0 on expiry day (0DTE); a weekend or holiday counts as the next session:

```python
def trading_dte(today, expiry) -> int:
    today = XNYS.date_to_session(pd.Timestamp(today), direction="next")
    return XNYS.sessions_distance(today, pd.Timestamp(expiry)) - 1
```

- Take expiries from `Ticker.options`, never computed third Fridays. When the Friday is a holiday (Good Friday 2025-04-18, Juneteenth 2026-06-19), the expiry moves to the prior trading day; that rule is from exchange practice, not checked here, which is one more reason to trust `Ticker.options`.
- Store timestamps in UTC; derive trade dates with `ts.tz_convert("America/New_York").normalize()`. Read an instrument's zone from `Ticker.history_metadata["exchangeTimezoneName"]`. DST moves the XNYS close between 21:00 and 20:00 UTC, so never hard-code UTC session times.

## 6. Threads and versions

- `download()` thread-safety fix: 1.2.1/1.2.2 (#2718); reentrant (no shared module globals): 1.4.0; `threads=N` honoured as a cap: 1.8.0. `threads=True` means min(tickers, CPU cores) threads. `YfData` is a process-wide singleton (one session and cookie for all threads), so the limiter, not thread count, is what protects you.

## 7. Tests (pre-registered, offline)

Record real Yahoo JSON once (from a machine that can reach it), commit it under `tests/fixtures/`, and replay it by patching `YfData.get`; hand-written JSON tends to miss meta keys yfinance needs (e.g. `validRanges`). Cloud sessions may block `query1`/`query2.finance.yahoo.com`, `fc.yahoo.com`, `guce.yahoo.com` and `consent.yahoo.com`, the hosts its chart, options and cookie/crumb requests use.

```python
# conftest.py
import json, pathlib, socket, pytest
import yfinance as yf, yfinance.data as yfd
from yfinance.exceptions import YFRateLimitError
FIX = pathlib.Path(__file__).parent / "fixtures"

class _Resp:
    def __init__(self, p): self._p, self.status_code, self.text = p, 200, json.dumps(p)
    def json(self): return self._p

@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("network in test")))
    yf.set_tz_cache_location(str(tmp_path)); yfd.YfData.cache_get.cache_clear()
    monkeypatch.setattr(yfd.YfData, "_make_request", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("network in test")))  # curl_cffi skips the socket patch

@pytest.fixture
def yahoo(monkeypatch):
    routes = {}                       # url fragment -> fixture file, or 429
    def get(self, url, params=None, timeout=30, **kw):
        for frag, tgt in routes.items():
            if frag in url:
                if tgt == 429: raise YFRateLimitError()
                return _Resp(json.loads((FIX / tgt).read_text()))
        raise AssertionError(f"no fixture for {url}")
    monkeypatch.setattr(yfd.YfData, "get", get)
    return routes
```

Write each case with its expected outcome before running it: a weekend chain with zero quotes (`market_closed`, no IV); a 429 in single (`unknown`, gate tripped) and batch fetches (`yahoo["/chart/X"] = 429` next to a good ticker); a split day (as-traded vs adjusted differ by the ratio before the ex-date only); a DST switch (2025-03-07 vs 2025-03-10 closes) and an early close (T on 2025-11-28 runs to 18:00 UTC); a holiday-shifted expiry; 0DTE (DTE 0, T floored, never negative).
