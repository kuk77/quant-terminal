"""
PDF reports for the Quant Terminal (Live Signals and Backtest pages).
Needs: reportlab, matplotlib  ->  pip install reportlab
"""
import io
import datetime as dt
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether)

# ── Palette (print friendly: white page, dark text, orange accent) ──
ORANGE = colors.HexColor("#E8630A")
INK = colors.HexColor("#1B1F24")
MUTED = colors.HexColor("#6B7280")
LINE = colors.HexColor("#D9DCE1")
ZEBRA = colors.HexColor("#F6F7F9")
GREEN = colors.HexColor("#0E9F6E")
RED = colors.HexColor("#D93545")
C_STRAT, C_BENCH, C_RED = "#0A8F7A", "#8A93A3", "#D93545"

PAGE = landscape(A4)
W = PAGE[0] - 30 * mm

S_TITLE = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=18, textColor=INK, leading=22)
S_SUB = ParagraphStyle("s", fontName="Helvetica", fontSize=9.5, textColor=MUTED, leading=13)
S_H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=11, textColor=ORANGE, leading=14, spaceBefore=8, spaceAfter=5)
S_BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=8.8, textColor=INK, leading=12.5)
S_NOTE = ParagraphStyle("n", fontName="Helvetica", fontSize=7.6, textColor=MUTED, leading=10.5)

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": "#C9CDD3", "axes.labelcolor": "#444",
                     "xtick.color": "#555", "ytick.color": "#555", "axes.grid": True, "grid.color": "#ECEEF1",
                     "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False})


# ── helpers ─────────────────────────────────────────────
def _fig_to_img(fig, width, height):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return Image(buf, width=width, height=height)

def _p(x, d=2, sign=False):
    if x is None or (isinstance(x, float) and np.isnan(x)): return "—"
    return f"{x*100:+.{d}f}%" if sign else f"{x*100:.{d}f}%"

def _m(x):
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"

def _n(x, d=2):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:,.{d}f}"

def _table(data, col_widths, num_cols=(), header_bg=INK, zebra=True, font=7.8, color_cells=None):
    t = Table(data, colWidths=col_widths, repeatRows=1)
    st = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font), ("FONT", (0, 1), (-1, -1), "Helvetica", font),
          ("BACKGROUND", (0, 0), (-1, 0), header_bg), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
          ("TEXTCOLOR", (0, 1), (-1, -1), INK), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for c in num_cols:
        st.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    if zebra:
        for r in range(1, len(data)):
            if r % 2 == 0: st.append(("BACKGROUND", (0, r), (-1, r), ZEBRA))
    for (c, r, col) in (color_cells or []):
        st.append(("TEXTCOLOR", (c, r), (c, r), col))
    t.setStyle(TableStyle(st))
    return t

def _sign_colors(data, cols, start_row=1):
    out = []
    for r in range(start_row, len(data)):
        for c in cols:
            v = str(data[r][c]).replace("$", "").replace(",", "").replace("%", "")
            try:
                f = float(v)
                if f > 0: out.append((c, r, GREEN))
                elif f < 0: out.append((c, r, RED))
            except ValueError:
                pass
    return out

def _header_footer(title, subtitle):
    def draw(canvas, doc):
        canvas.saveState()
        w, h = PAGE
        canvas.setFillColor(ORANGE); canvas.rect(0, h - 6, w, 6, stroke=0, fill=1)
        canvas.setFont("Helvetica-Bold", 9); canvas.setFillColor(ORANGE)
        canvas.drawString(15 * mm, h - 14 * mm, "QUANT TERMINAL")
        canvas.setFont("Helvetica", 8); canvas.setFillColor(MUTED)
        canvas.drawString(48 * mm, h - 14 * mm, f"{title}  ·  {subtitle}")
        canvas.drawRightString(w - 15 * mm, h - 14 * mm, f"Generated {dt.datetime.utcnow():%Y-%m-%d %H:%M} UTC")
        canvas.setStrokeColor(LINE); canvas.line(15 * mm, 12 * mm, w - 15 * mm, 12 * mm)
        canvas.setFont("Helvetica", 7); canvas.drawString(15 * mm, 8 * mm,
            "Simulated results, not a trading record. Past performance does not guarantee future results. Not investment advice.")
        canvas.drawRightString(w - 15 * mm, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw

def _doc(buf):
    return SimpleDocTemplate(buf, pagesize=PAGE, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=20 * mm, bottomMargin=16 * mm)


# ═════════════════════════════════════════════════════════
# BACKTEST REPORT
# ═════════════════════════════════════════════════════════
def build_backtest_pdf(label, description, d, S, B, holding_days, perf_stats, drawdown_table, capital=1_000_000):
    """d: daily DataFrame with strat, bench, turnover, fees, long, short, long_contrib, short_contrib (window already sliced)."""
    buf = io.BytesIO()
    doc = _doc(buf)
    t0, t1 = d.index[0], d.index[-1]
    story = [Paragraph(f"{label} — Backtest Report", S_TITLE),
             Paragraph(f"Window {t0:%d %b %Y} → {t1:%d %b %Y} · {len(d):,} trading days · benchmark Russell 1000 · "
                       f"starting capital ${capital:,.0f} · 5 bps fee per unit of turnover · risk-free 2%", S_SUB),
             Spacer(1, 6), Paragraph(description, S_BODY), Spacer(1, 4)]

    # KPI table
    rows = [["Metric", label, "Russell 1000", "Difference"]]
    def add(name, s, b, f, diff=True):
        rows.append([name, f(s), f(b) if b is not None else "—",
                     (f(s - b) if diff and b is not None and not np.isnan(s) and not np.isnan(b) else "—")])
    add("Ending capital", capital * (1 + S["total"]), capital * (1 + B["total"]), _m)
    add("Compounded return", S["total"], B["total"], lambda x: _p(x))
    add("CAGR", S["cagr"], B["cagr"], lambda x: _p(x))
    add("Volatility (ann.)", S["vol"], B["vol"], lambda x: _p(x))
    add("Sharpe ratio", S["sharpe"], B["sharpe"], _n)
    add("Sortino ratio", S["sortino"], B["sortino"], _n)
    add("Max drawdown", S["mdd"], B["mdd"], lambda x: _p(x))
    add("Calmar ratio", S["calmar"], B["calmar"], _n)
    add("% positive months", S["pos_months"], B["pos_months"], lambda x: _p(x, 1))
    add("Best month", S["best_m"], B["best_m"], lambda x: _p(x))
    add("Worst month", S["worst_m"], B["worst_m"], lambda x: _p(x))
    rel = [["Relative & trading", "Value"],
           ["Beta to R1000", _n(S["beta"])], ["Alpha (ann., Jensen)", _p(S["alpha"])],
           ["Correlation to R1000", _n(S["corr"])], ["Tracking error", _p(S["te"])],
           ["Information ratio", _n(S["ir"])],
           ["Up / down capture", f'{S["up_cap"]*100:.0f}% / {S["down_cap"]*100:.0f}%' if not np.isnan(S["up_cap"]) else "—"],
           ["Months beating R1000", _p(S["beat_months"], 1)],
           ["Avg daily turnover", _p(d["turnover"].mean())], ["Est. fees paid", f'${d["fees"].sum()*capital:,.0f}'],
           ["Avg holding time", f"{holding_days:.1f} days"],
           ["Avg gross exposure", _p((d["long"] - d["short"]).mean(), 1)]]
    k1 = _table(rows, [45 * mm, 33 * mm, 33 * mm, 30 * mm], num_cols=(1, 2, 3), color_cells=_sign_colors(rows, [3]))
    k2 = _table(rel, [50 * mm, 32 * mm], num_cols=(1,))
    story += [Paragraph("Key metrics", S_H2), Table([[k1, Spacer(8 * mm, 1), k2]], colWidths=[141 * mm, 10 * mm, 82 * mm],
                                                  style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])]

    # Equity + drawdown
    eq_s, eq_b = capital * (1 + d["strat"]).cumprod(), capital * (1 + d["bench"]).cumprod()
    fig, ax = plt.subplots(figsize=(11, 3.3))
    ax.plot(eq_s.index, eq_s, color=C_STRAT, lw=1.6, label=label)
    ax.plot(eq_b.index, eq_b, color=C_BENCH, lw=1.1, ls="--", label="Russell 1000")
    ax.fill_between(eq_s.index, eq_s, eq_b, where=eq_s >= eq_b, color=C_STRAT, alpha=0.08)
    ax.yaxis.set_major_formatter(mtick.FuncFormatter(lambda v, _: f"${v/1e6:.1f}M"))
    ax.set_title(f"Growth of ${capital:,.0f}", loc="left", fontsize=9, color="#E8630A", fontweight="bold"); ax.legend(loc="upper left")
    story += [PageBreak(), Paragraph("Performance charts", S_H2), _fig_to_img(fig, W, W * 3.3 / 11)]

    fig, axs = plt.subplots(1, 2, figsize=(11, 2.9))
    dd_s, dd_b = eq_s / eq_s.cummax() - 1, eq_b / eq_b.cummax() - 1
    axs[0].fill_between(dd_s.index, dd_s, 0, color=C_RED, alpha=0.35, lw=0); axs[0].plot(dd_s, color=C_RED, lw=0.8, label=label)
    axs[0].plot(dd_b, color=C_BENCH, lw=0.9, ls="--", label="Russell 1000")
    axs[0].yaxis.set_major_formatter(mtick.PercentFormatter(1.0)); axs[0].set_title("Drawdown", loc="left", fontsize=9, color="#E8630A", fontweight="bold")
    win = 252 if len(d) > 300 else 63
    rs = lambda x: (x.rolling(win, min_periods=win // 2).mean() * 252 - 0.02) / (x.rolling(win, min_periods=win // 2).std() * np.sqrt(252))
    axs[1].plot(rs(d["strat"]), color=C_STRAT, lw=1.2, label=label); axs[1].plot(rs(d["bench"]), color=C_BENCH, lw=0.9, ls="--", label="Russell 1000")
    axs[1].axhline(0, color="#999", lw=0.6)
    axs[1].set_title(f"Rolling {'12M' if win == 252 else '3M'} Sharpe ratio", loc="left", fontsize=9, color="#E8630A", fontweight="bold")
    for a in axs: a.legend(loc="lower left", fontsize=7)
    story += [Spacer(1, 4), _fig_to_img(fig, W, W * 2.9 / 11)]

    # Monthly returns table
    ms = (1 + d["strat"]).resample("ME").prod() - 1
    ys = (1 + d["strat"]).resample("YE").prod() - 1
    yb = (1 + d["bench"]).resample("YE").prod() - 1
    mt = pd.DataFrame({"y": ms.index.year, "m": ms.index.month, "v": ms.values}).pivot(index="y", columns="m", values="v").reindex(columns=range(1, 13))
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    data = [["Year"] + months + ["Year", "R1000", "Excess"]]
    for y in mt.index:
        sy = ys[ys.index.year == y].iloc[0]; by = yb[yb.index.year == y].iloc[0]
        data.append([str(y)] + ["" if pd.isna(v) else f"{v*100:+.1f}" for v in mt.loc[y].values] +
                    [f"{sy*100:+.1f}", f"{by*100:+.1f}", f"{(sy-by)*100:+.1f}"])
    cw = [14 * mm] + [15.2 * mm] * 12 + [17 * mm, 17 * mm, 17 * mm]
    tm = _table(data, cw, num_cols=tuple(range(1, 16)), color_cells=_sign_colors(data, list(range(1, 14)) + [15]), font=7.4)
    tm.setStyle(TableStyle([("LINEBEFORE", (13, 0), (13, -1), 0.8, ORANGE), ("FONT", (13, 1), (13, -1), "Helvetica-Bold", 7.4)]))
    story += [PageBreak(), Paragraph("Monthly returns (%) — strategy, with calendar-year comparison to the Russell 1000", S_H2), tm]

    # Annual table + drawdowns
    ann = [["Year", "Strategy", "R1000", "Excess", "Vol", "Sharpe", "Max DD", "Long book", "Short book"]]
    for y in sorted(set(d.index.year)):
        dy = d[d.index.year == y]
        if len(dy) < 5: continue
        sy, by = perf_stats(dy["strat"]), perf_stats(dy["bench"])
        ann.append([str(y), _p(sy["total"], sign=True), _p(by["total"], sign=True), _p(sy["total"] - by["total"], sign=True),
                    _p(sy["vol"], 1), f'{sy["sharpe"]:+.2f}', _p(sy["mdd"], 1),
                    _p((1 + dy["long_contrib"]).prod() - 1, sign=True), _p((1 + dy["short_contrib"]).prod() - 1, sign=True)])
    ta = _table(ann, [20 * mm, 30 * mm, 30 * mm, 30 * mm, 24 * mm, 24 * mm, 26 * mm, 30 * mm, 30 * mm], num_cols=tuple(range(1, 9)),
                color_cells=_sign_colors(ann, [1, 3, 5, 7, 8]))
    ddt = drawdown_table(d["strat"])
    ddr = [["Depth", "Peak", "Trough", "Recovered", "Days"]] + [
        [_p(r.Depth), f"{r.Peak:%Y-%m-%d}", f"{r.Trough:%Y-%m-%d}", f"{r.Recovery:%Y-%m-%d}" if pd.notna(r.Recovery) else "ongoing", str(r.Length)]
        for r in ddt.itertuples()]
    td = _table(ddr, [24 * mm, 30 * mm, 30 * mm, 30 * mm, 20 * mm], num_cols=(0, 4), color_cells=[(0, i, RED) for i in range(1, len(ddr))])
    story += [PageBreak(), Paragraph("Annual performance — strategy vs Russell 1000, with long / short book returns", S_H2), ta,
              Spacer(1, 8), KeepTogether([Paragraph("Worst drawdowns", S_H2), td])]
    story += [Spacer(1, 10), Paragraph(
        "Method: the engine trades to the model's target weights on days they change, lets positions drift with prices on other days, "
        "and charges 5 bps per unit of turnover. Sharpe and Sortino use daily returns annualised over 252 days with a 2% risk-free rate. "
        "The benchmark is the Russell 1000 index, fully invested with no fees. All results are simulated on historical data with rules "
        "designed on that same history, so they are likely better than what to expect going forward.", S_NOTE)]

    doc.build(story, onFirstPage=_header_footer("Backtest report", label), onLaterPages=_header_footer("Backtest report", label))
    return buf.getvalue()


# ═════════════════════════════════════════════════════════
# LIVE SIGNALS REPORT
# ═════════════════════════════════════════════════════════
def build_signals_pdf(label, description, signal_date, trade_date, prev_date, capital, summary, changes, longs, shorts,
                      sector_colors=None):
    """summary: dict with L, S, net, gross, unalloc, turnover, n_orders. changes/longs/shorts as built on the Live Signals page."""
    buf = io.BytesIO()
    doc = _doc(buf)
    sd = lambda x: x.strftime("%a %d %b %Y") if x is not None else "—"
    story = [Paragraph(f"{label} — Live Signal Report", S_TITLE),
             Paragraph(f"Signal date {sd(signal_date)} · execute on {sd(trade_date)} · changes compared with {sd(prev_date)} · "
                       f"portfolio capital ${capital:,.0f}", S_SUB), Spacer(1, 6), Paragraph(description, S_BODY)]

    L, S_ = summary["L"], summary["S"]
    kp = [["Long exposure", "Short exposure", "Net exposure", "Gross exposure", "Unallocated cash", "Positions", "Rebalance turnover"],
          [f"{L*100:.1f}%\n${L*capital:,.0f}", f"{S_*100:.1f}%\n${S_*capital:,.0f}" if len(shorts) else "— (long only)",
           f"{summary['net']*100:+.1f}%", f"{summary['gross']*100:.1f}%\n${summary['gross']*capital:,.0f}",
           f"{summary['unalloc']*100:.1f}%\n${summary['unalloc']*capital:,.0f}", f"{len(longs)+len(shorts)}\n{len(longs)} long · {len(shorts)} short",
           f"{summary['turnover']*100:.1f}%\n{summary['n_orders']} orders"]]
    tk = Table(kp, colWidths=[W / 7] * 7)
    tk.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica", 7), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
                            ("FONT", (0, 1), (-1, 1), "Helvetica-Bold", 10.5), ("TEXTCOLOR", (0, 1), (0, 1), GREEN),
                            ("TEXTCOLOR", (1, 1), (1, 1), RED), ("LINEABOVE", (0, 0), (-1, 0), 2, ORANGE),
                            ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
                            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [Spacer(1, 8), tk]

    # Sector donuts
    books = [("Long book", longs, "#0E9F6E")] + ([("Short book", shorts, "#D93545")] if len(shorts) else [])
    fig, axs = plt.subplots(1, len(books), figsize=(5.5 * len(books), 3.0))
    axs = np.atleast_1d(axs)
    for ax, (ttl, bk, col) in zip(axs, books):
        if bk.empty:
            ax.text(0.5, 0.5, "Book is flat — hold cash", ha="center", va="center", color="#666"); ax.axis("off"); continue
        g = bk.assign(W=bk["Weight"].abs()).groupby(bk["Sector"].fillna("Other"))["W"].sum().sort_values(ascending=False)
        cl = [(sector_colors or {}).get(s, "#9AA3B2") for s in g.index]
        ax.pie(g.values, colors=cl, startangle=90, counterclock=False, wedgeprops=dict(width=0.32, edgecolor="white"))
        ax.text(0, 0.08, f"{g.sum()*100:.1f}%", ha="center", va="center", fontsize=14, fontweight="bold", color=col)
        ax.text(0, -0.18, f"{len(bk)} names", ha="center", va="center", fontsize=8, color="#666")
        ax.legend([f"{s}  {v/g.sum()*100:.0f}%" for s, v in g.items()], loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=7)
        ax.set_title(ttl + " by sector", loc="left", fontsize=9, color="#E8630A", fontweight="bold")
    story += [Spacer(1, 6), _fig_to_img(fig, W * (0.5 if len(books) == 1 else 1.0), W * (0.5 if len(books) == 1 else 1.0) * 3.0 / (5.5 * len(books)))]

    # Orders
    orders = changes[changes["Action"] != "HOLD"].rename(columns={"Trade $": "TradeUSD", "Est. Shares": "EstShares"})
    story += [PageBreak(), Paragraph(f"Rebalance orders · {sd(prev_date)} → {sd(signal_date)}", S_H2)]
    if orders.empty:
        story.append(Paragraph("No weight changes between the two dates — hold current positions.", S_BODY))
    else:
        data = [["Action", "Side", "Symbol", "Name", "Sector", "Prev wt", "New wt", "Δ wt", "Trade $", "≈ Shares", "Last px"]]
        for r in orders.itertuples():
            data.append([r.Action, r.Side, r.Symbol, str(r.Name)[:26] if pd.notna(r.Name) else "—", str(r.Sector)[:22] if pd.notna(r.Sector) else "—",
                         _p(r.Prev, sign=True), _p(r.Curr, sign=True), _p(r.Delta, sign=True), _m(r.TradeUSD),
                         "—" if pd.isna(r.EstShares) else f"{r.EstShares:,.0f}",
                         "—" if pd.isna(r.Current_Price) else f"${r.Current_Price:,.2f}"])
        cc = _sign_colors(data, [7, 8]) + [(1, i, GREEN if data[i][1] == "BUY" else RED) for i in range(1, len(data)) if data[i][1] in ("BUY", "SELL")]
        story.append(_table(data, [24 * mm, 12 * mm, 16 * mm, 50 * mm, 40 * mm, 18 * mm, 18 * mm, 18 * mm, 22 * mm, 17 * mm, 19 * mm],
                            num_cols=tuple(range(5, 11)), color_cells=cc, font=7.2))
        story.append(Spacer(1, 4))
        story.append(Paragraph("Δ wt is the change in target weight. Trade $ and shares use the capital above and the latest close; "
                               "real orders also depend on price drift since the previous rebalance.", S_NOTE))

    # Holdings
    for ttl, bk in (("Long book — current target portfolio", longs), ("Short book — current target portfolio", shorts)):
        if bk.empty: continue
        data = [["#", "Symbol", "Name", "Sector", "Weight", "Allocation", "≈ Shares", "1M return"]]
        for r in bk.itertuples():
            w = abs(r.Weight)
            data.append([str(r.Rank), r.Symbol, str(r.Name)[:30] if pd.notna(r.Name) else "—", str(r.Sector) if pd.notna(r.Sector) else "—",
                         _p(r.Weight, sign=True), f"${w*capital:,.0f}",
                         "—" if pd.isna(r.Current_Price) or r.Current_Price <= 0 else f"{w*capital/r.Current_Price:,.0f}",
                         "—" if pd.isna(r.Ret1M) else _p(r.Ret1M, 1, sign=True)])
        story += [PageBreak(), Paragraph(f"{ttl} · {len(bk)} positions · {bk['Weight'].abs().sum()*100:.1f}% of capital", S_H2),
                  _table(data, [10 * mm, 18 * mm, 62 * mm, 48 * mm, 22 * mm, 28 * mm, 22 * mm, 22 * mm], num_cols=(4, 5, 6, 7),
                         color_cells=_sign_colors(data, [4, 7]), font=7.4)]

    doc.build(story, onFirstPage=_header_footer("Live signal report", label), onLaterPages=_header_footer("Live signal report", label))
    return buf.getvalue()
