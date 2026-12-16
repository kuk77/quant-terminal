"""
QUANT TERMINAL — static site builder
====================================
Run once after every data refresh (vps/sync.sh does this every weekday):

    python build_terminal.py --base-dir data/Quant_Dashboard_Data --out site

It reads the quant-terminal-daily outputs, runs the backtest engine once per strategy, and writes:
    <out>/index.html           the whole dashboard (data embedded, no server-side code)
    <out>/reports/*.pdf        precomputed PDF reports (backtest per period, signals per comparison)

Requires: pandas, numpy, pyarrow, pandas_market_calendars, Quant_metrics_v5.py, Report_PDF.py (+ reportlab, matplotlib for PDFs)
"""
import argparse, json, os, sys, time, datetime as dt
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import Quant_metrics_v5 as qm   # noqa: E402

# ─────────────────────────────────────────────
# CONFIG (same naming as the Streamlit dashboard)
# ─────────────────────────────────────────────
STRAT_MAP = {"Strategy One": "Four", "Strategy Two": "Five", "Strategy Three": "One", "Strategy Four": "Two",  # "Strategy Five": "Three"
             # monthly versions (client request): month-end weights of Two / Three / Four, held for the whole next month
             "Strategy Five": "Five_Monthly", "Strategy Six": "One_Monthly", "Strategy Seven": "Two_Monthly"}
MONTHLY = {"Strategy One", "Strategy Five", "Strategy Six", "Strategy Seven"}   # rebalanced once a month
MONTHLY_OF = {"Strategy Five": "Strategy Two", "Strategy Six": "Strategy Three", "Strategy Seven": "Strategy Four"}
STRAT_DESC = {
    "Strategy One": "A mean-reversion model engineered to capture high-conviction 'V-bottom' reversals. It identifies extreme sector dislocations and uses a 1-week price confirmation filter to avoid 'falling knives', optimized with low-volatility stock selection.",
    "Strategy Two": "An institutional-grade risk-overlay model that dynamically scales exposure. It automatically raises cash during overbought 'Greed' cycles and deploys capital during 'Fear' capitulations, focusing on high-quality, large-cap leadership.",
    "Strategy Three": "A long-only, macro-driven ensemble model that gauges broad market conviction using index-level momentum and oscillator signals. It dynamically scales market exposure by systematically distributing capital across the entire liquid, actively listed equity universe based on aggregate trend strength.",
    "Strategy Four": "Builds upon the macro-driven foundation of Strategy Three by integrating advanced fundamental filters. It incorporates additional valuation metrics—such as the PEG ratio—and employs enhanced screening methodologies to further refine equity selection and optimize capital distribution.",
}
for _m, _base in MONTHLY_OF.items():
    STRAT_DESC[_m] = (f'{_base} "Monthly". ' + STRAT_DESC[_base] + f" Monthly version: the same signals as {_base}, but the portfolio is only "
        "rebalanced once a month — the target weights of the last trading day of each month are held for the whole next month. "
        "Far less trading and lower costs, at the price of reacting more slowly to the model's daily signals.")
STRAT_STYLE = {"Strategy One": "Sector rotation · L/S · monthly", "Strategy Two": "Regime overlay · L/S",
               "Strategy Three": "Index timing · long", "Strategy Four": "Timing + PEG · long", "Strategy Five": 'Strategy Two "Monthly" · L/S', "Strategy Six": 'Strategy Three "Monthly" · long',
               "Strategy Seven": 'Strategy Four "Monthly" · long'}
STRAT_COLORS = {"Strategy One": "#4C9AFF", "Strategy Two": "#F5A623", "Strategy Three": "#00C2A8",
                "Strategy Four": "#FF6B8B", "Strategy Five": "#F5A623", "Strategy Six": "#00C2A8", "Strategy Seven": "#FF6B8B",  # monthly = colour of its original, dashed line
                "Russell 1000": "#9aa3b2"}
SECTOR_COLORS = {
    "Information Technology": "#4C9AFF", "Financials": "#00C2A8", "Health Care": "#FF6B8B",
    "Consumer Discretionary": "#F5A623", "Industrials": "#B07CFF", "Communication": "#3FD0FF",
    "Consumer Staples": "#7ED957", "Energy": "#FF8A3D", "Utilities": "#FFD84D",
    "Real Estate": "#E36BD8", "Materials": "#A0A7B4", "Other": "#5A5F6A",
}
CAPITAL = 1_000_000
WEIGHT_HISTORY_DAYS = 70      # daily weight rows shipped for the "custom compare date" option
RF = 0.02
MONTHLY_HISTORY = 8           # rebalance dates shipped for monthly models


def slug(label):
    """'Strategy Five' -> 'Strategy_Five' (safe file names for the PDF reports)."""
    import re
    return re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_")


def monthly_rebalance_dates(index, sessions):
    """Last trading day of every month in the weights index. The current month counts only once its last
    NYSE session is in the data (otherwise its last row is just 'today', not a rebalance)."""
    idx = pd.DatetimeIndex(index)
    ends = pd.DatetimeIndex(pd.Series(idx, idx).groupby([idx.year, idx.month]).max().values)
    last = idx[-1]
    nxt = next((pd.Timestamp(s[0]) for s in sessions if pd.Timestamp(s[0]) > last), None)
    if nxt is None:
        nxt = last + pd.offsets.BDay(1)
    if nxt.month == last.month:          # month not finished yet
        ends = ends[ends != last]
    return ends


def month_last_session(after, sessions):
    """Last NYSE session of the first month that ends after 'after' (= the next monthly rebalance)."""
    days = [pd.Timestamp(s[0]) for s in sessions if pd.Timestamp(s[0]) > after]
    if not days:
        return None
    m = (days[0].year, days[0].month)
    same = [d for d in days if (d.year, d.month) == m]
    complete = any((d.year, d.month) != m for d in days)     # calendar reaches into the next month
    return same[-1] if complete else None


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ─────────────────────────────────────────────
# LOADERS
# ─────────────────────────────────────────────
def read_parquet(path):
    df = pd.read_parquet(path)
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def run_strategy(prices, weights, bench_ret):
    eng = qm.PortfolioMetrics(prices, weights, initial_capital=CAPITAL, benchmark_returns=bench_ret)
    summ = qm.StrategyAnalyzer(eng).generate_report()["summary"]
    w = eng.weights
    prev_w = w.shift(1).fillna(0)
    daily = pd.DataFrame({
        "strat": eng.portfolio_returns, "bench": bench_ret,
        "turnover": eng.daily_turnover, "fees": eng.daily_fees,
        "long": w.clip(lower=0).sum(axis=1), "short": w.clip(upper=0).sum(axis=1),
        "n_pos": (w.abs() > 1e-3).sum(axis=1),
        "long_contrib": (prev_w.clip(lower=0) * eng.asset_returns).sum(axis=1),
        "short_contrib": (prev_w.clip(upper=0) * eng.asset_returns).sum(axis=1),
    })
    return daily, float(summ["avg_holding_time_days"])


# ─────────────────────────────────────────────
# Python copies of the dashboard metric helpers (used for the PDFs)
# ─────────────────────────────────────────────
def perf_stats(r, b=None):
    r = r.dropna()
    eq = (1 + r).cumprod()
    total = eq.iloc[-1] - 1
    years = max((r.index[-1] - r.index[0]).days / 365.25, 1e-9)
    cagr = (1 + total) ** (1 / years) - 1 if total > -1 else -1
    vol = r.std() * np.sqrt(252)
    sharpe = (r.mean() * 252 - RF) / vol if vol > 0 else np.nan
    dd_dev = np.sqrt(np.mean(np.minimum(0, r) ** 2)) * np.sqrt(252)
    sortino = (r.mean() * 252 - RF) / dd_dev if dd_dev > 0 else np.nan
    mdd = (eq / eq.cummax() - 1).min()
    m = (1 + r).resample("ME").prod() - 1
    out = {"total": total, "cagr": cagr, "vol": vol, "sharpe": sharpe, "sortino": sortino, "mdd": mdd,
           "calmar": cagr / abs(mdd) if mdd < 0 else np.nan, "pos_months": (m > 0).mean(),
           "best_m": m.max(), "worst_m": m.min(), "var95": np.percentile(r, 5), "skew": r.skew(), "kurt": r.kurt()}
    if b is not None:
        b = b.reindex(r.index).fillna(0)
        cov = np.cov(r, b)
        beta = cov[0, 1] / cov[1, 1] if cov[1, 1] > 0 else np.nan
        rd = RF / 252
        act = r - b
        te = act.std() * np.sqrt(252)
        mb = (1 + b).resample("ME").prod() - 1
        up, dn = mb > 0, mb < 0
        out.update({"beta": beta, "alpha": ((r.mean() - rd) - beta * (b.mean() - rd)) * 252, "corr": r.corr(b), "te": te,
                    "ir": act.mean() * 252 / te if te > 0 else np.nan,
                    "up_cap": m[up].mean() / mb[up].mean() if up.any() else np.nan,
                    "down_cap": m[dn].mean() / mb[dn].mean() if dn.any() else np.nan, "beat_months": (m > mb).mean()})
    return out


def drawdown_table(r, n=5):
    eq = (1 + r).cumprod()
    dd = eq / eq.cummax() - 1
    rows, i, idx = [], 0, dd.index
    under = (dd < 0).values
    while i < len(dd):
        if under[i]:
            j = i
            while j < len(dd) and under[j]: j += 1
            seg = dd.iloc[i:j]
            peak = idx[i - 1] if i > 0 else idx[i]
            trough = seg.idxmin()
            rec = idx[j] if j < len(dd) else None
            rows.append({"Peak": peak, "Trough": trough, "Recovery": rec, "Depth": seg.min(),
                         "ToTrough": (trough - peak).days, "Length": ((rec or idx[-1]) - peak).days})
            i = j
        else:
            i += 1
    return pd.DataFrame(rows).sort_values("Depth").head(n) if rows else pd.DataFrame()


def period_start(index, period):
    end = index[-1]
    starts = {"1Y": end - pd.DateOffset(years=1), "3Y": end - pd.DateOffset(years=3), "5Y": end - pd.DateOffset(years=5),
              "YTD": pd.Timestamp(year=end.year, month=1, day=1), "ALL": index[0]}
    return max(starts[period], index[0])


def build_changes(W, cur_date, prev_date, meta, tape, capital, thr=1e-4):
    cur, prev = W.loc[cur_date], W.loc[prev_date]
    syms = cur.index[(cur.abs() > 1e-8) | (prev.abs() > 1e-8)]
    df = pd.DataFrame({"Symbol": syms, "Prev": prev[syms].values, "Curr": cur[syms].values})
    df["Delta"] = df["Curr"] - df["Prev"]

    def action(r):
        p, c, d = r.Prev, r.Curr, r.Delta
        if abs(p) <= 1e-8 and abs(c) > 1e-8: return "NEW LONG" if c > 0 else "NEW SHORT"
        if abs(p) > 1e-8 and abs(c) <= 1e-8: return "CLOSE LONG" if p > 0 else "COVER SHORT"
        if np.sign(p) != np.sign(c): return "FLIP → LONG" if c > 0 else "FLIP → SHORT"
        if abs(d) < thr: return "HOLD"
        return "INCREASE" if abs(c) > abs(p) else "REDUCE"
    df["Action"] = df.apply(action, axis=1) if len(df) else []
    df["Side"] = np.where(df["Delta"] > thr, "BUY", np.where(df["Delta"] < -thr, "SELL", "—"))
    df = df.merge(meta[["Symbol", "Name", "Sector"]], on="Symbol", how="left").merge(tape[["Symbol", "Current_Price"]], on="Symbol", how="left")
    df["Trade $"] = df["Delta"] * capital
    df["Est. Shares"] = np.where(df["Current_Price"] > 0, df["Trade $"] / df["Current_Price"], np.nan).round(0)
    order = {"NEW LONG": 0, "NEW SHORT": 1, "FLIP → LONG": 2, "FLIP → SHORT": 3, "CLOSE LONG": 4, "COVER SHORT": 5, "INCREASE": 6, "REDUCE": 7, "HOLD": 8}
    df["_o"] = df["Action"].map(order)
    df["_a"] = -df["Delta"].abs()
    return df.sort_values(["_o", "_a"]).drop(columns=["_o", "_a"])


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────
def _finite(o):
    """NaN / inf -> None (JSON null), everywhere in the data pack."""
    import math
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    return o


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-dir", default=os.environ.get("QT_BASE_DIR", "Quant_Dashboard_Data"))
    ap.add_argument("--out", default="site")
    ap.add_argument("--template", default=os.path.join(HERE, "terminal_template.html"))
    ap.add_argument("--no-pdf", action="store_true", help="skip the precomputed PDF reports")
    args = ap.parse_args()
    B = args.base_dir
    os.makedirs(os.path.join(args.out, "reports"), exist_ok=True)
    t_start = time.time()

    log("loading data")
    meta = pd.read_csv(f"{B}/1_Reference/Meta_Data.csv")
    tape = pd.read_csv(f"{B}/2_Live_Signals/Current_1M_Returns.csv")
    prices = read_parquet(f"{B}/3_Backtests/Strategy_prices.parquet")
    bench_p = read_parquet(f"{B}/3_Backtests/price_benchmark.parquet")
    bench_ret = bench_p.iloc[:, 0].reindex(prices.index).ffill().pct_change().fillna(0)
    idx = prices.index

    pack = {"generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data_date": idx[-1].strftime("%Y-%m-%d"), "capital": CAPITAL, "rf": RF,
            "dates": [d.strftime("%Y-%m-%d") for d in idx],
            "bench": np.round(np.nan_to_num(bench_ret.values), 7).tolist(),
            "strategies": {}, "sector_colors": SECTOR_COLORS, "strat_colors": STRAT_COLORS}

    # NYSE sessions around the data date (market status + freshness are evaluated in the browser)
    try:
        import pandas_market_calendars as mcal
        sch = mcal.get_calendar("NYSE").schedule(start_date=idx[-1] - pd.Timedelta(days=40), end_date=idx[-1] + pd.Timedelta(days=60))
        pack["sessions"] = [[d.strftime("%Y-%m-%d"), int(r.market_open.timestamp() * 1000), int(r.market_close.timestamp() * 1000)]
                            for d, r in sch.iterrows()]
    except Exception as e:
        log(f"WARNING: no market calendar ({e}); market status will show '—'")
        pack["sessions"] = []

    needed_syms, dailies, weights_all, holding, rebal = set(), {}, {}, {}, {}
    for label, key in STRAT_MAP.items():
        wf = f"{B}/3_Backtests/Strategy_{key}_weights.parquet"
        if not os.path.exists(wf):
            log(f"WARNING: {os.path.basename(wf)} not found — {label} skipped")
            continue
        log(f"backtest {label} (Strategy_{key})")
        W = read_parquet(wf).fillna(0)
        daily, hold = run_strategy(prices, W, bench_ret)
        dailies[label], weights_all[label], holding[label] = daily, W, hold
        if label in MONTHLY:
            # monthly model: ship only its rebalance dates (each month-end), so "current" = last rebalance
            rd = monthly_rebalance_dates(W.index, pack["sessions"])
            rebal[label] = rd
            keep = rd[-MONTHLY_HISTORY:]
        else:
            # weight history: last N rows + previous month-ends (so "previous month-end" always works)
            me = pd.Series(W.index, W.index).groupby([W.index.year, W.index.month]).max().values[-4:]
            keep = W.index[-WEIGHT_HISTORY_DAYS:].union(pd.DatetimeIndex(me))
        hist = []
        for d in keep:
            row = W.loc[d]
            nz = row[row.abs() > 1e-8]
            needed_syms.update(nz.index)
            hist.append([d.strftime("%Y-%m-%d"), {k: round(float(v), 6) for k, v in nz.items()}])
        r6 = lambda s: np.round(np.nan_to_num(s.values.astype(float)), 7).tolist()
        pack["strategies"][label] = {
            "key": key, "desc": STRAT_DESC.get(label, ""), "style": STRAT_STYLE.get(label, ""), "color": STRAT_COLORS.get(label, "#ccc"),
            "ret": r6(daily["strat"]), "long": np.round(np.nan_to_num(daily["long"].values), 5).tolist(), "short": np.round(np.nan_to_num(daily["short"].values), 5).tolist(),
            "turnover": np.round(np.nan_to_num(daily["turnover"].values), 6).tolist(), "fees": np.round(np.nan_to_num(daily["fees"].values), 8).tolist(),
            "npos": daily["n_pos"].astype(int).tolist(), "lc": r6(daily["long_contrib"]), "sc": r6(daily["short_contrib"]),
            "holding_days": round(hold, 4), "signal_date": keep[-1].strftime("%Y-%m-%d"), "weights": hist,
        }
        if label in MONTHLY:
            nr = month_last_session(keep[-1], pack["sessions"])
            pack["strategies"][label].update({"rebalance": "monthly",
                                              "next_rebalance": nr.strftime("%Y-%m-%d") if nr is not None else None})

    # meta for every symbol we ship
    mt = meta.set_index("Symbol")
    tp = tape.set_index("Symbol")
    sym_meta = {}
    for s in sorted(needed_syms | set(tape["Symbol"])):
        name = mt["Name"].get(s) if "Name" in mt else None
        sector = mt["Sector"].get(s) if "Sector" in mt else None
        px = tp["Current_Price"].get(s) if "Current_Price" in tp else None
        r1 = tp["1M_Return"].get(s) if "1M_Return" in tp else None
        sym_meta[s] = [None if pd.isna(name) else str(name), None if pd.isna(sector) else str(sector),
                       None if px is None or pd.isna(px) else round(float(px), 4), None if r1 is None or pd.isna(r1) else round(float(r1), 5)]
    pack["meta"] = sym_meta
    t = tape[tape["1M_Return"].abs() >= 0.2]
    pack["tape"] = [[r.Symbol, round(float(r.Current_Price), 2), round(float(r["1M_Return"]), 4)] for _, r in t.iterrows()]


    # ── Precomputed PDF reports ──
    pdfs = {}
    if not args.no_pdf:
        try:
            import Report_PDF as rpdf
            for label in dailies:
                pdfs[label] = {"bt": {}, "sig": {}}
                daily = dailies[label]
                for per in ["ALL", "5Y", "3Y", "1Y", "YTD"]:
                    st0 = period_start(daily.index, per)
                    d = daily.loc[st0:].copy()
                    if len(d) < 30: continue
                    d.iloc[0, d.columns.get_indexer(["strat", "bench"])] = 0.0
                    S, Bs = perf_stats(d["strat"], d["bench"]), perf_stats(d["bench"])
                    fn = f"{slug(label)}_backtest_{per}.pdf"
                    with open(os.path.join(args.out, "reports", fn), "wb") as f:
                        f.write(rpdf.build_backtest_pdf(label, STRAT_DESC.get(label, ""), d, S, Bs, holding[label], perf_stats, drawdown_table))
                    pdfs[label]["bt"][per] = f"reports/{fn}"
                log(f"PDF backtest reports: {label}")
                W = weights_all[label]
                if label in MONTHLY:                       # current = last rebalance, compared with the one before
                    rd = rebal[label]
                    cur = rd[-1]
                    prevs = {"prev": rd[-2] if len(rd) > 1 else W.index[0]}
                else:
                    cur = W.index[-1]
                    prevs = {"prev": W.index[-2] if len(W) > 1 else cur}
                    before = W.index[W.index < cur.to_period("M").start_time]
                    prevs["month"] = before[-1] if len(before) else W.index[0]
                last = W.loc[cur]
                sig = pd.DataFrame({"Symbol": last.index, "Weight": last.values})
                sig = sig[sig["Weight"].abs() > 1e-8].merge(meta[["Symbol", "Name", "Sector"]], on="Symbol", how="left") \
                    .merge(tape[["Symbol", "Current_Price", "1M_Return"]], on="Symbol", how="left").rename(columns={"1M_Return": "Ret1M"})
                longs = sig[sig.Weight > 0].sort_values("Weight", ascending=False).copy(); longs.insert(0, "Rank", range(1, len(longs) + 1))
                shorts = sig[sig.Weight < 0].sort_values("Weight").copy(); shorts.insert(0, "Rank", range(1, len(shorts) + 1))
                L, Sx = longs.Weight.sum(), shorts.Weight.abs().sum()
                for k, pdate in prevs.items():
                    ch = build_changes(W, cur, pdate, meta, tape, CAPITAL)
                    summ = {"L": L, "S": Sx, "net": L - Sx, "gross": L + Sx, "unalloc": max(0.0, 1 - L - Sx),
                            "turnover": ch["Delta"].abs().sum() / 2, "n_orders": int((ch["Action"] != "HOLD").sum())}
                    nxt = next((pd.Timestamp(s[0]) for s in pack["sessions"] if pd.Timestamp(s[0]) > cur), None)
                    fn = f"{slug(label)}_signals_vs_{k}.pdf"
                    with open(os.path.join(args.out, "reports", fn), "wb") as f:
                        f.write(rpdf.build_signals_pdf(label, STRAT_DESC.get(label, ""), cur, nxt, pdate, CAPITAL, summ, ch, longs, shorts, SECTOR_COLORS))
                    pdfs[label]["sig"][k] = {"file": f"reports/{fn}", "prev": pdate.strftime("%Y-%m-%d")}
                log(f"PDF signal reports: {label}")
        except ImportError as e:
            log(f"WARNING: PDFs skipped ({e}) — pip install reportlab")
    pack["pdfs"] = pdfs

    # ── Write site ──
    with open(args.template, encoding="utf-8") as f:
        html = f.read()
    payload = json.dumps(_finite(pack), separators=(",", ":"), allow_nan=False, default=lambda o: None).replace("</", "<\\/")
    html = html.replace("/*__PACK__*/null", payload)
    tmp = os.path.join(args.out, "index.html.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html)
    os.replace(tmp, os.path.join(args.out, "index.html"))   # atomic swap: visitors never see a half-written page
    log(f"done in {time.time()-t_start:.0f}s → {args.out}/index.html ({os.path.getsize(os.path.join(args.out, 'index.html'))/1e6:.1f} MB)")


if __name__ == "__main__":
    main()
