# Quant Terminal — Deployment Guide

This guide takes you from nothing to a running dashboard at `https://your-domain`, updated automatically every
weekday after the US close. No programming is needed: you copy commands and click through a few web pages.

**Time needed:** about 1½ hours the first time (most of it waiting for downloads).

---

## 0. What you need

| Item | Notes | Cost |
|---|---|---|
| **Kaggle account** | [kaggle.com](https://www.kaggle.com). **Verify your phone number** (Settings → Phone verification) — notebooks need it to use the internet. | free |
| **EODHD subscription** | [eodhd.com](https://eodhd.com) — a plan with *End-of-Day historical data* for US stocks (e.g. "EOD Historical Data — All World"). You need its **API key**. | paid |
| **A server (VPS)** | Ubuntu 22.04 or 24.04, 2 vCPU, 4 GB RAM, 20 GB disk is plenty (e.g. Contabo, Hetzner, DigitalOcean). You need its **IP address** and **root password or SSH key**. | ~5 $/month |
| **A domain name** | Any domain, or a free sub-domain from [duckdns.org](https://www.duckdns.org). | free / paid |
| **The two data files** | `IWB_holdings_20220823.csv` and `historical_russell.csv` in the `data/` folder (see `data/README.md`). | — |

Throughout this guide, replace:
* `YOUR_KAGGLE_USERNAME` → your Kaggle user name (shown in your profile URL),
* `YOUR_SERVER_IP` → your server's IP address,
* `terminal.example.com` → your domain.

---

## 1. How the pieces fit

1. **Kaggle** does the heavy computing for free, in three notebooks:
   * `updating-russell-1000-list` — **weekly**: downloads the current Russell 1000 member list from iShares and
     appends it to a dataset that holds the full membership history.
   * `russell-1000-prices-history` — **monthly**: downloads the full daily price history (2015 → today) from EODHD.
   * `quant-terminal-daily` — **every weekday**: adds the newest days, runs the seven strategies and writes the
     dashboard data.
2. **Your server** starts the daily notebook 15 minutes after the US close, downloads its results one hour later,
   builds the web page and serves it with nginx. If a run is incomplete it retries automatically.

---

## 2. Kaggle setup

### 2.1 Create an API token
Kaggle → click your photo → **Settings** → section **API** → **Create New Token**.
A file `kaggle.json` downloads. Open it with Notepad: it contains `"username"` and `"key"`. Keep it private —
you need both values in 2.2 and in step 3.

### 2.2 Add your secrets
Secrets are attached per notebook; you will tick them in step 2.4. Create them once:
open any notebook → **Add-ons → Secrets → Add a new secret**, and add:

| Label | Value |
|---|---|
| `EODHD` | your EODHD API key |
| `KAGGLE_USERNAME` | `username` from kaggle.json |
| `KAGGLE_KEY` | `key` from kaggle.json |

### 2.3 Create the membership dataset
Kaggle → **Datasets → New Dataset**:
* Title: **`russell-1000-historical-universe-loader`** (exactly this — the notebooks look for this name)
* Upload both files from the `data/` folder: `IWB_holdings_20220823.csv` and `historical_russell.csv`
* Visibility: **Private** → **Create**

### 2.4 Create the three notebooks
For each notebook below: Kaggle → **Code → New Notebook** → **File → Import Notebook** → choose the file from the
`kaggle/` folder. Then:

1. **Rename** it to the exact title given (top-left; the title becomes its address).
2. In the **first code cell (Settings)**, replace `YOUR_KAGGLE_USERNAME` with your user name.
3. Right panel → **Session options → Internet → On**.
4. Right panel → **Add Input** → add the inputs listed.
5. **Add-ons → Secrets** → tick the secrets listed.
6. **Save Version → Save & Run All**, and wait until it shows ✅ (check the log if it shows an error).
7. Set the **schedule** (Kaggle notebook page → ⋮ / clock icon → Schedule).

Create them **in this order**:

| # | File | Title on Kaggle | Inputs | Secrets | Schedule |
|---|---|---|---|---|---|
| A | `2_russell-1000-prices-history.ipynb` | `russell-1000-prices-history` | dataset `russell-1000-historical-universe-loader` | `EODHD`, `KAGGLE_USERNAME`, `KAGGLE_KEY` | **monthly** |
| B | `1_updating-russell-1000-list.ipynb` | `updating-russell-1000-list` | dataset `russell-1000-historical-universe-loader` | `KAGGLE_USERNAME`, `KAGGLE_KEY` | **weekly** |
| C | `3_quant-terminal-daily.ipynb` | `quant-terminal-daily` | dataset `russell-1000-historical-universe-loader`, notebook output `russell-1000-prices-history` | `EODHD`, `KAGGLE_USERNAME`, `KAGGLE_KEY` | **none** — the server starts it |

What a good first run looks like:
* **A** ends with `✅ all checks passed` and `✅ saved — output size ~90 MB` (download takes ~2 minutes).
* **B** shows the newest list date and `✅ new version published` (or `history unchanged`).
* **C** prints `EODHD: 13xx/13xx tickers`, `mode: eodhd` and ends without errors (~30 minutes).

> Notebook C also needs the private key dataset `quant-terminal-keys`. The server creates it for you in step 3.4
> and attaches it automatically to every run it starts — you do not add it by hand.

---

## 3. Server setup

### 3.1 Point your domain at the server
At your domain provider (or duckdns.org), create an **A record** for `terminal.example.com` → `YOUR_SERVER_IP`.
It can take a few minutes to become active.

### 3.2 Copy the package to the server
On your own computer (Windows: open **PowerShell**; Mac/Linux: **Terminal**), in the folder that holds the zip:
```bash
scp quant-terminal.zip root@YOUR_SERVER_IP:/root/
ssh root@YOUR_SERVER_IP
```
You are now on the server. Unzip:
```bash
apt-get update && apt-get install -y unzip
cd /root && unzip -o quant-terminal.zip && cd quant-terminal
```

### 3.3 Install (run the installer twice)
```bash
sudo bash vps/install.sh
```
The first run installs Python, nginx and the dashboard into `/opt/quant-terminal`, and creates the settings file.
Fill it in:
```bash
nano /opt/quant-terminal/.env
```
Set `KAGGLE_USERNAME`, `KAGGLE_KEY` (from kaggle.json) and `DOMAIN`. Save with **Ctrl+O, Enter**, exit with **Ctrl+X**.
Then run the installer again:
```bash
sudo bash vps/install.sh
```
It must end with `✅ Kaggle API works for …` and list two timers (`quant-kaggle-run`, `quant-kaggle-sync`).

### 3.4 Store the EODHD key for automatic runs
```bash
sudo /opt/quant-terminal/vps/set_eodhd_key.sh
```
Paste the key (nothing is shown while you paste — that is normal) and press Enter. The script checks it with EODHD
first and only saves it if EODHD accepts it: `✅ key OK - private dataset … created`.

### 3.5 Turn on HTTPS
```bash
apt-get install -y certbot python3-certbot-nginx
certbot --nginx -d terminal.example.com --redirect -m you@example.com --agree-tos -n
```
Certificates renew automatically.

### 3.6 First load (instead of waiting for tonight)
Wait ~2 minutes after step 3.4 (Kaggle needs a moment to publish the key dataset), then:
```bash
sudo systemctl start quant-kaggle-run.service
tail -3 /var/log/quant-terminal.log          # "run started (…, key dataset attached)"
```
About 35 minutes later:
```bash
sudo systemctl start quant-kaggle-sync.service
tail -3 /var/log/quant-terminal.log          # "done - data_last_date 20XX-XX-XX, mode eodhd"
```
Open `https://terminal.example.com` — the Quant Terminal appears with all seven strategies.

---

## 4. Daily operation (automatic)

| When (New York time) | What happens |
|---|---|
| Mon–Fri 16:15 | the server starts `quant-terminal-daily` on Kaggle |
| Mon–Fri 17:15 | the server downloads the results, rebuilds the site; retries up to 2× if needed |
| weekly / monthly | Kaggle runs notebooks B and A on their own schedules |

Each morning the page shows **Latest data = previous session → Trade on = today**.
Monthly strategies (One, Five, Six, Seven) show **Last rebalance / Next rebalance** instead.
Clock changes and market holidays need nothing from you.

**Check it any time:**
```bash
tail -5 /var/log/quant-terminal.log
systemctl list-timers 'quant-kaggle-*'
cat /opt/quant-terminal/data/Quant_Dashboard_Data/1_Reference/data_status.json
```
A healthy night ends with `done - data_last_date <today>, mode eodhd`.

---

## 5. Maintenance

| Task | How |
|---|---|
| **New / renewed EODHD key** | Update the Kaggle Secret `EODHD`, then run `sudo /opt/quant-terminal/vps/set_eodhd_key.sh` |
| **New Kaggle token** | Update `KAGGLE_KEY` in `/opt/quant-terminal/.env` and in Kaggle Secrets |
| **Update the dashboard code** | Copy the new files into the package folder, `sudo bash vps/install.sh`, then `sudo systemctl start quant-kaggle-sync.service` |
| **Change a notebook** | Edit it on Kaggle and **Quick Save** — the server always runs the latest saved version |
| **Pause updates** | `sudo systemctl stop quant-kaggle-run.timer quant-kaggle-sync.timer` (`start` to resume) |

---

## 6. Troubleshooting

| What you see | Cause | Fix |
|---|---|---|
| Log: `mode yfinance` + `WARNING`/retry | EODHD key rejected or missing | Test it: `sudo /opt/quant-terminal/vps/set_eodhd_key.sh` (it tells you if EODHD accepts the key) |
| Log: `pull … failed` | wrong Kaggle name or token | Check `KAGGLE_USERNAME`, `KAGGLE_KEY`, `KAGGLE_NOTEBOOK` in `.env`; the notebook title must be `quant-terminal-daily` |
| Log: `run failed: … ERROR` | the notebook crashed | Kaggle → `quant-terminal-daily` → latest version → **Logs** |
| Log: `no more retries today` | market holiday, or a repeated problem | On a holiday nothing is needed; otherwise read the lines above it |
| Page shows "N sessions behind" | nightly runs failing | Read the log, fix, then run step 3.6 again |
| Page does not load | nginx / DNS / certificate | `nginx -t`, `systemctl status nginx`, check the A record of your domain |
| Notebook A stops with `CHECKS FAILED` | EODHD returned too little data | Nothing is overwritten; check the EODHD key and re-run A |

---

## 7. Security notes

* `.env` (Kaggle key) and `/opt/quant-terminal/keys/` (EODHD key) are readable by root only — keep it that way.
* The dataset `quant-terminal-keys` and the three notebooks must stay **Private** on Kaggle.
* The web page itself has no login. To restrict access, add HTTP basic auth to the nginx site
  (`apt-get install apache2-utils`, `htpasswd -c /etc/nginx/.htpasswd yourname`, then add
  `auth_basic "Quant Terminal"; auth_basic_user_file /etc/nginx/.htpasswd;` inside the `server { … }` block).
