#!/usr/bin/env python3
"""
Scrape AIA Singapore ILP fund performance and write aia-funds.json.

The performance table on the AIA page is rendered in-browser by a Morningstar
widget (often inside an iframe), so we drive a real headless Chromium with
Playwright, wait for the table to appear, and read it out of the DOM.

Output shape (consumed by the dashboard's index.html):
{
  "asOf": "2026-07-31",
  "sample": false,
  "updatedUtc": "2026-08-16T01:30:00Z",
  "funds": [
    {"name":"AIA ...","cls":"Equity","ccy":"SGD","src":"Cash/SRS",
     "m1":6.2,"ytd":9.4,"y1":18.7,"y3":11.2,"y5":9.8}
  ]
}

Selectors here are content-based and defensive because the live DOM can't be
inspected ahead of time. If a run comes back with 0 funds, open the files in
./debug/ (also uploaded as a CI artifact on failure) and tune COLUMN_PATTERNS
or the tab labels below.
"""

import re
import sys
import json
import pathlib
import datetime as dt
from playwright.sync_api import sync_playwright

URL = "https://www.aia.com.sg/en/our-products/save-and-invest/aia-funds-information/fund-performance"
OUT = pathlib.Path("aia-funds.json")
DEBUG_DIR = pathlib.Path("debug")

# Regexes that identify each return column from its header text.
COLUMN_PATTERNS = {
    "m1":  r"\b1\s*(m|mth|month)s?\b",
    "ytd": r"ytd|year[\s\-]*to[\s\-]*date",
    "y1":  r"\b1\s*(y|yr|year)s?\b",
    "y3":  r"\b3\s*(y|yr|year)s?\b",
    "y5":  r"\b5\s*(y|yr|year)s?\b",
}

# Tab labels used to enrich each fund with asset class / currency.
# The main (default) tab is scraped for the return numbers; these two are
# scraped only to learn each fund's grouping. Adjust the visible text if the
# site renames the tabs.
CLASS_TAB = "asset class"
CCY_TAB = "currency"

# Words that mark a grouping header row rather than a fund row.
KNOWN_CLASSES = ["equity", "fixed income", "bond", "mixed", "balanced",
                 "money market", "multi asset", "multi-asset", "cash"]
KNOWN_CCYS = ["sgd", "usd", "eur", "gbp", "aud", "jpy"]

# JS that serialises every <table> on a frame into {headers, rows}.
TABLE_JS = """
(tables) => tables.map(t => {
  const norm = el => (el.innerText || '').replace(/\\s+/g,' ').trim();
  let headers = [...t.querySelectorAll('thead th')].map(norm);
  const bodyRows = [...t.querySelectorAll('tbody tr')].map(
    tr => [...tr.querySelectorAll('td,th')].map(norm)
  );
  let rows = bodyRows;
  if (headers.length === 0 && rows.length) { headers = rows.shift(); }
  return { headers, rows };
})
"""


def parse_num(s):
    """'+6.2%' -> 6.2 ; '-', 'N/A', '' -> None ; '(1.3)' -> -1.3"""
    if s is None:
        return None
    t = s.strip().replace("%", "").replace(",", "").replace("\u2212", "-")
    if t in ("", "-", "–", "—", "*", "N/A", "n.a.", "n.a", "NA", "na", "NM"):
        return None
    if t.startswith("(") and t.endswith(")"):
        t = "-" + t[1:-1]
    try:
        return round(float(t), 2)
    except ValueError:
        return None


def find_col(headers, pattern):
    for i, h in enumerate(headers):
        if re.search(pattern, h, re.I):
            return i
    return None


def score_table(tbl):
    """How 'performance-like' a table is: count of % cells."""
    n = 0
    for row in tbl["rows"]:
        for cell in row:
            if "%" in cell:
                n += 1
    return n


def all_tables(page):
    """Every table across the main frame and any child frames."""
    out = []
    for frame in page.frames:
        try:
            tables = frame.eval_on_selector_all("table", TABLE_JS)
        except Exception:
            continue
        for t in tables:
            if t.get("rows"):
                out.append((frame, t))
    return out


def accept_cookies(page):
    for label in ["Accept", "Accept All", "I Accept", "Agree"]:
        try:
            btn = page.get_by_role("button", name=re.compile(label, re.I))
            if btn.count():
                btn.first.click(timeout=2500)
                page.wait_for_timeout(500)
                return
        except Exception:
            pass


def click_tab(page, label):
    """Best-effort click on a tab whose text contains `label`."""
    try:
        el = page.get_by_text(re.compile(label, re.I))
        if el.count():
            el.first.click(timeout=4000)
            page.wait_for_timeout(2500)
            return True
    except Exception:
        pass
    return False


def wait_for_perf_table(page, timeout_ms=45000):
    """Wait until some frame has a table with several % cells."""
    deadline = dt.datetime.utcnow() + dt.timedelta(milliseconds=timeout_ms)
    best = None
    while dt.datetime.utcnow() < deadline:
        tables = all_tables(page)
        if tables:
            best = max(tables, key=lambda ft: score_table(ft[1]))
            if score_table(best[1]) >= 5:
                return best
        page.wait_for_timeout(1500)
    return best  # may be None or weak; caller handles


def rows_to_funds(tbl):
    """Map a returns table into fund dicts keyed by fund name."""
    headers = tbl["headers"]
    idx = {k: find_col(headers, p) for k, p in COLUMN_PATTERNS.items()}
    # Fund name is the first text column.
    funds = {}
    for row in tbl["rows"]:
        if not row:
            continue
        name = row[0].strip()
        if not name:
            continue
        # skip group-header rows (no numeric content at all)
        if not any("%" in c or parse_num(c) is not None for c in row[1:]):
            continue
        rec = {"name": name, "cls": "", "ccy": "", "src": ""}
        for key, i in idx.items():
            rec[key] = parse_num(row[i]) if (i is not None and i < len(row)) else None
        funds[name] = rec
    return funds


def enrich_grouping(page, funds, tab_label, field, known_labels):
    """Click a grouping tab and tag each fund with its group name."""
    if not click_tab(page, tab_label):
        return
    ft = wait_for_perf_table(page, timeout_ms=15000)
    if not ft:
        return
    _, tbl = ft
    current = ""
    for row in tbl["rows"]:
        if not row:
            continue
        first = row[0].strip()
        has_numbers = any("%" in c or parse_num(c) is not None for c in row[1:])
        if not has_numbers and first:
            # looks like a group label row
            low = first.lower()
            if any(k in low for k in known_labels) or len(row) == 1:
                current = first
            continue
        if first in funds and current:
            funds[first][field] = current


def extract_asof(page):
    """Find a published 'as at' date; else fall back to previous month-end."""
    try:
        text = page.inner_text("body")
    except Exception:
        text = ""
    m = re.search(
        r"as\s*(?:at|of)\s*:?\s*(\d{1,2})\s*([A-Za-z]{3,9})\s*(\d{4})",
        text, re.I,
    )
    if m:
        day, mon, year = m.groups()
        for fmt in ("%d %b %Y", "%d %B %Y"):
            try:
                d = dt.datetime.strptime(f"{day} {mon[:3]} {year}", "%d %b %Y").date()
                return d.isoformat()
            except ValueError:
                continue
    # fallback: last day of previous month
    today = dt.date.today()
    first = today.replace(day=1)
    return (first - dt.timedelta(days=1)).isoformat()


def save_debug(page):
    DEBUG_DIR.mkdir(exist_ok=True)
    try:
        (DEBUG_DIR / "page.html").write_text(page.content(), encoding="utf-8")
    except Exception:
        pass
    for i, frame in enumerate(page.frames):
        try:
            html = frame.content()
            (DEBUG_DIR / f"frame_{i}.html").write_text(html, encoding="utf-8")
        except Exception:
            pass
    try:
        page.screenshot(path=str(DEBUG_DIR / "page.png"), full_page=True)
    except Exception:
        pass


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0 Safari/537.36"),
            locale="en-SG",
            viewport={"width": 1440, "height": 2000},
        )
        page = ctx.new_page()
        page.goto(URL, wait_until="networkidle", timeout=90000)
        accept_cookies(page)
        page.wait_for_timeout(2000)

        ft = wait_for_perf_table(page)
        if not ft or score_table(ft[1]) < 5:
            save_debug(page)
            print("ERROR: could not find the performance table. "
                  "See ./debug/ to tune selectors.", file=sys.stderr)
            browser.close()
            sys.exit(1)

        _, main_tbl = ft
        funds = rows_to_funds(main_tbl)
        if not funds:
            save_debug(page)
            print("ERROR: table found but no fund rows parsed. See ./debug/.",
                  file=sys.stderr)
            browser.close()
            sys.exit(1)

        asof = extract_asof(page)

        # Best-effort enrichment (never fatal).
        try:
            enrich_grouping(page, funds, CLASS_TAB, "cls", KNOWN_CLASSES)
        except Exception as e:
            print(f"WARN: asset-class enrichment failed: {e}", file=sys.stderr)
        try:
            enrich_grouping(page, funds, CCY_TAB, "ccy", KNOWN_CCYS)
        except Exception as e:
            print(f"WARN: currency enrichment failed: {e}", file=sys.stderr)

        browser.close()

    payload = {
        "asOf": asof,
        "sample": False,
        "updatedUtc": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "funds": sorted(funds.values(), key=lambda f: f["name"]),
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUT} — {len(payload['funds'])} funds, as of {asof}.")


if __name__ == "__main__":
    main()
