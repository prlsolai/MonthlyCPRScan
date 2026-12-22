"""Nifty 500: ascending monthly CPR + daily close crossing above the monthly TC.
Install: pip install yfinance pandas requests
Run after market close: python scanner.py
Writes docs/index.html and results/cpr_scan_DATE.csv
"""
import io
import os
from pathlib import Path
import pandas as pd
import requests
import yfinance as yf

STRICT = True   # True: whole CPR above last month's. False: only the pivot is higher.
LIST_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"


def nifty500():
    r = requests.get(LIST_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    return [s + ".NS" for s in pd.read_csv(io.StringIO(r.text))["Symbol"]]


def cpr(bar):
    p = (bar.High + bar.Low + bar.Close) / 3
    mid = (bar.High + bar.Low) / 2
    other = 2 * p - mid
    return p, max(mid, other), min(mid, other)   # pivot, top (TC), bottom (BC)


def check(df, today):
    df = df.dropna(subset=["High", "Low", "Close"])
    if len(df) < 2 or df.index[-1] != today:
        return None
    monthly = df.groupby(df.index.to_period("M")).agg(
        {"High": "max", "Low": "min", "Close": "last"})
    month = today.to_period("M")
    if month - 1 not in monthly.index or month - 2 not in monthly.index:
        return None
    p, tc, bc = cpr(monthly.loc[month - 1])     # this month's CPR
    pp, ptc, _ = cpr(monthly.loc[month - 2])    # last month's CPR
    ascending = bc > ptc if STRICT else p > pp
    prev_close, close = df.Close.iloc[-2], df.Close.iloc[-1]
    if not (ascending and prev_close <= tc < close):
        return None
    return {"Close": round(close, 2), "TC": round(tc, 2), "Pivot": round(p, 2),
            "BC": round(bc, 2), "Above TC %": round((close / tc - 1) * 100, 2)}


def main():
    symbols = nifty500()
    data = yf.download(symbols, period="6mo", group_by="ticker",
                       auto_adjust=False, progress=False, threads=True)
    today = data.index[-1]
    rows, missing = [], 0
    for s in symbols:
        if s not in data.columns.get_level_values(0) or data[s]["Close"].isna().all():
            missing += 1
            continue
        hit = check(data[s], today)
        if hit:
            rows.append({"Symbol": s[:-3], **hit})
    if missing > len(symbols) * 0.1:
        raise SystemExit(f"No data for {missing} stocks. Run again later.")
    print(f"Data date: {today.date()} | Matches: {len(rows)} | No data: {missing}")
    cols = ["Symbol", "Close", "TC", "Pivot", "BC", "Above TC %"]
    out = pd.DataFrame(rows, columns=cols).sort_values("Above TC %")
    print(out.to_string(index=False))
    Path("results").mkdir(exist_ok=True)
    out.to_csv(f"results/cpr_scan_{today.date()}.csv", index=False)
    write_html(out, today.date(), missing)
    send_telegram(out, today.date())


def send_telegram(out, date):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("Telegram not set up, message skipped.")
        return
    lines = [f"Monthly CPR scan, data date {date}", f"Matches: {len(out)}"]
    lines += [f"{r.Symbol}  Close {r.Close:.2f}  TC {r.TC:.2f}"
              for r in out.itertuples()]
    for i in range(0, len(lines), 60):   # Telegram limits message length
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat_id, "text": "\n".join(lines[i:i + 60])},
                          timeout=30)
        if not r.ok:   # do not print the URL, it contains the token
            raise SystemExit(f"Telegram error {r.status_code}: {r.text}")


def write_html(out, date, missing):
    table = (out.to_html(index=False, border=0, float_format="{:.2f}".format)
             if len(out) else "<p>No stocks matched today.</p>")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monthly CPR Scanner</title>
<style>
:root{{color-scheme:light dark}}
body{{font-family:system-ui,sans-serif;margin:16px}}
.wrap{{overflow-x:auto}}
table{{border-collapse:collapse;width:100%}}
th,td{{padding:8px;border-bottom:1px solid #8886;text-align:right;white-space:nowrap}}
th:first-child,td:first-child{{text-align:left}}
</style></head><body>
<h2>Ascending Monthly CPR: close crossed above TC</h2>
<p>Data date: {date} | Matches: {len(out)} | No data: {missing}</p>
<div class="wrap">{table}</div></body></html>"""
    Path("docs").mkdir(exist_ok=True)
    Path("docs/index.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
