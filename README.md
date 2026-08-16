# AIA ILP Fund Performance — auto-updating dashboard

A GitHub Actions job scrapes the [AIA ILP fund performance page][aia] once a day,
writes `aia-funds.json`, and commits it when the numbers change. GitHub Pages
serves `index.html`, which reads that JSON and shows the **Top 3 funds by last
month's return** and the **Top 3 by 1-year return**, plus a sortable table.

No servers, no cost — it runs on GitHub's free tier.

[aia]: https://www.aia.com.sg/en/our-products/save-and-invest/aia-funds-information/fund-performance

## Files

| File | What it does |
|------|--------------|
| `index.html` | The dashboard. Loads `aia-funds.json` on open (`DATA_URL` is already set). |
| `scrape_aia_funds.py` | Playwright scraper → writes `aia-funds.json`. |
| `requirements.txt` | Python deps. |
| `.github/workflows/update-funds.yml` | Daily cron + manual run. Commits on change. |

## One-time setup (about 5 minutes)

1. **Create a repo** and add all these files at the root (keep the
   `.github/workflows/` path exactly).
2. **Enable Pages:** repo *Settings → Pages → Build and deployment → Source:
   Deploy from a branch → `main` / `/ (root)`*. Your dashboard will be at
   `https://<you>.github.io/<repo>/`.
3. **Allow Actions to commit:** *Settings → Actions → General → Workflow
   permissions → Read and write permissions → Save.*
4. **Run it once:** *Actions → “Update AIA fund data” → Run workflow.* After it
   succeeds you'll see `aia-funds.json` in the repo, and the dashboard will show
   live figures instead of the built-in sample.

After that it runs itself daily at 01:30 UTC (09:30 SGT) and only commits when
AIA publishes new numbers.

## `aia-funds.json` shape

```json
{
  "asOf": "2026-07-31",
  "sample": false,
  "updatedUtc": "2026-08-16T01:30:00Z",
  "funds": [
    { "name": "AIA Growth Fund", "cls": "Mixed Assets", "ccy": "SGD",
      "src": "Cash/SRS/CPF", "m1": 2.2, "ytd": 5.0, "y1": 10.9, "y3": 4.8, "y5": 5.7 }
  ]
}
```

`m1` = 1-month return (the "last month" ranking), `y1` = 1-year return, `ytd`,
`y3`/`y5` = 3- and 5-year annualised. Returns are percent numbers; use `null`
for a fund with no figure yet.

## If the first run finds no data

The scraper locates the table by content, but the live Morningstar markup can't
be inspected in advance, so the very first run occasionally needs a nudge. If it
fails or writes 0 funds:

1. Open the failed run → download the **`scrape-debug`** artifact.
2. Look at `frame_*.html` to find the table and its column header text.
3. Tune `COLUMN_PATTERNS` (header regexes) and the `CLASS_TAB` / `CCY_TAB`
   labels near the top of `scrape_aia_funds.py`, then re-run.

Paste that debug output to me and I'll adjust the selectors for you.

## Test locally (optional)

```bash
pip install -r requirements.txt
python -m playwright install chromium
python scrape_aia_funds.py          # writes aia-funds.json
python -m http.server 8000          # then open http://localhost:8000
```

## Notes

- **Fund-metadata columns** (`cls`, `ccy`, `src`) come from the page's grouping
  tabs and are best-effort; if a tab can't be read, returns still populate and
  those filters simply show fewer options.
- Past performance is not indicative of future performance. Figures are
  indicative, in the fund's stated currency, bid-to-bid with income reinvested,
  excluding policy fees. Unofficial convenience view — verify against the
  [official AIA page][aia]. Fund data © Morningstar.
