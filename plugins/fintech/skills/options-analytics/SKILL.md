---
name: options-analytics
description: "Options math in Python: Black-Scholes, binomial American pricing, Greeks, implied volatility solving, IV rank and percentile, skew and term structure from yfinance option chains. Use when writing, reviewing or testing PANTHER options pricing or volatility code."
---

# options-analytics

Write options pricing and volatility code that states its conventions, fails loudly on missing inputs and is reproducible in walk-forward tests. Checked against yfinance 1.8.0, scipy 1.18, numpy 2.5, pandas 3.1.

## 1. Conventions (no silent defaults)

- **T** in years (365-day, ACT/365) from the as-of instant to the settlement time on expiry, with the intraday fraction so 0DTE works. Equity, ETF and PM-settled index options: 16:00 ET. Standard monthly SPX/NDX/RUT options and VIX options are AM-settled (opening prints): end T at the open, not 16:00. Make `asof` timezone-aware; on Windows `zoneinfo` needs `pip install tzdata`.
- **r** continuous: `^IRX` close / 100. ^IRX is a 13-week T-bill discount-basis yield, so this is an approximation: store the value and its date with the data and label it as such.
- **q** continuous dividend yield, or (American equity) discrete cash dividends handled as escrowed dividends. Never both.
- **Greek units** (per share): delta per $1, gamma per $1, vega per 1 vol point, theta per calendar day, rho per 1% rate. Position Greeks multiply by contracts × 100 for standard contracts; adjusted contracts (after splits or mergers) have non-standard deliverables.
- A missing input (no rate, no IV, no spot) raises. Never fall back to 30% IV or a 5% rate.

## 2. Pricing core (pure functions, no I/O)

BSM with q for European-style index options (^SPX, ^NDX, ^RUT). VIX options are European but price off the VIX future for that expiry, not spot ^VIX: use BSM with S = F and q = r (Black-76). CRR tree with escrowed discrete dividends for American equity/ETF options (Leisen-Reimer converges faster at low step counts; not shown).

```python
from datetime import datetime, time
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import ndtr
from scipy.optimize import brentq

ET = ZoneInfo("America/New_York")

def year_fraction(asof: datetime, expiry: str, settle=time(16)) -> float:
    if asof.tzinfo is None:
        raise ValueError("asof must be timezone-aware")
    close = datetime.combine(datetime.fromisoformat(expiry).date(), settle, ET)
    t = (close - asof).total_seconds() / (365.0 * 86400)
    if t <= 0:
        raise ValueError(f"expired: asof {asof} >= {close}")
    return t

def bsm(S, K, T, r, q, sigma, call):
    """Vectorised BSM-with-q price and Greeks in the units of section 1."""
    S, K, T, r, q, sigma = map(np.asarray, (S, K, T, r, q, sigma))
    if np.any(sigma <= 0) or np.any(T <= 0):
        raise ValueError("sigma and T must be > 0")
    w = np.where(np.asarray(call, dtype=bool), 1.0, -1.0)
    sq = sigma * np.sqrt(T)
    d1 = (np.log(S / K) + (r - q + 0.5 * sigma**2) * T) / sq
    d2 = d1 - sq
    dfq, dfr = np.exp(-q * T), np.exp(-r * T)
    pdf = np.exp(-0.5 * d1**2) / np.sqrt(2 * np.pi)
    theta_yr = (-S * dfq * pdf * sigma / (2 * np.sqrt(T))
                + w * (q * S * dfq * ndtr(w * d1) - r * K * dfr * ndtr(w * d2)))
    return {"price": w * (S * dfq * ndtr(w * d1) - K * dfr * ndtr(w * d2)),
            "delta": w * dfq * ndtr(w * d1), "gamma": dfq * pdf / (S * sq),
            "vega": S * dfq * pdf * np.sqrt(T) / 100, "theta": theta_yr / 365,
            "rho": w * K * T * dfr * ndtr(w * d2) / 100}

def crr(S, K, T, r, sigma, call, q=0.0, divs=(), american=True, steps=500):
    """divs: [(t_years, cash)]. Tree runs on S - PV(divs); exercise adds back PV of divs to come."""
    divs = [(t, d) for t, d in divs if 0 < t < T]
    pv = lambda t0: sum(d * np.exp(-r * (t - t0)) for t, d in divs if t > t0)
    dt = T / steps
    u = np.exp(sigma * np.sqrt(dt)); d = 1 / u
    p = (np.exp((r - q) * dt) - d) / (u - d)
    if not 0 < p < 1:
        raise ValueError("steps too few for these inputs")
    disc, w = np.exp(-r * dt), (1.0 if call else -1.0)
    j = np.arange(steps + 1)
    s = (S - pv(0.0)) * u ** (steps - j) * d ** j
    v = np.maximum(w * (s - K), 0.0)
    for i in range(steps - 1, -1, -1):
        s = s[:-1] * d
        v = disc * (p * v[:-1] + (1 - p) * v[1:])
        if american:
            v = np.maximum(v, w * (s + pv(i * dt) - K))
    return float(v[0])
```

Checks to keep in the test suite: European bounds (`max(S e^-qT - K e^-rT, 0) <= C <= S e^-qT`); put-call parity `C - P = S e^-qT - K e^-rT` for European only; `crr(..., american=False)` within a few 1e-3 of `bsm` at 2000 steps; early-exercise premium (American minus European tree) >= 0, and exactly 0 for a call with q = 0 and no dividends.

## 3. IV solve

Check no-arbitrage bounds first, then `brentq` on [1e-4, 5]. On failure return NaN plus a reason code, never a clamped value. Solve from the bid/ask mid; do not trust Yahoo's `impliedVolatility` column.

```python
def implied_vol(price, S, K, T, r, q, call, bid=None, ask=None,
                pricer=None, american=False, lo=1e-4, hi=5.0):
    """(iv, None) on success, (nan, reason) otherwise. American: pricer=lambda v: crr(...),
    american=True, lo=0.01 (the tree rejects tiny vols)."""
    if bid is not None and ask is not None:
        if not bid > 0: return np.nan, "no_bid"
        if ask < bid: return np.nan, "crossed"
    f = pricer or (lambda v: float(bsm(S, K, T, r, q, v, call)["price"]))
    w = 1 if call else -1
    if american:   # spot intrinsic floor, undiscounted caps
        floor, upper = max(w * (S - K), 0.0), (S if call else K)
    else:
        floor = max(w * (S * np.exp(-q * T) - K * np.exp(-r * T)), 0.0)
        upper = S * np.exp(-q * T) if call else K * np.exp(-r * T)
    if price < floor - 1e-12: return np.nan, "below_intrinsic"
    if price >= upper: return np.nan, "above_upper_bound"
    g = lambda v: f(v) - price
    try:
        if g(lo) > 0: return np.nan, "below_lo_vol"
        if g(hi) < 0: return np.nan, "above_hi_vol"
        return brentq(g, lo, hi, xtol=1e-8), None
    except (ValueError, RuntimeError) as e:
        return np.nan, f"solver:{e}"
```

Count reason codes per scan and show them; a chain where most strikes fail usually means a wrong T, r or spot, not bad quotes.

## 4. yfinance chain hygiene

- `Ticker(sym).options` is a tuple of `YYYY-MM-DD` strings. `option_chain(date)` returns a namedtuple `(calls, puts, underlying)`: two DataFrames with `contractSymbol, lastTradeDate (UTC), strike, lastPrice, bid, ask, change, percentChange, volume, openInterest, impliedVolatility, inTheMoney, contractSize, currency`, and `underlying`, the raw quote dict. Take spot from that dict (print its keys once; `regularMarketPrice` is the usual field) instead of calling `.info` in a loop. An unknown date raises `ValueError`; an empty result gives `None` frames.
- HTTP 429 raises `yfinance.exceptions.YFRateLimitError`: back off exponentially and cache. Treat quotes as delayed by an unknown amount and record the fetch time as `asof`.
- Fetch in a thin I/O layer; keep everything in sections 2-6 pure so Streamlit background threads and `st.cache_data` can call it. Unit tests use saved chain fixtures (parquet of the frames + the quote dict as JSON) and never touch the network.

```python
import time as _time, pandas as pd, yfinance as yf
from yfinance.exceptions import YFRateLimitError

def fetch_chain(sym, expiry, tries=5):
    for n in range(tries):
        try:
            return yf.Ticker(sym).option_chain(expiry)
        except YFRateLimitError:
            if n < tries - 1:
                _time.sleep(2 ** n * 5)
    raise RuntimeError(f"rate-limited {tries}x on {sym} {expiry}")

def clean_chain(df, asof, max_rel_spread=0.25, min_oi=10, min_vol=0, max_stale="2D"):
    d = df[(df.bid > 0) & (df.ask > 0) & (df.ask >= df.bid)].copy()
    d["mid"] = (d.bid + d.ask) / 2
    d = d[(d.ask - d.bid) / d.mid <= max_rel_spread]
    d = d[(d.openInterest.fillna(0) >= min_oi) & (d.volume.fillna(0) >= min_vol)]
    return d[pd.Timestamp(asof) - d.lastTradeDate <= pd.Timedelta(max_stale)]

def add_iv(d, S, T, r, q, call, american=False, steps=200):
    def iv(m, k, b, a):   # American equity/ETF: invert the CRR tree, not BSM
        if not american:
            return implied_vol(m, S, k, T, r, q, call, bid=b, ask=a)
        return implied_vol(m, S, k, T, r, q, call, bid=b, ask=a, american=True, lo=0.01,
                           pricer=lambda v: crr(S, k, T, r, v, call, q=q, steps=steps))
    out = [iv(m, k, b, a) for m, k, b, a in zip(d["mid"], d["strike"], d["bid"], d["ask"])]
    d = d.assign(iv=[o[0] for o in out], iv_reason=[o[1] for o in out])
    ok = d.iv.notna()
    d.loc[ok, "delta"] = bsm(S, d.strike[ok], T, r, q, d.iv[ok], call)["delta"]
    d["k"] = np.log(d.strike / (S * np.exp((r - q) * T)))   # k = ln(K/F)
    return d
```

## 5. IV rank and percentile

yfinance has no IV history. Each session, store a 30-day constant-maturity ATM IV in PANTHER's own store, with the snapshot id. Interpolate total variance `σ²T` linearly in T between the two bracketing expiries; never extrapolate. IVR = (IV − min)/(max − min) over the prior sessions (so it leaves [0, 1] when today sets a new extreme); IVP = share of the prior 252 sessions with IV below today's. Report window and sample size; refuse below a minimum. For indices, ^VIX (SPX), ^VXN (NDX) or ^RVX (RUT) history can stand in, labelled as such. Never substitute realised vol without labelling it.

```python
def constant_maturity(term, days=30):
    """term: DataFrame with columns T (years) and atm_iv, one row per expiry."""
    t = days / 365; T, iv = term["T"].to_numpy(), term["atm_iv"].to_numpy()
    lo, hi = T[T <= t], T[T >= t]          # term.T is the transpose: index by name
    if not len(lo) or not len(hi): raise ValueError(f"no expiries bracket {days}d")
    t1, t2 = lo.max(), hi.min()
    v1, v2 = iv[T == t1][0] ** 2 * t1, iv[T == t2][0] ** 2 * t2
    w = v1 if t2 == t1 else v1 + (v2 - v1) * (t - t1) / (t2 - t1)
    return float(np.sqrt(w / t))

def iv_rank_pct(hist: pd.Series, window=252, min_obs=200):
    """hist: daily CM-30 ATM IV by date; last row is today."""
    prior = hist.iloc[:-1].dropna().tail(window); today = float(hist.iloc[-1])
    if len(prior) < min_obs:
        raise ValueError(f"only {len(prior)} prior sessions, need {min_obs}")
    lo, hi = prior.min(), prior.max()
    return {"ivr": (today - lo) / (hi - lo) if hi > lo else np.nan,
            "ivp": float((prior < today).mean()), "n": len(prior),
            "window": (prior.index[0], prior.index[-1])}
```

## 6. Skew and term structure

- F = S·e^((r−q)T), k = ln(K/F). "ATM" means at-the-money-forward (k = 0): interpolate each side's recomputed IV in k at 0 and average calls and puts. Say so in labels.
- 25-delta: build BSM spot deltas (with e^-qT) from the recomputed IVs, interpolate IV at call delta +0.25 and put delta −0.25. RR25 = IV(25Δ put) − IV(25Δ call) (put minus call, so positive = put skew). BF25 = (IV25p + IV25c)/2 − IV_ATM. Raise if 25Δ is not bracketed.
- Term structure: ATM IV per expiry plus 30/60/90-day constant-maturity points (`constant_maturity`).
- Flags: earnings inside an expiry (`Ticker(sym).calendar` is a dict; `"Earnings Date"` is a list of dates when present) as a bump in that expiry's ATM IV; backwardation (front CM-30 > CM-90); calendar arbitrage, total variance falling as T rises at fixed k:

```python
def calendar_arb(surface, k_grid=np.linspace(-0.2, 0.2, 9)):
    """surface: {T: DataFrame with k, iv}. Returns (T1, T2, k) where w(T2,k) < w(T1,k)."""
    Ts = sorted(surface); w = []
    for T in Ts:
        s = surface[T].dropna(subset=["iv"]).sort_values("k")
        w.append(np.where((k_grid >= s.k.min()) & (k_grid <= s.k.max()),
                          np.interp(k_grid, s.k, s.iv) ** 2 * T, np.nan))
    bad = np.diff(np.array(w), axis=0) < -1e-6
    return [(Ts[i], Ts[i + 1], float(k_grid[j])) for i, j in zip(*np.nonzero(bad))]
```

## 7. Tests for pre-registered work (pytest + hypothesis)

- Golden: Hull, S=42, K=40, r=0.10, σ=0.20, T=0.5, q=0: call 4.76, put 0.81 (2 dp).
- Put-call parity to 1e-10; each Greek against a central finite difference of `price` (h=1e-4, then apply the section 1 unit scaling); IV round-trip to 1e-6 for calls and puts, and through `crr` with `american=True`; reason codes for `no_bid` and `below_intrinsic`.
- CRR European → BSM; escrowed-dividend European tree → BSM on S − PV(div); early-exercise premium ≥ 0 and = 0 for no-dividend calls.
- Property tests: price non-decreasing in σ and in T (q = 0 calls), e.g.

```python
from hypothesis import given, strategies as st

@given(st.floats(0.05, 1.5), st.floats(0.05, 1.5), st.floats(0.02, 2), st.booleans())
def test_price_monotone_in_vol(v1, v2, T, call):
    lo, hi = sorted((v1, v2))
    assert bsm(100, 100, T, 0.03, 0, hi, call)["price"] >= bsm(100, 100, T, 0.03, 0, lo, call)["price"] - 1e-12
```

- Reproducibility: fixed tz-aware as-of instants and stored chain snapshots; build synthetic chains from `bsm` with a known smile for pipeline tests (recovered ATM IV and CM-30 within 2e-3). Log the data snapshot id, r source and value, T convention and filter parameters with every run.
