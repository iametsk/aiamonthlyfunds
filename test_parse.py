#!/usr/bin/env python3
"""
Dry run for the parsing logic (no network / no browser needed).

Feeds a realistic Morningstar-style performance table into the same functions
the live scraper uses, then prints the parsed funds and the Top 3 rankings the
dashboard would show. Run: python test_parse.py
"""
from scrape_aia_funds import parse_num, rows_to_funds, score_table, COLUMN_PATTERNS, find_col

# A representative table: the column mix AIA/Morningstar ILP tables use.
# Note the "decoy" columns (Bid, Offer, 3 Mth, 6 Mth, 10 Yr) that must NOT be
# mistaken for the ones we want, and messy cells (blank, N/A, parentheses).
HEADERS = ["Fund Name", "Bid", "Offer", "1 Mth", "3 Mth", "6 Mth",
           "YTD", "1 Yr", "3 Yr", "5 Yr", "10 Yr", "Since Inception"]

ROWS = [
    # name,                         bid,     offer,   1m,      3m,     6m,     ytd,     1yr,     3yr,    5yr,    10yr,   incep
    ["AIA Greater China Equity Fund","1.842","1.842", "5.1%",  "9.0%", "12%",  "14.2%", "22.9%", "2.4%", "3.1%", "6.0%", "120.0%"],
    ["AIA India Opportunities Fund", "2.310","2.310", "6.2%",  "8.1%", "11%",  "9.4%",  "18.7%", "11.2%","9.8%", "13.4%","210.0%"],
    ["AIA Global Technology Fund",   "3.005","3.005", "4.8%",  "7.7%", "16%",  "12.0%", "26.4%", "14.6%","15.2%","N/A",  "180.0%"],
    ["AIA Global Bond Fund",         "1.120","1.120", "-0.3%", "0.4%", "1.1%", "1.2%",  "2.6%",  "(1.8)","-0.4%","1.9%", "35.0%"],
    ["AIA Growth Fund",              "2.045","2.045", "2.2%",  "4.0%", "6.0%", "5.0%",  "10.9%", "4.8%", "5.7%", "7.1%", "150.0%"],
    ["AIA Sustainable Multi-Thematic Fund","0.980","0.980","1.1%","2.0%","3.0%","2.4%","6.1%",  "-1.2%","",     "",     "-2.0%"],
    ["Equity", "", "", "", "", "", "", "", "", "", "", ""],  # a group-header decoy row
]

def main():
    tbl = {"headers": HEADERS, "rows": ROWS}
    print(f"Table 'performance score' (count of % cells): {score_table(tbl)}\n")

    print("Column detection from headers:")
    for key, pat in COLUMN_PATTERNS.items():
        i = find_col(HEADERS, pat)
        print(f"  {key:>4}  ->  column {i}  ({HEADERS[i] if i is not None else 'NOT FOUND'})")
    print()

    funds = rows_to_funds(tbl)
    print(f"Parsed {len(funds)} fund rows (group-header row correctly skipped):\n")
    hdr = f"{'Fund':38} {'1Mth':>7} {'YTD':>7} {'1Yr':>7} {'3Yr':>7} {'5Yr':>7}"
    print(hdr); print("-" * len(hdr))
    for f in funds.values():
        def s(v): return "  –  " if v is None else f"{v:+.1f}"
        print(f"{f['name']:38} {s(f['m1']):>7} {s(f['ytd']):>7} {s(f['y1']):>7} {s(f['y3']):>7} {s(f['y5']):>7}")

    def top3(key):
        vals = [f for f in funds.values() if f[key] is not None]
        return sorted(vals, key=lambda f: f[key], reverse=True)[:3]

    print("\nTOP 3 — Last month (by 1-month return):")
    for i, f in enumerate(top3("m1"), 1):
        print(f"  {i}. {f['name']:38} {f['m1']:+.1f}%")

    print("\nTOP 3 — Past 1 year (by 1-year return):")
    for i, f in enumerate(top3("y1"), 1):
        print(f"  {i}. {f['name']:38} {f['y1']:+.1f}%")

    print("\nparse_num edge cases:")
    for raw in ["+6.2%", "-0.3%", "(1.8)", "N/A", "", "-", "1,234.5"]:
        print(f"  {raw!r:10} -> {parse_num(raw)}")

if __name__ == "__main__":
    main()
