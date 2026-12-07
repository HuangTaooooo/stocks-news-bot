#!/usr/bin/env python3
"""Self-check run on every headline before it is posted.

1. Fresh: published within MAX_AGE_HOURS (when the feed gives a date).
2. Real source: the link points to the website the feed belongs to.
3. Numbers match: if a headline claims a big move ("crashes", "soars",
   "record low", ...) for Bitcoin, an index or an S&P 500 company, the live
   price must agree. Big claims that can't be checked are held back.
4. Telegram channels: a post must be backed by a mainstream headline in the
   same run, or by a price move the check above confirms.

Try it:  python3 verify.py "Bitcoin crashes to record low"
"""
import csv, io, json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
MAX_AGE_HOURS = 6
SP500_CSV = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

ASSETS = {  # words in a headline -> Yahoo Finance symbol
    "bitcoin": "BTC-USD", "btc": "BTC-USD", "ether": "ETH-USD", "ethereum": "ETH-USD",
    "s&p 500": "^GSPC", "s&p": "^GSPC", "nasdaq": "^IXIC", "dow": "^DJI",
    "dow jones": "^DJI", "russell 2000": "^RUT", "gold": "GC=F", "oil": "CL=F",
    "crude": "CL=F", "vix": "^VIX",
    "straits times index": "^STI", "sti": "^STI", "dbs": "D05.SI", "ocbc": "O39.SI", "uob": "U11.SI",
    "singtel": "Z74.SI", "keppel": "BN4.SI", "sembcorp": "U96.SI", "singapore airlines": "C6L.SI",
    "sats": "S58.SI", "capitaland integrated": "C38U.SI", "capitaland ascendas": "A17U.SI",
    "wilmar": "F34.SI", "genting singapore": "G13.SI", "city developments": "C09.SI", "sgx": "S68.SI",
}
CRYPTO = {"BTC-USD", "ETH-USD"}
# claim word -> (direction, needs a big move)
CLAIMS = {
    "crash": (-1, True), "crashes": (-1, True), "crashed": (-1, True), "plunge": (-1, True),
    "plunges": (-1, True), "plummets": (-1, True), "tumbles": (-1, True), "tanks": (-1, True),
    "sinks": (-1, True), "nosedives": (-1, True), "collapses": (-1, True), "sell-off": (-1, False),
    "falls": (-1, False), "drops": (-1, False), "slides": (-1, False), "slips": (-1, False),
    "declines": (-1, False), "dips": (-1, False), "lower": (-1, False),
    "soars": (1, True), "surges": (1, True), "skyrockets": (1, True), "rockets": (1, True),
    "jumps": (1, True), "spikes": (1, True), "rallies": (1, False), "rises": (1, False),
    "gains": (1, False), "climbs": (1, False), "higher": (1, False), "advances": (1, False),
}
LOW_WORDS = ("record low", "all-time low", "lowest", "52-week low", "multi-year low", "to its low")
HIGH_WORDS = ("record high", "all-time high", "highest", "52-week high", "new high")
STOP = set("the and for with from that this into over after amid says will have has are was "
           "were its their than more less what when why how new stock stocks shares market "
           "markets today week year report news update".split())

_price_cache, _names = {}, None


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return r.read().decode()


def company_names():
    """S&P 500 company names -> ticker, e.g. 'nvidia' -> NVDA."""
    global _names
    if _names is None:
        _names = {}
        try:
            for r in csv.DictReader(io.StringIO(get(SP500_CSV))):
                sym = r["Symbol"].replace(".", "-")
                name = re.sub(r"[,.]|\b(Inc|Corp|Corporation|Co|Company|plc|Ltd|Holdings|Group|"
                              r"Incorporated|Class [A-C])\b", "", r["Security"]).strip().lower()
                if len(name) >= 4:
                    _names[name] = sym
                _names["$" + sym.lower()] = sym
                _names["(" + sym.lower() + ")"] = sym
        except Exception as e:
            log("verify: company list unavailable:", e)
    return _names


def quote(sym):
    """Today's % change, price and 52-week range from Yahoo Finance."""
    if sym in _price_cache:
        return _price_cache[sym]
    q = None
    try:
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
               + urllib.parse.quote(sym) + "?range=5d&interval=1d")
        res = json.loads(get(url))["chart"]["result"][0]
        meta = res["meta"]
        price, prev = meta["regularMarketPrice"], meta.get("chartPreviousClose")
        closes = res["indicators"]["quote"][0]["close"]
        closes = [c for c in closes if c]
        if len(closes) >= 2:
            prev = closes[-2]
        q = {"price": price, "pct": (price / prev - 1) * 100 if prev else None,
             "low52": meta.get("fiftyTwoWeekLow"), "high52": meta.get("fiftyTwoWeekHigh"),
             "time": meta.get("regularMarketTime", 0), "tz": meta.get("exchangeTimezoneName", "UTC")}
    except Exception as e:
        log("verify: no price for", sym, e)
    _price_cache[sym] = q
    return q


def assets_in(title):
    t = " " + title.lower() + " "
    found = []
    for word, sym in ASSETS.items():
        if re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", t):
            found.append(sym)
    for name, sym in company_names().items():
        if name in t if name[0] in "$(" else re.search(r"\b" + re.escape(name) + r"\b", t):
            found.append(sym)
    return list(dict.fromkeys(found))


def claim_in(title):
    t = title.lower()
    for word, (direction, big) in CLAIMS.items():
        if re.search(r"\b" + re.escape(word) + r"\b", t):
            return word, direction, big
    if any(w in t for w in LOW_WORDS):
        return "low", -1, True
    if any(w in t for w in HIGH_WORDS):
        return "high", 1, True
    return None


def check_numbers(title):
    """(ok, reason, confirmed). confirmed=True when live prices back the claim."""
    claim = claim_in(title)
    if not claim:
        return True, "no price claim", False
    word, direction, big = claim
    syms = assets_in(title)
    if not syms:
        if big and re.search(r"\b(bitcoin|crypto|market|stocks)\b", title.lower()):
            return False, f'"{word}" claimed but nothing to check it against', False
        return True, "claim names no checkable asset", False
    sym = syms[0]
    if sym == "^IXIC" and re.search(r"nasdaq (inc|exchange|charged|fined|ceo|listing)|by (the )?nasdaq|penalty|listing rules", title, re.I):
        return ""  # about Nasdaq the company, not the index
    q = quote(sym)
    if not q or q["pct"] is None:
        return (not big), f"{sym}: price unavailable", False
    pct = q["pct"]
    need = (5 if sym in CRYPTO else 2) if big else 0
    t = title.lower()
    detail = f"{sym} {pct:+.2f}% today at {q['price']:,.2f}"
    if any(w in t for w in LOW_WORDS) and q.get("low52"):
        near = q["price"] <= q["low52"] * 1.05
        return near, detail + f", 52-week low {q['low52']:,.2f}" + ("" if near else " - not near its low"), near
    if any(w in t for w in HIGH_WORDS) and q.get("high52"):
        near = q["price"] >= q["high52"] * 0.95
        return near, detail + f", 52-week high {q['high52']:,.2f}" + ("" if near else " - not near its high"), near
    ok = pct * direction >= need
    return ok, detail + ("" if ok else f' - doesn\'t match "{word}"'), ok


def fresh(item):
    d = item.get("date")
    if not d:
        return True, "no date given"
    try:
        dt = parsedate_to_datetime(d) if "," in d or "GMT" in d else datetime.fromisoformat(d.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
        return age <= MAX_AGE_HOURS, f"{age:.1f}h old"
    except Exception:
        return True, "unreadable date"


def host(url):
    h = urllib.parse.urlparse(url).hostname or ""
    return h[4:] if h.startswith("www.") else h


def right_site(item, feed):
    if not item.get("link"):
        return True, "no link"
    if feed["url"].startswith("telegram:"):
        name = feed["url"].split(":", 1)[1].lstrip("@").lower()
        ok = item["link"].lower().startswith("https://t.me/" + name + "/")
        return ok, "telegram link"
    allowed = feed.get("domains") or [host(feed["url"]).split(".", 1)[-1]]
    h = host(item["link"])
    ok = any(h == d or h.endswith("." + d) for d in allowed)
    return ok, f"link goes to {h}"


def words(title):
    return {w for w in re.findall(r"[a-z0-9$&]{4,}", title.lower()) if w not in STOP}


def check(item, feed, mainstream_titles):
    """Returns (ok, reason, price_confirmed). Every reason is logged so you can see why."""
    for test in (fresh(item), right_site(item, feed)):
        if not test[0]:
            return False, test[1], False
    ok, why, confirmed = check_numbers(item["title"])
    if not ok:
        return False, why, False
    if feed["url"].startswith("telegram:") and not confirmed:
        mine = words(item["title"])
        backed = any(len(mine & words(t)) >= 3 for t in mainstream_titles)
        if not backed:
            return False, "telegram post not backed by any mainstream headline", False
    return True, why, confirmed


if __name__ == "__main__":
    title = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or "Bitcoin crashes to its low"
    item = {"title": title, "link": "", "date": ""}
    ok, why, _ = check_numbers(title)
    print(f'{"PASS - would post" if ok else "HELD - would not post"}: "{title}"\n  reason: {why}')
    try:
        import gifs
        if gifs.KEY:
            print("  GIF:", gifs.pick(title) or "none (no strong mood, or GIPHY returned nothing)")
        else:
            print("  GIF: GIPHY_API_KEY not set")
    except Exception as e:
        print("  GIF check failed:", e)


NAMES = {"^STI": "The STI", "D05.SI": "DBS", "O39.SI": "OCBC", "U11.SI": "UOB", "Z74.SI": "Singtel",
         "BN4.SI": "Keppel", "U96.SI": "Sembcorp", "C6L.SI": "SIA", "S58.SI": "SATS", "C38U.SI": "CICT",
         "A17U.SI": "CapitaLand Ascendas REIT", "F34.SI": "Wilmar", "G13.SI": "Genting Singapore",
         "C09.SI": "CDL", "S68.SI": "SGX",
         "BTC-USD": "Bitcoin", "ETH-USD": "Ethereum", "^GSPC": "The S&P 500", "^IXIC": "The Nasdaq",
         "^DJI": "The Dow", "^RUT": "The Russell 2000", "GC=F": "Gold", "CL=F": "Oil", "^VIX": "The VIX"}


def context_line(title):
    """Live-price sentence for the main asset in a headline, or ''."""
    syms = assets_in(title)
    if not syms:
        return ""
    sym = syms[0]
    if sym == "^IXIC" and re.search(r"nasdaq (inc|exchange|charged|fined|ceo|listing)|by (the )?nasdaq|penalty|listing rules", title, re.I):
        return ""  # about Nasdaq the company, not the index
    q = quote(sym)
    if not q or q.get("pct") is None:
        return ""
    name = NAMES.get(sym, "$" + sym)
    move = "up" if q["pct"] >= 0 else "down"
    cur = "S$" if sym.endswith(".SI") else "" if sym.startswith("^") else "$"
    price = f"{cur}{q['price']:,.2f}" if q["price"] < 100000 else f"{cur}{q['price']:,.0f}"
    # Only say "today" if that market traded today (its local date). Otherwise
    # name the day of the last close, so Friday's move isn't called today's.
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(q.get("tz") or "UTC")
        last = datetime.fromtimestamp(q.get("time") or 0, tz)
        live = last.date() == datetime.now(tz).date() or sym in ("BTC-USD", "ETH-USD")
    except Exception:
        live, last = False, None
    if live:
        line = f"{name} is {move} {q['pct']:+.1f}% today at {price}"
    elif last:
        line = f"{name} closed {move} {q['pct']:+.1f}% on {last.strftime('%A')} at {price}"
    else:
        return ""
    if q.get("low52") and q["price"] <= q["low52"] * 1.02:
        line += ", near its lowest level in a year"
    elif q.get("high52") and q["price"] >= q["high52"] * 0.98:
        line += ", near its highest level in a year"
    return line + "."
