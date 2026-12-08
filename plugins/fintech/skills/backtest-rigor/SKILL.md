---
name: backtest-rigor
description: "Backtest, walk-forward, scan or filter tuning, pre-registered test, \"is this edge real\": pre-register first, check look-ahead and survivorship (yfinance, option chains), overlapping-return SEs, trial counts, deflated Sharpe, White RC/SPA. Use before running or judging any backtest."
---

# backtest-rigor

Apply these steps, in order, before running or judging any PANTHER backtest, walk-forward, scan tuning or "is this edge real" question. A quick Sharpe question still gets steps 5 to 7: never report a bare Sharpe or t-stat. For derivations, read the `ml4t-deflated-sharpe` and `ml4t-purging-embargo` skills if the repo has them; this skill does not repeat them.

## 1. Pre-register before any run

Write `prereg/<slug>.md` before touching results:

```text
mechanism:      why the edge should exist; falsifier: what result kills it
universe rule:  how tickers are chosen, as of which date (step 3)
data snapshot:  pull date, source, sha256 of every input file (Yahoo revises history)
primary metric: e.g. per-day Sharpe of daily book P&L, net of costs
decision rule:  e.g. DSR >= 0.95 AND SPA consistent p < 0.05 AND OOS Sharpe > 0
trial budget:   max configurations to try (step 6 counts them)
dates:          IS start/end, walk-forward train/test/purge lengths, OOS start/end
costs:          fill rule (step 2), commissions, borrow
```

Freeze it: commit the file alone, as the file's first commit, then `git tag -a prereg/<slug> -m "freeze"` and push the tag. If the repo has the `preregistering-analysis` skill, use its `prereg.sh freeze <prereg-file> [data-file ...]` instead. Hash inputs with `hashlib.sha256(Path(f).read_bytes()).hexdigest()`. Any change after the tag makes the run exploratory: say so in the report. The OOS period is consumed once; after looking at it, it is in-sample.

## 2. Look-ahead on this stack

- Decide at bar t with data up to t's close; fill at t+1 open or later. Shift signals, never returns: `pos = signal.shift(1)`.
- Fill options at `mid + f * (ask - bid) / 2` with f in [0.5, 1] for buys (minus for sells); never at `lastPrice`, which can be days old.
- yfinance has no historical option chains: `Ticker.option_chain(date)` takes an expiry, not an as-of date. Backtest options only on chains you snapshot forward yourself (dated files, step 1 checksums) or on a paid history. Never price a past trade with today's chain or today's IV.
- `yf.download` defaults to `auto_adjust=True` (yfinance 1.8.0): past prices are rescaled by later splits and dividends, so price-level filters ("close > $5"), strike moneyness and share counts are wrong historically. Use unadjusted closes (`auto_adjust=False`) for levels and strikes, adjusted ones for returns.
- Keep both tests below as pytest regression tests for every signal function (pure: DataFrame in, Series out; `my_signal` is the one under test):

```python
import numpy as np, pandas as pd

def bars(n=300, seed=0):
    r = np.random.default_rng(seed).normal(0, 0.01, n)
    return pd.DataFrame({"close": 100 * np.exp(np.cumsum(r))}, pd.bdate_range("2022-01-03", periods=n))

def test_truncation(signal=my_signal):          # same answer with the future cut off
    b = bars(); full = signal(b)
    for c in (100, 150, 250):
        assert signal(b.iloc[:c]).equals(full.iloc[:c])

def test_future_corruption(signal=my_signal):   # garbage after c changes nothing before c
    b, c = bars(), 150; bad = b.copy()
    bad.iloc[c:] *= np.random.default_rng(1).uniform(0.5, 2, (len(b) - c, 1))
    assert signal(bad).iloc[:c].equals(signal(b).iloc[:c])
```

A centered rolling window or a full-sample z-score fails both. A `bfill` fails only if it fills across a cut point: one that fills only the warm-up NaNs passes both yet still leaks, so search signal code for `bfill` too.

## 3. Survivorship and universe

- Build the universe as of each rebalance date. Today's S&P 500 or today's liquid-options list, applied to 2018, keeps only the winners and biases returns upward.
- Yahoo generally returns no data for delisted symbols, so a yfinance-only universe is survivor-biased. Either state that bias in the report, or use a point-in-time constituent and delisting source. Keep the terminal (delisting) return for names that leave; do not drop them.

## 4. Walk-forward for rules-based scans

- Anchored or rolling train windows; test windows that never overlap.
- Re-run the whole selection inside each fold: thresholds, filters, ticker ranking, everything tuned. Tuning once on all data and then "walking forward" is in-sample.
- Purge at least the holding period h before each test window (training labels must not see test prices) and embargo h after it if later folds train on earlier test data. With correlated tickers, purge on the time axis for all assets, not per asset.
- Report every fold (metric, trade count, chosen parameters) and how parameters drift. Prefer a parameter on a broad plateau of the pooled-fold metric to the single argmax.

```python
def walk_forward(n, train, test, h, anchored=False):
    start = train
    while start + test <= n:
        lo = 0 if anchored else start - train
        yield np.arange(lo, start - h), np.arange(start, start + test)   # purge h bars
        start += test
```

## 5. Overlapping returns

Never t-test per-trade returns of trades that overlap in time (30-DTE trades opened daily share ~20 trading days of path: a naive t-stat of 5.8 on pure noise falls to about 1.5 with HAC in a test of this code; even HAC with h = 21 and 1,200 trades rejects about 11% of pure-noise runs at the 5% level, so treat a HAC t near 2 as weak). Use one of:

- Daily book P&L (mark all open positions daily), then the usual statistics on daily returns.
- Non-overlapping subsamples (every h-th entry), reporting each offset.
- Newey-West with maxlags = h - 1:

```python
import statsmodels.api as sm
def hac_mean_t(pnl, h):
    y = np.asarray(pnl, float)
    res = sm.OLS(y, np.ones_like(y)).fit(cov_type="HAC", cov_kwds={"maxlags": h - 1})
    return float(res.params[0]), float(res.tvalues[0])

def effective_n(x, max_lag=None):  # n / (1 + 2 * sum of leading positive autocorrelations)
    x = np.asarray(x, float) - np.mean(x); n = len(x)
    acf = np.correlate(x, x, "full")[n - 1:] / (x @ x)
    s = 0.0
    for r in acf[1:(max_lag or n // 4) + 1]:
        if r <= 0: break
        s += r
    return n / (1 + 2 * s)
```

Report effective N next to raw N.

## 6. Data snooping

- Count every configuration tried, including abandoned scripts, notebook cells and earlier sessions. N is the trial count, not the number you kept.
- Deflated Sharpe (Bailey and Lopez de Prado, 2014), all on per-period (not annualised) Sharpe, with non-excess kurtosis:

```python
from scipy import stats
def deflated_sharpe(r, sr_trials):   # r: chosen config's per-period returns; sr_trials: every trial's per-period Sharpe
    r = np.asarray(r, float); T = len(r); sr = r.mean() / r.std(ddof=1)
    g3, g4 = stats.skew(r), stats.kurtosis(r, fisher=False)
    N, v, em = len(sr_trials), np.var(sr_trials, ddof=1), 0.5772156649015329
    sr0 = np.sqrt(v) * ((1 - em) * stats.norm.ppf(1 - 1 / N) + em * stats.norm.ppf(1 - 1 / (N * np.e)))
    return float(stats.norm.cdf((sr - sr0) * np.sqrt(T - 1) / np.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr**2)))
```

- White Reality Check / Hansen SPA with `arch.bootstrap` (checked on arch 9.0.0). Inputs are losses, so negate returns; the benchmark is buy-and-hold or zero:

```python
from arch.bootstrap import SPA, StepM
spa = SPA(-bench_ret, -strat_rets, block_size=h, reps=2000, seed=0); spa.compute()
spa.pvalues            # Series: lower, consistent, upper. Report "consistent".
step = StepM(-bench_ret, -strat_rets, size=0.05, block_size=h, reps=2000, seed=0); step.compute()
step.superior_models   # strategies that survive the stepwise test
```

  "upper" treats every model as if its true mean equals the benchmark's, as White's Reality Check does; `SPA(..., studentize=False)` with it is closest to White's original unstudentized statistic. `strat_rets` is T x k (DataFrame keeps names), aligned daily, no NaN.
- Many tickers or many hypotheses: Benjamini-Hochberg with `scipy.stats.false_discovery_control(pvals, method="bh")`, which returns adjusted p-values.
- Choosing among a parameter grid: probability of backtest overfitting via CSCV (Bailey, Borwein, Lopez de Prado, Zhu). PBO above about 0.5 means the in-sample winner is no better than a random grid point out of sample.

```python
import itertools
def pbo_cscv(M, S=16):   # M: T x N per-period returns, one column per config; S even
    M = np.asarray(M, float); blocks = np.array_split(np.arange(len(M)), S)
    sh = lambda X: X.mean(0) / X.std(0, ddof=1); lam = []
    for ins in itertools.combinations(range(S), S // 2):
        i = np.concatenate([blocks[b] for b in ins]); o = np.concatenate([blocks[b] for b in range(S) if b not in ins])
        w = stats.rankdata(sh(M[o]))[np.argmax(sh(M[i]))] / (M.shape[1] + 1)
        lam.append(np.log(w / (1 - w)))
    return float(np.mean(np.array(lam) <= 0))
```

## 7. Reporting

Report, in this order:

- Raw Sharpe with its SE, and the deflated Sharpe (a probability, compared with the rule's threshold). For returns close to i.i.d. normal, the SE of a Sharpe annualised from daily returns is about `sqrt(1/years)` (from `sqrt((1 + SR_d**2 / 2) / T)` per day, scaled by sqrt(252)). Do not plug the annualised Sharpe into `sqrt((1 + S**2/2) / years)`: that overstates the SE. Five years gives SE about 0.45, so a Sharpe of 0.8 is weak evidence on its own.
- Trial count N, effective N, HAC t-stat, SPA consistent p, PBO if a grid was searched.
- Cost break-even: the per-trade cost (or spread fraction f) at which the edge reaches zero.
- Every walk-forward fold and the OOS result, and the verdict against the frozen decision rule: pass, fail, or exploratory (rule changed after the tag).

"No edge" is a valid, reportable result. Do not rescue it by adding filters: that is a new trial, counted in N, and needs a new pre-registration and fresh OOS data.
