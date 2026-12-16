# Data needed for the first setup

Put these two files here before you start (they go into your Kaggle dataset in step 2.3 of the guide):

| File | What it is |
|---|---|
| `IWB_holdings_20220823.csv` | Original Russell 1000 membership history (iShares IWB holdings, Dec 2015 → Apr 2026) |
| `historical_russell.csv` | The full, up-to-date membership history (all monthly lists until today) |

Both come from the dataset `russell-1000-historical-universe-loader` of the current owner
(Kaggle → that dataset → **Download**). After the first setup, the weekly notebook keeps
`historical_russell.csv` up to date by itself.
