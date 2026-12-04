#!/usr/bin/env python3
"""Market move alerts: post when US futures, the main indexes, the STI or
Bitcoin move sharply. Each level posts once a day, e.g. S&P futures -1%,
then again only if it reaches -2%.

Runs inside the news loop: python3 moves.py   (or --preview to print only)
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}

# symbol, name, flag, alert levels in % (down levels negative)
WATCH = [
    ("ES=F", "S&P 500 futures", "🇺🇸", [-1.0, -2.0, -3.0, 1.5, 2.5]),
    ("NQ=F", "Nasdaq futures", "🇺🇸", [-1.5, -2.5, -4.0, 2.0, 3.0]),
    ("^GSPC", "The S&P 500", "🇺🇸", [-1.5, -2.5, -4.0, 2.0, 3.0]),
    ("^IXIC", "The Nasdaq", "🇺🇸", [-2.0, -3.0, -5.0, 2.5, 4.0]),
    ("^VIX", "The VIX fear index", "🇺🇸", [20.0, 35.0]),
    ("^STI", "Singapore's STI", "🇸🇬", [-1.5, -2.5, 1.5, 2.5]),
    ("BTC-USD", "Bitcoin", "🪙", [-5.0, -10.0, -15.0, 5.0, 10.0]),
]


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def quote(sym):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym)
           + "?range=5d&interval=1d")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    meta = res["meta"]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c]
    prev = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
    price = meta["regularMarketPrice"]
    return price, (price / prev - 1) * 100 if prev else None, meta.get("regularMarketTime", 0)


def session():
    now = datetime.now(ET)
    if now.weekday() > 4:
        return "weekend"
    hm = (now.hour, now.minute)
    if (4, 0) <= hm < (9, 30):
        return "pre-market"
    if (9, 30) <= hm < (16, 0):
        return "open"
    return "closed"


def message(sym, name, flag, pct, price, level):
    sess = session()
    down = pct < 0
    if sym == "^VIX":
        head = f"{flag} Fear is spiking on Wall Street: the VIX jumps to {price:.1f}."
        body = f"The VIX is up {pct:+.1f}% today. Readings above {level:.0f} signal heavy market stress."
        return f"JUST IN: {head}\n\n{body}"
    levels = next(ls for s, *_, ls in WATCH if s == sym)
    big = abs(level) >= 2 * min(abs(l) for l in levels if (l < 0) == down)
    if sym.endswith("=F"):
        when = "before the US open" if sess == "pre-market" else "in futures trading"
        verb = ("are crashing" if big else "are falling sharply") if down else ("are surging" if big else "are jumping")
        head = f"{flag} US stock futures {verb} {when}."
        body = f"{name} are {'down' if down else 'up'} {pct:+.1f}%."
    else:
        verb = ("is crashing" if big else "drops sharply") if down else ("is surging" if big else "jumps")
        head = f"{flag} {name} {verb}, {'down' if down else 'up'} {pct:+.1f}% today."
        cur = "S$" if sym == "^STI" else "$"
        body = f"It's at {cur}{price:,.2f}." if sym == "BTC-USD" else f"It's at {price:,.2f}."
    return f"JUST IN: {head}\n\n{body}"


def due(st, today):
    posts = []
    sess = session()
    for sym, name, flag, levels in WATCH:
        if sym.startswith("^") and sym not in ("^VIX", "^STI") and sess != "open":
            continue  # cash indexes only move during US trading hours
        if sym == "^VIX" and sess != "open":
            continue
        try:
            price, pct, _ = quote(sym)
        except Exception as e:
            log("move check failed:", sym, e)
            continue
        if pct is None:
            continue
        hit = None
        for lvl in levels:
            if sym == "^VIX":
                if price >= lvl:
                    hit = lvl
            elif (lvl < 0 and pct <= lvl) or (lvl > 0 and pct >= lvl):
                if hit is None or abs(lvl) > abs(hit):
                    hit = lvl
        if hit is None:
            continue
        key = f"move:{sym}:{today}:{hit}"
        if key in st.get("events_done", []):
            continue
        # rank: how far past its first alert level this move is
        size = price / levels[0] if sym == "^VIX" else abs(pct) / min(abs(l) for l in levels if (l < 0) == (pct < 0))
        posts.append((size, key, message(sym, name, flag, pct, price, hit)))
    posts.sort(key=lambda p: -p[0])
    return posts


def main():
    try:
        st = json.load(open(STATE_FILE))
    except Exception:
        st = {}
    today = datetime.now(ET).date().isoformat()
    posts = due(st if "--preview" not in sys.argv else {}, today)
    if "--preview" in sys.argv:
        log("session:", session())
        for sym, name, *_ in WATCH:
            try:
                p, pct, _ = quote(sym)
                log(f"{name}: {p:,.2f} ({pct:+.2f}%)")
            except Exception as e:
                log(name, "failed", e)
        for _, _, text in posts:
            print("---\n" + text)
        return
    if posts:
        import newsbot
        # Only the biggest move per run, so a sell-off is one post, not five
        _, key, text = posts[0]
        if newsbot.send(text):
            log("posted move:", key)
            # mark this and any smaller level for the same symbol as done
            st.setdefault("events_done", []).extend(k for _, k, _ in posts)
        st["events_done"] = st.get("events_done", [])[-300:]
        json.dump(st, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
