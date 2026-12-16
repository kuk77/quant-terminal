# Quant Terminal

A private dashboard for seven systematic US-equity strategies on the Russell 1000.
Every weekday after the US close it loads the day's prices, recomputes all strategies and
publishes a fast static web page (overview, live signals, backtests, PDF reports).

**To install it on your own Kaggle account and server, follow [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md).**

## How it works

```
                         KAGGLE (free compute)                                  YOUR SERVER (VPS)
 ┌───────────────────────────────────────────────────────────────┐     ┌──────────────────────────────────┐
 │ 1 updating-russell-1000-list   weekly   iShares IWB holdings   │     │ 16:15 New York  start_run.sh     │
 │        └─> dataset russell-1000-historical-universe-loader     │     │   └─ starts notebook 3 on Kaggle │
 │ 2 russell-1000-prices-history  monthly  full EODHD history     │     │ 17:15 New York  sync.sh          │
 │ 3 quant-terminal-daily         daily    new days + 7 models  <─┼─────┤   ├─ downloads its output        │
 │        └─> Quant_Dashboard_Data (weights, prices, status)    ──┼────>│   ├─ build_terminal.py -> site/  │
 └───────────────────────────────────────────────────────────────┘     │   └─ retries if incomplete       │
                                                                       │ nginx serves site/ over HTTPS    │
                                                                       └──────────────────────────────────┘
```

* **Prices:** EODHD (paid API key). If EODHD is unavailable, notebook 3 falls back to yfinance,
  and if both fail it keeps the last data — the page never breaks, it just shows an older date.
* **Membership:** the Russell 1000 list of each month (iShares IWB holdings), so every month uses the
  index members of that month.
* **Strategies:** One (monthly sector rotation, L/S), Two (regime overlay, L/S), Three (index timing, long),
  Four (timing + PEG, long), and Five / Six / Seven = the monthly-rebalanced versions of Two / Three / Four.

## Folder contents

| Path | What it is |
|---|---|
| `DEPLOYMENT_GUIDE.md` | Step-by-step installation for beginners |
| `.env.example` | Server settings template (Kaggle account, domain, paths) — no secrets inside |
| `kaggle/1_updating-russell-1000-list.ipynb` | Weekly: scrapes the current Russell 1000 list and updates the history dataset |
| `kaggle/2_russell-1000-prices-history.ipynb` | Monthly: full daily price history (2015 → today) from EODHD |
| `kaggle/3_quant-terminal-daily.ipynb` | Daily: adds the new days, runs the seven strategies, writes the dashboard data |
| `dashboard/` | `build_terminal.py` (builds the static site), the page template, metrics and PDF report code |
| `vps/` | Server scripts: `install.sh`, `start_run.sh`, `sync.sh`, `set_eodhd_key.sh`, systemd timers, nginx config |
| `data/` | The two membership files needed once for the first setup (see `data/README.md`) |

## Secrets

Nothing in this package contains a password, API key or server address. You add your own:

* **EODHD API key** → Kaggle Secrets (`EODHD`) and, on the server, `sudo /opt/quant-terminal/vps/set_eodhd_key.sh`
  (stored in a *private* Kaggle dataset so runs started from the server can use it).
* **Kaggle API key** → Kaggle Secrets (`KAGGLE_USERNAME`, `KAGGLE_KEY`) and the server's `.env` (permissions 600).
