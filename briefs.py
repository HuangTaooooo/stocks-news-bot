#!/usr/bin/env python3
"""Scheduled briefs for @SteadyinvestorSG (all times Singapore time).

Weekdays: 8:00 AM Morning Brief, 12:30 PM SG Midday, 5:30 PM SG Close,
US Open 15 minutes after the bell (9:45 AM New York time, so 10:45 PM SGT in
US winter and 9:45 PM SGT in US summer: the switch is automatic).
Saturday 9:00 AM Weekly Wrap.

Each brief: bold headline with flag, 3-6 one-line bullets, one "Why it
matters" line, source links. Figures come only from the data fetched here,
and the AI's wording is rejected if it adds any number not in that data or
uses advice words (buy/sell/hold/target price...). If the AI or a source
fails, a shorter brief is built from the data alone.

  python3 briefs.py --if-due              # used by the news loop
  python3 briefs.py --preview morning     # print one brief, never posts
  python3 briefs.py --preview all
"""
import html, json, os, re, sys, time, traceback, urllib.parse, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import notify

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
SG = ZoneInfo("Asia/Singapore")
ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
DISCLAIMER = "General information only, not financial advice."

# STI stocks (review after each quarterly STI review: Mar, Jun, Sep, Dec)
STI = {
    "D05.SI": "DBS", "O39.SI": "OCBC", "U11.SI": "UOB", "Z74.SI": "Singtel", "C6L.SI": "SIA",
    "S68.SI": "SGX", "BN4.SI": "Keppel", "U96.SI": "Sembcorp", "S63.SI": "ST Engineering",
    "C38U.SI": "CapitaLand Integrated Commercial Trust", "A17U.SI": "CapitaLand Ascendas REIT",
    "9CI.SI": "CapitaLand Investment", "N2IU.SI": "Mapletree Pan Asia Commercial Trust",
    "M44U.SI": "Mapletree Logistics Trust", "ME8U.SI": "Mapletree Industrial Trust",
    "AJBU.SI": "Keppel DC REIT", "J69U.SI": "Frasers Centrepoint Trust", "BUOU.SI": "Frasers Logistics & Commercial Trust",
    "F34.SI": "Wilmar", "G13.SI": "Genting Singapore", "Y92.SI": "Thai Beverage", "V03.SI": "Venture",
    "5E2.SI": "Seatrium", "C09.SI": "City Developments", "U14.SI": "UOL", "BS6.SI": "Yangzijiang Shipbuilding",
    "S58.SI": "SATS", "J36.SI": "Jardine Matheson", "H78.SI": "Hongkong Land", "D01.SI": "DFI Retail",
}

GN = "https://news.google.com/rss/search?hl=en-SG&gl=SG&ceid=SG:en&q="
SOURCES = {
    "sg": [("Business Times", "https://www.businesstimes.com.sg/rss/top-stories"),
           ("CNA", "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=69"),
           ("The Edge Singapore", GN + urllib.parse.quote("when:1d site:theedgesingapore.com")),
           ("MAS", GN + urllib.parse.quote("when:3d site:mas.gov.sg")),
           ("CPF Board", GN + urllib.parse.quote("when:3d site:cpf.gov.sg")),
           ("SGX filings", GN + urllib.parse.quote("when:1d (SGX filing OR \"SGX announcement\" OR \"in a bourse filing\")"))],
    "us": [("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
           ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
           ("Reuters", GN + urllib.parse.quote("when:1d site:reuters.com markets")),
           ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPC&region=US&lang=en-US"),
           ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
           ("BEA", "https://apps.bea.gov/rss/rss.xml"),
           ("SEC", "https://www.sec.gov/news/pressreleases.rss")],
    "tbill": [("T-bills & SSB", GN + urllib.parse.quote("when:7d (\"T-bill\" OR \"Singapore Savings Bond\" OR \"SSB\") Singapore"))],
}
OFFICIAL = {"MAS", "CPF Board", "Federal Reserve", "BEA", "SEC"}


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


# ---------------- data ----------------
def get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def quote(sym, rng="5d"):
    """Last price, previous close, % change and the time of the price (SGT)."""
    res = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym)
                         + f"?range={rng}&interval=1d"))["chart"]["result"][0]
    meta = res["meta"]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c]
    price = meta["regularMarketPrice"]
    prev = closes[-2] if len(closes) >= 2 else meta.get("chartPreviousClose")
    if closes and abs(closes[-1] - price) / price > 0.0001 and meta.get("regularMarketTime", 0) > res["timestamp"][-1] + 86400:
        prev = closes[-1]
    t = datetime.fromtimestamp(meta.get("regularMarketTime", time.time()), SG)
    return {"sym": sym, "price": price, "prev": prev, "pct": (price / prev - 1) * 100 if prev else None,
            "time": t, "first": closes[0] if closes else None}


def safe_quote(sym, rng="5d"):
    try:
        return quote(sym, rng)
    except Exception as e:
        log("price failed:", sym, e)
        return None


def week_change(sym):
    q = safe_quote(sym, "1mo")
    if not q:
        return None
    res = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym)
                         + "?range=1mo&interval=1d"))["chart"]["result"][0]
    pts = [(datetime.fromtimestamp(t, SG).date(), c) for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c]
    last_day = pts[-1][0]
    start = last_day - timedelta(days=last_day.weekday())  # Monday of that week
    before = [c for d, c in pts if d < start]
    if not before:
        return None
    q["week_pct"] = (pts[-1][1] / before[-1] - 1) * 100
    return q


CLICKBAIT = (r"^(why|how|what|is|are|can|will|should)\b|\?|here'?s (why|what)|should you|no-brainer|"
             r"do this now|what to (know|watch|expect)|\bpodcast\b|\bvideo\b|\bopinion\b|millionaire|retire|passive income")


def headlines(group, hours=18, limit=12):
    import newsbot, alerts
    out = []
    cutoff = time.time() - hours * 3600
    for name, url in SOURCES[group]:
        try:
            items = newsbot.fetch_feed(url)
        except Exception as e:
            log("source failed:", name, e)
            continue
        for it in items[:25]:
            ts = parse_date(it.get("date", ""))
            if ts and ts < cutoff:
                continue
            title, src = it["title"], name
            m = re.search(r"\s+-\s+([^-]{3,40})$", title) if url.startswith(GN) else None
            if m:  # Google News: name the real publisher, not our search
                title, src = title[:m.start()].strip(), m.group(1).strip()
            if url.startswith(GN):
                import releases
                if not releases.REPUTABLE.search(src):
                    continue  # only well-known outlets and official sources
            link = it.get("link", "")
            if re.search(r"fool\.com|motley|seekingalpha|zacks|investorplace|benzinga|247wallst|insidermonkey", link + title, re.I):
                continue  # opinion / stock-picking sites
            if re.search(CLICKBAIT, title, re.I) or alerts.is_advice(title) or re.search(r"\bfutures?\b", title, re.I):
                continue
            if group == "sg" and src not in ("Monetary Authority of Singapore", "MAS", "CPF Board") and not alerts.in_focus(title):
                continue  # regional stories with no Singapore or US angle
            out.append({"source": src, "title": title, "link": link, "ts": ts or time.time()})
    seen, uniq = [], []
    for h in sorted(out, key=lambda h: -h["ts"]):
        if not any(alerts.same_story(h["title"], s) for s in seen):
            seen.append(h["title"]); uniq.append(h)
    return uniq[:limit * 3]


def parse_date(s):
    from email.utils import parsedate_to_datetime
    for f in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            return f(s.replace("Z", "+00:00") if f is datetime.fromisoformat else s).timestamp()
        except Exception:
            pass
    return None


def us_movers(n=3, min_cap=5e10):
    import heatmap
    try:
        stocks = [s for s in heatmap.load() if s["cap"] >= min_cap]
    except Exception as e:
        log("US movers failed:", e)
        return []
    # The Nasdaq screener can serve the previous day's % changes (11 Dec 2026 it
    # showed MU +11.1%, Wednesday's move, after MU fell 4% on Thursday). So every
    # big company's move is re-read from Yahoo's live quote; the screener is only
    # used for the list of companies and their size.
    from concurrent.futures import ThreadPoolExecutor
    import verify
    with ThreadPoolExecutor(16) as ex:
        quotes = list(ex.map(lambda s: verify.quote(s["sym"].replace(".", "-")), stocks))
    fresh = []
    for s, q in zip(stocks, quotes):
        if q and q.get("pct") is not None:
            fresh.append(dict(s, pct=round(q["pct"], 2)))
    if len(fresh) < len(stocks) * 0.8:
        log("US movers: too few live quotes, leaving movers out")
        return []
    return sorted(fresh, key=lambda s: -abs(s["pct"]))[:n]


def sti_movers(n=3):
    rows = []
    for sym, name in STI.items():
        q = safe_quote(sym)
        if q and q["pct"] is not None:
            rows.append(dict(q, name=name))
    rows.sort(key=lambda r: -r["pct"])
    return rows[:n], [r for r in rows[::-1] if r["pct"] < 0][:n], rows


def reason_for(names, heads):
    """A headline that mentions the company, as its 'why'."""
    for h in heads:
        t = h["title"].lower()
        if any(re.search(r"\b" + re.escape(n.lower()) + r"\b", t) for n in names if n):
            return h
    return None


def us_names(sym):
    import verify
    names = [n for n, s in verify.company_names().items() if s == sym and n[0] not in "$("]
    return names + [sym]


def events_text(start, end):
    import events
    out = []
    for d, hhmm, kind, label in events.events_between(start.isoformat(), end.isoformat()):
        out.append(f"{label}: {events.sg_time(d, hhmm)} SGT")
    day = start
    while day <= end:
        if day.weekday() < 5:
            for cap, sym, name, when in events.big_earnings(day.isoformat())[:4]:
                if when == "after the close":  # ~4 PM New York = early next morning in Singapore
                    sgt = f"{(day + timedelta(days=1)).strftime('%a %d %b')}, early morning SGT"
                elif when == "before the open":
                    sgt = f"{day.strftime('%a %d %b')}, evening SGT"
                else:
                    sgt = f"{day.strftime('%a %d %b')}, US date"
                out.append(f"🇺🇸 ${sym} earnings ({sgt})")
        day += timedelta(days=1)
    return out


# ---------------- writing ----------------
ADVICE = re.compile(r"\b(buy|sell|hold|accumulate|undervalued|overvalued|strong buy|outperform|underperform|"
                    r"overweight|underweight|target price|price target|bullish on|bearish on|should (buy|sell|invest)|"
                    r"opportunity|cheap|bargain|we (think|expect|recommend)|will (rise|fall|rally|drop))\b", re.I)

PROMPTS = {
 "common": """You write one post for a Telegram channel read by retail investors who follow the US stock market.
Use ONLY the facts in DATA. Never add a number, price, percentage, date, name or reason that is not in DATA.
Never mention futures (stock index, oil, gold or any futures).
Plain English a beginner understands, our own words (never copy a headline word for word).
Facts only: NEVER use buy, sell, hold, accumulate, target price, undervalued, outperform, or any advice,
forecast or signal. If DATA quotes analysts, say who said what ("Analysts at X raised their target"), never that a stock is a buy.
Reply with JSON only: {"headline": "...", "bullets": ["...", ...], "why": "..."}
- headline: max 8 words, no emoji (the flag is added for you).
- bullets: return an empty list [] (the index lines are added for you).
- Say "flat" for a change that rounds to 0.0%. Write % as "%".
- why: ONE short sentence (max 15 words) on why it matters to an investor in US stocks. Only use facts from DATA.""",
 "morning": "POST TYPE: 8 AM Morning Brief. Cover the overnight US close (S&P 500, Nasdaq, Dow), the 3 biggest US movers and why (only if DATA has a reason) and today's key US events.",
 "midday": "POST TYPE: 12:30 PM SG Midday. Cover the STI at midday, notable SG company news, and any REIT, bank or T-bill/SSB news.",
 "sgclose": "POST TYPE: 5:30 PM SG Close. Cover the STI close, the top 3 gainers and losers with reasons (only if DATA has one), and the SG headlines that matter.",
 "usopen": "POST TYPE: US Open, 15 minutes after the bell. Cover the opening move of the S&P 500, Nasdaq and Dow, the biggest early movers, and any US data released today.",
 "weekly": "POST TYPE: Saturday Weekly Wrap. Cover the week for the S&P 500, Nasdaq and Dow (weekly % in DATA), the week's biggest stories, then next week's key dates. Max 5 bullets.",
}


def numbers(s):
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+(?:\.\d+)?", s.replace(",", ""))}


def ai_write(kind, data_text):
    """Gemini wording, checked: no new numbers, no advice words. None if unusable."""
    import plain
    if not plain.TOKEN:
        return None
    body_msgs = [{"role": "system", "content": PROMPTS["common"] + "\n" + PROMPTS[kind]},
                 {"role": "user", "content": "DATA:\n" + data_text}]
    for model in plain.MODELS:
        req = urllib.request.Request(plain.URL, data=json.dumps({
            "model": model, "temperature": 0.2, "max_tokens": 3000, "reasoning_effort": "low",
            "messages": body_msgs}).encode(), headers={"Authorization": f"Bearer {plain.TOKEN}",
                                                       "Content-Type": "application/json"})
        res = None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    out = json.load(r)["choices"][0]["message"]["content"]
                res = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
                break
            except Exception as e:
                log("AI write failed:", model, str(e)[:120])
                time.sleep(5 * (attempt + 1))
        if res:
            break
    else:
        return None
    allowed = numbers(data_text)
    bullets = []
    for b in res.get("bullets", [])[:5]:
        b = b.strip().lstrip("•-* ").strip()
        if not b:
            continue
        if not numbers(b) <= allowed:
            log("dropped bullet (number not in data):", b)
            continue
        if ADVICE.search(b):
            log("dropped bullet (advice words):", b)
            continue
        bullets.append(b)
    why = (res.get("why") or "").strip()
    if why and (not numbers(why) <= allowed or ADVICE.search(why)):
        why = ""
    head = (res.get("headline") or "").strip()
    if not head or not numbers(head) <= allowed or ADVICE.search(head):
        return None

    return head, bullets, why


def pct(x):
    return f"{x:+.1f}%"


SHORT = {"CapitaLand Integrated Commercial Trust": "CICT", "CapitaLand Ascendas REIT": "CLAR",
         "CapitaLand Investment": "CapitaLand Inv", "Mapletree Pan Asia Commercial Trust": "Mapletree PanAsia",
         "Mapletree Logistics Trust": "Mapletree Logistics", "Mapletree Industrial Trust": "Mapletree Industrial",
         "Frasers Centrepoint Trust": "Frasers Centrepoint", "Frasers Logistics & Commercial Trust": "Frasers L&C Trust",
         "Yangzijiang Shipbuilding": "Yangzijiang", "Hongkong Land": "HK Land", "Genting Singapore": "Genting SG"}


LABELS = {"weekahead": "📅 WEEK AHEAD", "morning": "☀️ MORNING BRIEF (US close recap)", "midday": "🕛 SG MIDDAY",
          "sgclose": "🔔 SG MARKET CLOSE", "usopen": "🇺🇸 US MARKET OPEN", "weekly": "📅 WEEKLY WRAP"}


def render(flag, head, bullets, why, sources, asof, disclaimer=False, movers=None, label=""):
    """Ken's layout: headline, index block, movers one per line (green
    gainers first, then red losers), lightbulb line."""
    e = lambda s: html.escape(s, quote=False)
    lines = ([f"<b>{e(label)}</b>"] if label else []) + [f"<b>{flag} {e(head)}</b>", ""]
    for b in bullets[:5]:
        m = re.match(r"(.+?) ([+-]\d+\.\d%) (to .+|this week)$", b)
        if b.startswith("Next week: "):
            lines += ["", "📅 <b>Next week</b>"] + [e(x.strip().replace("🇺🇸 ", "").replace("🇸🇬 ", "")) for x in b[11:].split(";")]
            continue
        lines.append(f"📊 <b>{e(m.group(1))}</b>  {m.group(2)}  ({e(m.group(3).replace('to ', ''))})" if m else f"📊 {e(b)}")
    if movers:
        ups = sorted([m for m in movers if m[1] >= 0], key=lambda m: -m[1])
        downs = sorted([m for m in movers if m[1] < 0], key=lambda m: m[1])
        lines.append("")
        for name, p in ups + downs:
            lines.append(f"{'🟢' if p >= 0 else '🔴'} {e(SHORT.get(name, name))}  {p:+.1f}%")
    if why:
        lines += ["", f"💡 {e(why)}"]
    links = []
    for name, link in sources:
        if link and name not in [n for n, _ in links]:
            links.append((name, link))
    if disclaimer:
        lines += ["", e(DISCLAIMER)]
    return "\n".join(lines)


RELEASED = []  # key events that came out since the last brief (filled by releases.py)


def add_released(facts, bullets, sources, us_only=None):
    """Key events (Ken's list) released since the last brief go first."""
    try:
        st = json.load(open(STATE_FILE))
    except Exception:
        return
    for r in st.get("released", []):
        if r.get("briefed"):
            continue
        if us_only is not None and r["label"].startswith("🇺🇸") != us_only:
            continue
        if r["label"].startswith("🇸🇬"):
            continue  # US-only channel
        facts.insert(0, f"KEY EVENT just released, cover it first. {r['label']}: {r['title']} ({r['source']})")
        bullets.insert(0, f"{r['label'][2:].strip()}: {r['title']}")
        sources.insert(0, (r["source"], r["link"]))
        RELEASED.append(r["title"])


def mark_briefed(st):
    for r in st.get("released", []):
        if r["title"] in RELEASED:
            r["briefed"] = True


def compose(kind, flag, facts, fallback_head, fallback_bullets, sources, asof, disclaimer=False):
    add_released(facts, fallback_bullets, sources,
                 us_only={"usopen": True, "midday": False, "sgclose": False}.get(kind))
    data_text = "\n".join(facts)
    w = ai_write(kind, data_text)
    # Ken: index lines only, no movers or headline bullets
    bullets = INDEX_LINES.pop(kind, [])
    movers = []
    if kind != "weekly":  # Ken: index block, then movers one per line
        for b in fallback_bullets:
            if re.match(r"(Big movers|Early movers|Movers|Top gainers|Top losers): ", b):
                for item in b.split(": ", 1)[1].split(", "):
                    m = re.match(r"(.+) ([+-]\d+\.\d)%$", item.strip())
                    if m and m.group(1) not in [x[0] for x in movers]:
                        movers.append((m.group(1), float(m.group(2))))
        if kind == "sgclose":  # top 2 gainers and top 2 losers
            movers = sorted([m for m in movers if m[1] >= 0], key=lambda m: -m[1])[:2] + \
                     sorted([m for m in movers if m[1] < 0], key=lambda m: m[1])[:2]
        movers = movers[:4]
    if w:
        head, _, why = w
    else:
        head, why = fallback_head, ""
    return render(flag, head, bullets, why, sources, asof, disclaimer, movers=movers, label=LABELS.get(kind, ""))


# ---------------- the briefs ----------------
INDEXES = [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^DJI", "Dow")]


INDEX_LINES = {}


def tick(name, q, fmt="{:,.0f}"):
    if not q or q.get("pct") is None:
        return None
    return f"{name} {pct(q['pct'])} to {fmt.format(q['price'])}"


def idx_lines(qs):
    return [f"{name} {pct(q['pct'])} to {q['price']:,.0f}" for (sym, name), q in qs if q and q["pct"] is not None]


def mover_lines(movers, heads, srcs, money="$"):
    facts, bullets = [], []
    for m in movers:
        name = m.get("name") or m["sym"]
        r = reason_for(us_names(m["sym"]) if money == "$" else [name, name.split()[0]], heads)
        f = f"{name} ({m['sym'].replace('.SI', '')}) {pct(m['pct'])}"
        if r:
            f += f". Related headline ({r['source']}): {r['title']}"
            srcs.append((r["source"], r["link"]))
        facts.append(f)
        bullets.append(f"{'$' + name if money == '$' and name == m['sym'] else name} {pct(m['pct'])}")
    return facts, bullets


def morning():
    now = datetime.now(SG)
    qs = [((s, n), safe_quote(s)) for s, n in INDEXES]
    fut = None  # Ken 2026-12-10: no futures in the channel
    sti = fx = None  # US-only channel
    heads = headlines("us", 14)
    srcs = []
    facts = ["US close (overnight): " + "; ".join(idx_lines(qs))]
    bullets = ["US close: " + ", ".join(idx_lines(qs))] if idx_lines(qs) else []
    movers = us_movers()
    mf, mb = mover_lines([dict(m, name=m["sym"]) for m in movers], heads, srcs)
    if mf:
        facts.append("Biggest US movers (large companies): " + " | ".join(mf))
        bullets.append("Big movers: " + ", ".join(mb))
    if fut and fut["pct"] is not None:
        facts.append(f"S&P 500 futures now {pct(fut['pct'])}")
    if sti and sti["pct"] is not None:
        facts.append(f"STI last close {sti['price']:,.2f} ({pct(sti['pct'])})")
        bullets.append(f"STI last close {sti['price']:,.2f} ({pct(sti['pct'])}), S&P futures {pct(fut['pct'])}" if fut else
                       f"STI last close {sti['price']:,.2f} ({pct(sti['pct'])})")
    if fx:
        facts.append(f"USD/SGD {fx['price']:.4f} ({pct(fx['pct'])} vs previous close; a higher number means a stronger US dollar)")
        bullets.append(f"USD/SGD at {fx['price']:.4f}")
    ev = events_text(now.astimezone(ET).date(), now.astimezone(ET).date() + timedelta(days=1))
    if ev:
        facts.append("Today's key events: " + "; ".join(ev))
        bullets.append("Today: " + "; ".join(ev[:3]))
    for h in heads[:8]:
        facts.append(f"Headline ({h['source']}): {h['title']}")
    srcs += [(h["source"], h["link"]) for h in heads[:3]]
    asof = f"As of {now.strftime('%-I:%M %p')} SGT"
    INDEX_LINES["morning"] = [l for l in idx_lines(qs) if l]
    return compose("morning", "🇺🇸", facts, "Morning Brief", bullets[:4], srcs, asof)


def sg_post(kind):
    now = datetime.now(SG)
    sti = safe_quote("^STI")
    heads = headlines("sg", 8 if kind == "midday" else 10)
    tb = headlines("tbill", 72, 3)
    srcs, facts, bullets = [], [], []
    label = "midday" if kind == "midday" else "close"
    if sti and sti["pct"] is not None:
        facts.append(f"STI at {label}: {sti['price']:,.2f} ({pct(sti['pct'])})")
        bullets.append(f"STI {sti['price']:,.2f} ({pct(sti['pct'])}) at {label}")
    up, down, _ = sti_movers()
    if kind == "sgclose":
        for title, group in (("Top gainers", up), ("Top losers", down)):
            mf, mb = mover_lines(group, heads, srcs, money="S$")
            if mf:
                facts.append(f"{title} in the STI: " + " | ".join(mf))
                bullets.append(f"{title}: " + ", ".join(mb))
    else:
        mf, mb = mover_lines((up[:2] + down[:2]), heads, srcs, money="S$")
        if mb:
            bullets.append("Movers: " + ", ".join(mb))
        if mf:
            facts.append("Notable STI moves so far: " + " | ".join(mf))
    banks = [s for s in ("D05.SI", "O39.SI", "U11.SI")]
    bq = [(STI[s], safe_quote(s)) for s in banks]
    bl = [f"{n} {pct(q['pct'])}" for n, q in bq if q and q["pct"] is not None]
    if bl:
        facts.append("Banks: " + ", ".join(bl))
        if kind == "midday":
            bullets.append("Banks: " + ", ".join(bl))
    for h in heads[:10] + tb:
        facts.append(f"Headline ({h['source']}): {h['title']}")
    for h in (heads[:3] + tb[:1]):
        srcs.append((h["source"], h["link"]))
        if len(bullets) < 5:
            bullets.append(h["title"])
    asof = f"As of {now.strftime('%-I:%M %p')} SGT"
    head = "SG Midday" if kind == "midday" else "SG Close"
    INDEX_LINES[kind] = [l for l in [tick("STI", sti, "{:,.2f}")] if l]
    return compose(kind, "🇸🇬", facts, head, bullets[:4], srcs, asof)


def usopen():
    now = datetime.now(SG)
    qs = [((s, n), safe_quote(s, "5d")) for s, n in INDEXES]
    heads = headlines("us", 10)
    srcs, facts = [], ["US market 15 minutes after the open: " + "; ".join(idx_lines(qs))]
    bullets = ["Opening move: " + ", ".join(idx_lines(qs))] if idx_lines(qs) else []
    movers = us_movers()
    mf, mb = mover_lines([dict(m, name=m["sym"]) for m in movers], heads, srcs)
    if mf:
        facts.append("Biggest early movers (large companies): " + " | ".join(mf))
        bullets.append("Early movers: " + ", ".join(mb))
    today_et = now.astimezone(ET).date()
    ev = [e for e in events_text(today_et, today_et) if "earnings" not in e]
    if ev:
        facts.append("US data scheduled today: " + "; ".join(ev))
    for h in heads[:10]:
        facts.append(f"Headline ({h['source']}): {h['title']}")
    srcs += [(h["source"], h["link"]) for h in heads[:3]]
    for h in heads[:2]:
        bullets.append(h["title"])
    asof = f"As of {now.strftime('%-I:%M %p')} SGT"
    INDEX_LINES["usopen"] = idx_lines(qs)
    return compose("usopen", "🇺🇸", facts, "US Open", bullets[:4], srcs, asof)


def weekly():
    now = datetime.now(SG)
    facts, bullets, srcs = [], [], []
    for sym, name in [("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^DJI", "Dow")]:
        q = week_change(sym)
        if q:
            facts.append(f"{name} this week: {pct(q['week_pct'])} to {q['price']:,.2f}")
            bullets.append(f"{name} {pct(q['week_pct'])} this week")
    fx = None  # US-only channel
    if fx:
        facts.append(f"USD/SGD this week: {pct(fx['week_pct'])} to {fx['price']:.4f}")
    heads = headlines("us", 120)
    for h in heads[:12]:
        facts.append(f"This week's headline ({h['source']}): {h['title']}")
    srcs += [(h["source"], h["link"]) for h in heads[:3]]
    nxt = now.date() + timedelta(days=(7 - now.weekday()) % 7 or 7)  # next Monday
    ev = events_text(nxt, nxt + timedelta(days=4))
    tb = []  # US-only channel
    for h in tb:
        facts.append(f"T-bill/SSB headline ({h['source']}): {h['title']}")
    if ev:
        facts.append("Next week's calendar: " + "; ".join(ev))
        bullets.append("Next week: " + "; ".join(ev[:4]))
    asof = "As of Friday's close. Times SGT"
    INDEX_LINES["weekly"] = [b for b in bullets if "this week" in b] + [b for b in bullets if b.startswith("Next week")][:1]
    return compose("weekly", "🇺🇸", facts, "Weekly Wrap", bullets[:4], srcs, asof, disclaimer=True)


def week_ahead():
    """Monday 8 AM (Ken 2026-12-14): a Friday close recap is stale after the
    weekend, so Monday gets this week's key dates instead. No futures."""
    now = datetime.now(SG)
    mon = now.astimezone(ET).date()
    mon = mon + timedelta(days=(7 - mon.weekday()) % 7) if mon.weekday() > 4 else mon - timedelta(days=mon.weekday())
    ev = events_text(mon, mon + timedelta(days=4))
    e = lambda s: html.escape(s, quote=False)
    lines = ["<b>📅 WEEK AHEAD</b>", "<b>🇺🇸 Key US dates this week</b>", ""]
    if ev:
        lines += [e(x.replace("🇺🇸 ", "")) for x in ev[:8]]
    else:
        lines.append("A quiet week: no big US data releases or Big Tech earnings scheduled.")
    lines += ["", "💡 Times are Singapore time. Recap of last week is in Saturday's Weekly Wrap."]
    return "\n".join(lines)


def last_us_session_recent(hours=24):
    """True if the US market traded in the last `hours` (so an 8 AM recap is fresh)."""
    q = safe_quote("^GSPC", "1d")
    return bool(q) and time.time() - q["time"].timestamp() < hours * 3600


BUILD = {"weekahead": week_ahead, "morning": morning, "midday": lambda: sg_post("midday"), "sgclose": lambda: sg_post("sgclose"),
         "usopen": usopen, "weekly": weekly}


# ---------------- schedule ----------------
def schedule(day_sg):
    """(kind, SGT datetime) for a Singapore date."""
    d = day_sg
    at = lambda h, m: datetime(d.year, d.month, d.day, h, m, tzinfo=SG)
    out = []
    if d.weekday() < 5:
        out += [("weekahead" if d.weekday() == 0 else "morning", at(8, 0))]  # Monday: week ahead  # Ken 2026-12-12: US-only channel (SG Midday/Close dropped)
    if d.weekday() == 5:
        out.append(("weekly", at(9, 0)))
    # US open: 9:45 AM New York on a US weekday, shown in SGT (DST handled by zoneinfo)
    for back in (0, 1):
        us_day = d - timedelta(days=back)
        t = datetime(us_day.year, us_day.month, us_day.day, 9, 45, tzinfo=ET).astimezone(SG)
        if t.date() == d and us_day.weekday() < 5:
            out.append(("usopen", t))
    return out


def us_market_open_today():
    q = safe_quote("^GSPC", "1d")
    return bool(q) and time.time() - q["time"].timestamp() < 3600


def due(st, now=None):
    now = now or datetime.now(SG)
    done = set(st.get("briefs_done", []))
    out = []
    for kind, t in schedule(now.date()):
        key = f"{kind}:{t.date().isoformat()}"
        if t <= now < t + timedelta(minutes=45) and key not in done:
            out.append((kind, key))
    return out


def main():
    if "--preview" in sys.argv:
        which = sys.argv[sys.argv.index("--preview") + 1] if len(sys.argv) > sys.argv.index("--preview") + 1 else "all"
        for k in (BUILD if which == "all" else [which]):
            print(f"\n===== {k} =====")
            try:
                print(BUILD[k]())
            except Exception:
                traceback.print_exc()
        today = datetime.now(SG).date()
        print("\nSchedule this week (SGT):")
        for i in range(7):
            for kind, t in schedule(today + timedelta(days=i)):
                print(" ", t.strftime("%a %d %b %-I:%M %p"), kind)
        return
    if "--now" in sys.argv:  # re-send one brief by hand (e.g. Ken deleted it by mistake)
        kind = sys.argv[sys.argv.index("--now") + 1]
        import newsbot
        text = BUILD[kind]()
        ok = newsbot.telegram("sendMessage", {"chat_id": newsbot.CHANNEL, "text": text, "parse_mode": "HTML",
                                              "disable_web_page_preview": "true"})
        log("re-sent brief:" if ok else "re-send FAILED:", kind)
        print(text)
        sys.exit(0 if ok else 1)
    try:
        st = json.load(open(STATE_FILE))
    except Exception:
        st = {}
    for kind, key in due(st):
        if kind == "morning" and not last_us_session_recent(24):
            log("no US session in the last 24h (holiday), skipping close recap", key)
            st.setdefault("briefs_done", []).append(key)
            continue
        if kind == "usopen" and not us_market_open_today():
            log("US market closed today (holiday), skipping", key)
            st.setdefault("briefs_done", []).append(key)
            continue
        try:
            text = BUILD[kind]()
            import newsbot
            ok = newsbot.telegram("sendMessage", {"chat_id": newsbot.CHANNEL, "text": text, "parse_mode": "HTML",
                                                  "disable_web_page_preview": "true"})
            if not ok:
                raise RuntimeError("Telegram refused the post")
            log("posted brief:", key)
            mark_briefed(st)
            st.setdefault("briefs_done", []).append(key)
        except Exception as e:
            err = traceback.format_exc()
            log("BRIEF FAILED:", key, e)
            fails = st.setdefault("brief_fails", {})
            fails[key] = fails.get(key, 0) + 1
            if fails[key] >= 3:  # give up after 3 tries (6 minutes) and tell Ken
                st["briefs_done"].append(key) if "briefs_done" in st else st.setdefault("briefs_done", [key])
                notify.alert(f"Scheduled post failed: {key}", f"The {kind} brief could not be posted.\n\n```\n{err[-1500:]}\n```")
    st["briefs_done"] = st.get("briefs_done", [])[-60:]
    st["brief_fails"] = dict(list(st.get("brief_fails", {}).items())[-20:])
    json.dump(st, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
