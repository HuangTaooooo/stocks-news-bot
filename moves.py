#!/usr/bin/env python3
"""Market move alerts: post when US futures, the main indexes, the STI or
Bitcoin move sharply. Each level posts once a day, e.g. S&P futures -1%,
then again only if it reaches -2%.

Runs inside the news loop: python3 moves.py   (or --preview to print only)
"""
import json, os, sys, time, urllib.parse, urllib.request
import alerts
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}

# symbol, name, flag, alert levels in % (down levels negative)
CONFIG_STOCK_MOVES = bool(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"))).get("stock_move_alerts", False))
WATCH = [
    # Ken's spec: breaking only for index moves above 2%
    # Ken 2026-12-10: no futures in the channel (S&P/Nasdaq futures alerts removed)
    ("^GSPC", "The S&P 500", "🇺🇸", [-2.0, -3.0, -4.0, 2.0, 3.0]),
    ("^IXIC", "The Nasdaq", "🇺🇸", [-2.0, -3.0, -5.0, 2.0, 3.0]),
    ("^VIX", "The VIX fear index", "🇺🇸", [30.0, 40.0]),
    ("^STI", "Singapore's STI", "🇸🇬", [-2.0, -3.0, 2.0, 3.0]),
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


def futures_open():
    now = datetime.now(ET)
    wd, h = now.weekday(), now.hour
    if wd == 5 or (wd == 4 and h >= 17) or (wd == 6 and h < 18):
        return False
    return True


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


BIG_TECH = [("NVDA", "Nvidia"), ("AAPL", "Apple"), ("MSFT", "Microsoft"), ("AMZN", "Amazon"),
            ("GOOGL", "Alphabet"), ("META", "Meta"), ("TSLA", "Tesla"), ("AVGO", "Broadcom")]
SINGLE_LEVELS = [-7.0, -12.0, 7.0, 12.0]   # one megacap stock on its own


def tech_moves(st, today):
    """Eye-catching sector posts: 'Tech stocks are crashing' when most of Big
    Tech falls together, or a single megacap swings 7%+. US hours only."""
    if session() != "open":
        return []
    moves = []
    for sym, name in BIG_TECH:
        try:
            price, pct, _ = quote(sym)
        except Exception as e:
            log("move check failed:", sym, e)
            continue
        if pct is not None:
            moves.append((sym, name, price, pct))
    done = set(st.get("events_done", []))
    posts = []
    for direction in (-1, 1):
        hit = sorted([m for m in moves if m[3] * direction >= 3], key=lambda m: -abs(m[3]))
        if len(hit) >= 4:
            avg = sum(m[3] for m in hit) / len(hit)
            level = "big" if abs(avg) >= 5 else "sharp"
            key = f"move:bigtech:{today}:{direction}:{level}"
            last = st.get("move_last", {}).get("bigtech")
            repeat = last and time.time() - last["ts"] < REPEAT_HOURS * 3600 and last["down"] == (direction < 0) \
                and not (level == "big" and last.get("level") == "sharp")
            if key not in done and not repeat:
                if direction < 0:
                    head = "🇺🇸 Tech stocks are crashing." if level == "big" else "🇺🇸 Tech stocks are falling sharply."
                else:
                    head = "🇺🇸 Tech stocks are soaring." if level == "big" else "🇺🇸 Tech stocks are surging."
                lines = "\n".join(f"${m[0]} {m[3]:+.1f}%" for m in hit[:6])
                posts.append((abs(avg) / 3 + 1, key, f"JUST IN: {head}\n\n{lines}",
                              {"sym": "bigtech", "price": 1.0, "down": direction < 0, "level": level}))
    for sym, name, price, pct in moves:
        lvl = None
        for l in SINGLE_LEVELS:
            if (l < 0 and pct <= l) or (l > 0 and pct >= l):
                if lvl is None or abs(l) > abs(lvl):
                    lvl = l
        if lvl is None:
            continue
        key = f"move:{sym}:{today}:{lvl}"
        if key in done or not is_new(st, sym, price, pct < 0, 5.0):
            continue
        big = abs(lvl) >= 12
        verb = ("crashes" if big else "plunges") if pct < 0 else ("skyrockets" if big else "soars")
        posts.append((abs(pct) / 7, key, f"JUST IN: 🇺🇸 {name} stock {verb} {pct:+.1f}% today.\n\n${sym} is at ${price:,.2f}.",
                      {"sym": sym, "price": price, "down": pct < 0}))
    return posts


BTC_STEP = 5.0  # percent
REPEAT_HOURS = 48


def is_new(st, sym, price, down, step):
    """Ken's rule: no repeat posts about the same move. Within 48h of our last
    alert on a symbol, a move the same way only posts again once the price has
    gone a further `step`% beyond the price we last reported (e.g. Bitcoin
    reported at $45k: $44.9k the next day stays quiet). A move the other way
    is new news (a rebound after a crash)."""
    last = st.get("move_last", {}).get(sym)
    if not last or time.time() - last["ts"] > REPEAT_HOURS * 3600 or last["down"] != down:
        return True
    change = (price / last["price"] - 1) * 100
    return change <= -step if down else change >= step


def btc_move(st):
    """Bitcoin trades 24/7, so daily levels would repeat every day. Instead:
    alert once when it is 5%+ off its price 24h ago, then again only after it
    moves a further 5% THE SAME WAY from the price at our last alert (bounces
    back don't post). After 48h with no alert the count starts fresh.
    Yahoo's Bitcoin price sometimes jumps for a minute, so a move must show
    on two checks in a row before it posts."""
    try:
        price, pct, _ = quote("BTC-USD")
    except Exception as e:
        log("move check failed: BTC-USD", e)
        return []
    if pct is None:
        return []
    if "BTC-USD" not in st.get("move_last", {}) and st.get("btc_last"):
        st.setdefault("move_last", {})["BTC-USD"] = dict(st["btc_last"], down=st["btc_last"].get("down", True))
    last = st.get("move_last", {}).get("BTC-USD") or {}
    if last and time.time() - last.get("ts", 0) < REPEAT_HOURS * 3600:
        down = last.get("down", True)
        change = (price / last["price"] - 1) * 100
        hit = change <= -BTC_STEP if down else change >= BTC_STEP
    else:
        down = pct < 0
        hit = abs(pct) >= BTC_STEP
    if not hit:
        st.pop("btc_pending", None)
        return []
    pend = st.get("btc_pending")
    if not pend or time.time() - pend.get("ts", 0) > 10 * 60 or pend.get("down") != down:
        st["btc_pending"] = {"ts": time.time(), "down": down}   # confirm on the next check
        log("Bitcoin move seen once, waiting for a second check:", f"{price:,.0f}", f"{pct:+.1f}%")
        return []
    big = abs(pct) >= 10
    verb = ("is crashing" if big else "drops sharply") if down else ("is surging" if big else "jumps")
    line = f"{'down' if pct < 0 else 'up'} {pct:+.1f}% in 24 hours" if (pct < 0) == down else "extending its move"
    text = f"JUST IN: 🪙 Bitcoin {verb}, {line}.\n\nIt's at ${price:,.0f}."
    return [(abs(pct) / BTC_STEP, f"move:BTC-USD:{int(time.time())}", text,
             {"sym": "BTC-USD", "price": price, "down": down})]


def due(st, today):
    posts = []
    sess = session()
    # Ken 2026-12-11: no automatic "stocks are dropping" posts. Big market falls
    # still post when there's a real headline (e.g. "$1 trillion wiped off").
    for sym, name, flag, levels in (WATCH if CONFIG_STOCK_MOVES else []):
        if sym.startswith("^") and sym not in ("^VIX", "^STI") and sess != "open":
            continue  # cash indexes only move during US trading hours
        if sym == "^VIX" and sess != "open":
            continue
        if sym.endswith("=F") and not futures_open():
            continue  # weekend: Friday's numbers would just repeat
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
        # futures trade 6 PM-5 PM ET: one alert per level per trading session,
        # so last night's drop doesn't post again after midnight
        day = (datetime.now(ET) + timedelta(hours=6)).date().isoformat() if sym.endswith("=F") else today
        key = f"move:{sym}:{day}:{hit}"
        if key in st.get("events_done", []):
            continue
        if sym == "^VIX":
            last = st.get("move_last", {}).get(sym)
            if last and time.time() - last["ts"] < REPEAT_HOURS * 3600 and last.get("level", 0) >= hit:
                continue  # already told readers fear is above this level
        elif not is_new(st, sym, price, pct < 0, min(abs(l) for l in levels if (l < 0) == (pct < 0))):
            continue  # same move we already posted (e.g. still down ~2% the next day)
        # rank: how far past its first alert level this move is
        size = price / levels[0] if sym == "^VIX" else abs(pct) / min(abs(l) for l in levels if (l < 0) == (pct < 0))
        posts.append((size, key, message(sym, name, flag, pct, price, hit),
                      {"sym": sym, "price": price, "down": pct < 0, "level": hit}))
    if CONFIG_STOCK_MOVES:
        posts += tech_moves(st, today)
    posts += btc_move(st)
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
        for _, _, text, _ in posts:
            print("---\n" + text)
        return
    if not posts:
        json.dump(st, open(STATE_FILE, "w"))
    if posts and not alerts.breaking_room(st):
        log("move seen but today's 2 breaking posts are used:", posts[0][1])
        posts = []
        json.dump(st, open(STATE_FILE, "w"))
    if posts:
        import newsbot
        # Only the biggest move per run, so a sell-off is one post, not five
        _, key, text, meta = posts[0]
        if newsbot.send(text):
            log("posted move:", key)
            alerts.use_breaking(st)
            # one post per check: the other moves seen now are marked done for today
            st.setdefault("events_done", []).extend(k for _, k, _, m in posts if m["sym"] != "BTC-USD")
            st.setdefault("move_last", {})[meta["sym"]] = dict(meta, ts=time.time())
            if meta["sym"] == "BTC-USD":
                st.pop("btc_pending", None)
                # news sites and the mirrored channel won't repeat it for 4 hours
                st.setdefault("topics", {})["bitcoin"] = time.time()
        st["events_done"] = st.get("events_done", [])[-300:]
        json.dump(st, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
