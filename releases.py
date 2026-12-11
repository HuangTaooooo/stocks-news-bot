#!/usr/bin/env python3
"""Posts Ken's key events when they come out (list saved in project memory).

How a release is spotted: on the release day (or any day, for events with no
published calendar), the bot searches news for a headline from a reputable
outlet that matches the event, published after the release time.

Tier 1 (Fed decision, MAS policy, Magnificent 7 earnings, DBS/OCBC/UOB
results) post straight away as Breaking, inside the 2-a-day cap. If the cap
is used up, or the event is Tier 2 (PCE, PPI, GDP, Fed minutes, SG CPI,
SG GDP, SG unemployment, T-bill/SSB results, REIT results), it goes into the
next scheduled brief instead. CPI and the jobs report are posted by
events.py with the official BLS numbers.

  python3 releases.py            # in the news loop
  python3 releases.py --preview  # show what it would find today, never posts
"""
import json, os, re, sys, time, urllib.parse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import alerts, events

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
ET, SG = ZoneInfo("America/New_York"), ZoneInfo("Asia/Singapore")
GN = "https://news.google.com/rss/search?hl=en-SG&gl=SG&ceid=SG:en&q="
PREVIEW = "--preview" in sys.argv

REPUTABLE = re.compile(r"reuters|bloomberg|cnbc|business times|straits times|\bcna\b|channel ?news ?asia|edge singapore|"
                       r"marketwatch|yahoo|associated press|ap news|financial times|wall street journal|wsj|barron|"
                       r"nikkei|monetary authority|mas\.gov|mti|singstat|ministry of manpower|federal reserve|"
                       r"bureau of economic|investing\.com|fox business|cnn", re.I)
NOT_RESULT = re.compile(r"\bahead of\b|preview|\bexpect|\bcould\b|\bmay\b|\bwill\b|\bwhat to\b|\bhow to\b|\?|"
                        r"\bwatch\b|\bpredict|\bforecast|\bweek ahead\b|\bset to\b|\bpoised\b|\bopinion\b", re.I)

# kind: (tier, search, headline pattern, calendar kind or None, lockout days for news-only kinds)
WATCH = {
    "fomc":         (1, "Fed interest rates decision Powell", r"\bfed\b.*\b(cuts?|holds?|keeps?|leaves?|raises?|hikes?|lowers?|pauses?)\b|rates? (unchanged|steady)", "fomc", 0),
    "fomc_minutes": (2, "Fed minutes", r"\bminutes\b", "fomc_minutes", 0),
    "pce":          (2, "PCE inflation", r"\bpce\b|personal consumption expenditures|personal income", "pce", 0),
    "ppi":          (2, "producer prices PPI", r"producer prices?|\bppi\b|wholesale (prices|inflation)", "ppi", 0),
    "gdp":          (2, "US GDP economy", r"\bgdp\b|economy (grew|expanded|shrank|contracted)", "gdp", 0),
    "mas_mps":      (1, "MAS monetary policy statement Singapore dollar", r"\bmas\b.*\b(policy|eases?|easing|tighten|unchanged|keeps?|holds?|leaves?)\b|singapore.*monetary policy", None, 60),
    "sg_cpi":       (2, "Singapore core inflation", r"singapore.*(inflation|consumer prices)|core inflation", None, 20),
    "sg_gdp":       (2, "Singapore GDP economy grew", r"singapore.*(\bgdp\b|economy (grew|expanded|shrank|contracted)|growth (forecast|estimate))", None, 25),
    "sg_unemp":     (2, "Singapore unemployment rate", r"singapore.*(unemployment|jobless|retrenchment)", None, 45),
    "tbill":        (2, "Singapore T-bill cut-off yield", r"t-bills?.*(cut-off|yield)|(cut-off|yield).*t-bills?", None, 10),
    "ssb":          (2, "Singapore Savings Bond SSB", r"(\bssb\b|savings bonds?).*(%|rate|yield|interest|allot|oversubscribed)", None, 20),
    "sg_banks":     (2, "DBS OCBC UOB results profit", r"\b(dbs|ocbc|uob)\b.*\b(profit|earnings|results|net income)\b", None, 45),
    "reits":        (2, "REIT DPU results Singapore", r"\b(reit|trust)\b.*\b(dpu|distribution per unit)\b", None, 1),
}
MAG7 = {"NVDA": "Nvidia", "AAPL": "Apple", "MSFT": "Microsoft", "AMZN": "Amazon",
        "GOOGL": "Alphabet|Google", "META": "Meta", "TSLA": "Tesla"}
EARN = r"\b(earnings|results|revenue|profit|quarterly|beats?|miss(es)?|sales|guidance|forecast)\b"


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def search(q, hours=12):
    import newsbot
    try:
        items = newsbot.fetch_feed(GN + urllib.parse.quote(f"when:1d {q}"))
    except Exception as e:
        log("release search failed:", q, e)
        return []
    out = []
    for it in items:
        m = re.search(r"\s+-\s+([^-]{2,50})$", it["title"])
        title, src = (it["title"][:m.start()].strip(), m.group(1).strip()) if m else (it["title"], "")
        ts = it.get("date") and parse(it["date"])
        if not ts or time.time() - ts > hours * 3600:
            continue
        out.append({"title": title, "source": src, "link": it.get("link", ""), "ts": ts})
    return sorted(out, key=lambda h: h["ts"])


def parse(s):
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(s).timestamp()
    except Exception:
        return None


def find(query, pattern, after_ts, name_pat=None):
    for h in search(query):
        t = h["title"]
        if h["ts"] < after_ts or not REPUTABLE.search(h["source"]):
            continue
        if not re.search(pattern, t, re.I) or NOT_RESULT.search(t) or alerts.is_advice(t):
            continue
        if name_pat and not re.search(name_pat, t, re.I):
            continue
        return h
    return None


def todays_calendar(now):
    """{kind: (release time as timestamp, label)} for releases due by now (ET dates today and yesterday)."""
    out = {}
    d0 = (now.astimezone(ET) - timedelta(days=1)).date().isoformat()
    for d, hhmm, kind, label in events.events_between(d0, now.astimezone(ET).date().isoformat()):
        h, m = map(int, hhmm.split(":"))
        t = datetime.fromisoformat(d).replace(hour=h, minute=m, tzinfo=ET)
        if t <= now < t + timedelta(hours=14):
            out[kind] = (t.timestamp(), label, d)
    return out


def found_today(st, now):
    """List of (key, tier, label, headline) newly found."""
    hits = []
    done = set(st.get("rel_done", []))
    lock = st.setdefault("rel_lock", {})
    cal = todays_calendar(now)
    for kind, (tier, q, pat, calkind, lockdays) in WATCH.items():
        if calkind:
            if calkind not in cal:
                continue
            ts, label, d = cal[calkind]
            key = f"rel:{kind}:{d}"
            if key in done:
                continue
            h = find(q, pat, ts - 600)
        else:
            if time.time() - lock.get(kind, 0) < lockdays * 86400 and kind not in ("sg_banks", "reits"):
                continue
            label = {"mas_mps": "🇸🇬 MAS monetary policy", "sg_cpi": "🇸🇬 Singapore inflation",
                     "sg_gdp": "🇸🇬 Singapore GDP", "sg_unemp": "🇸🇬 Singapore unemployment",
                     "tbill": "🇸🇬 T-bill results", "ssb": "🇸🇬 Singapore Savings Bond",
                     "sg_banks": "🇸🇬 Bank results", "reits": "🇸🇬 REIT results"}[kind]
            h = find(q, pat, time.time() - 6 * 3600)
            if not h:
                continue
            if kind == "sg_banks":  # one per bank per results season
                bank = re.search(r"\b(dbs|ocbc|uob)\b", h["title"], re.I).group(1).upper()
                if time.time() - lock.get("bank:" + bank, 0) < lockdays * 86400:
                    continue
                kind_key = "bank:" + bank
            else:
                kind_key = kind
            key = f"rel:{kind_key}:" + "-".join(sorted(alerts.words(h["title"])))[:80]
            if key in done:
                continue
            hits.append((key, tier, label, h, kind_key))
            continue
        if h:
            hits.append((key, tier, label, h, None))
    # Magnificent 7 earnings: only on days Nasdaq's calendar lists them (today or yesterday, ET)
    for back in (0, 1):
        day = (now.astimezone(ET) - timedelta(days=back)).date()
        if day.weekday() > 4:
            continue
        for cap, sym, name, when in events.big_earnings(day.isoformat()):
            if sym not in MAG7:
                continue
            key = f"rel:earn:{sym}:{day.isoformat()}"
            if key in done:
                continue
            h = find(f"{MAG7[sym].split('|')[0]} earnings results", EARN, time.time() - 14 * 3600, MAG7[sym])
            if h:
                hits.append((key, 2, f"🇺🇸 ${sym} earnings", h, None))  # Ken 2026-12-11: earnings go in the recap
    return hits


def main():
    try:
        st = json.load(open(STATE_FILE))
    except Exception:
        st = {}
    now = datetime.now(SG)
    if PREVIEW:
        st = {}
        print("Calendar releases due now:", todays_calendar(now) or "none")
    hits = found_today(st, now)
    for key, tier, label, h, lock_key in hits:
        line = f"{label}: {h['title']} ({h['source']})"
        if PREVIEW:
            print(("BREAKING " if tier == 1 else "NEXT BRIEF ") + line)
            continue
        st.setdefault("rel_done", []).append(key)
        if lock_key:
            st.setdefault("rel_lock", {})[lock_key] = time.time()
        posted = False
        if tier == 1 and alerts.breaking_room(st):
            import newsbot, plain
            ok, text, how = plain.judge(alerts.clean(h["title"]))
            if ok and newsbot.send(alerts.format_alert(text), source=(h["source"], h["link"])):
                alerts.use_breaking(st)
                log("posted release (breaking):", key, text)
                posted = True
        if not posted:
            st.setdefault("released", []).append({"label": label, "title": h["title"], "source": h["source"],
                                                  "link": h["link"], "ts": time.time()})
            log("release queued for next brief:", line)
    if not PREVIEW:
        st["rel_done"] = st.get("rel_done", [])[-200:]
        st["released"] = [r for r in st.get("released", []) if time.time() - r["ts"] < 36 * 3600][-20:]
        json.dump(st, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
