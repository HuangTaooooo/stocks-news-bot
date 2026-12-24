#!/usr/bin/env python3
"""Stock news -> Telegram channel.

Checks RSS/Atom feeds every POLL_SECONDS and posts new items to the channel.
Standard library only. Settings come from config.json next to this file;
the bot token comes from the TELEGRAM_BOT_TOKEN environment variable.
Run with --once for a single check (GitHub Actions), or with no flag to loop.
"""
import csv, html, io, json, os, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import alerts, charts, gifs, plain, verify
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = json.load(open(os.path.join(HERE, "config.json")))
SEEN_FILE = os.path.join(HERE, "seen.json")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHANNEL = CONFIG["channel"]
POLL = int(CONFIG.get("poll_seconds", 60))
KEYWORDS = [k.lower() for k in CONFIG.get("keywords", [])]
MAX_POSTS = int(CONFIG.get("max_posts_per_run", 2))
DAILY_LIMIT = int(CONFIG.get("daily_limit", 12))
MIRROR_MAX = int(CONFIG.get("mirror_max_per_run", 6))
BREAKING_MIN = int(CONFIG.get("breaking_min_score", 6))
ATTENTION_MIN = float(CONFIG.get("attention_min", 8))  # Ken 2026-12-14: only news that grabs attention
STATE_FILE = os.path.join(HERE, "state.json")
SP500_CSV = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
UA = {"User-Agent": "Mozilla/5.0 (newsbot)"}


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


class Seen(dict):
    """Ordered set: the 30,000 cap drops the OLDEST entries. A plain set dropped
    random ones, including the "feed:" markers that say a source is known."""
    def add(self, k):
        self.pop(k, None); self[k] = None


def load_seen():
    try:
        return Seen.fromkeys(json.load(open(SEEN_FILE)))
    except Exception:
        return None  # first run


def save_seen(seen):
    tmp = SEEN_FILE + ".tmp"
    keep = list(seen)
    marks = [k for k in keep if k.startswith("feed:")]
    keep = [k for k in keep if not k.startswith("feed:")][-(30000 - len(marks)):] + marks
    json.dump(keep, open(tmp, "w"))
    os.replace(tmp, SEEN_FILE)


def text(el, *names):
    for n in names:
        found = el.find(n)
        if found is not None:
            if found.text and found.text.strip():
                return found.text.strip()
            if found.get("href"):
                return found.get("href")
    return ""


MEDIA = "{http://search.yahoo.com/mrss/}"


def image_of(it):
    """The article's picture, if the feed gives one."""
    for tag in (MEDIA + "content", MEDIA + "thumbnail", "enclosure"):
        for el in it.iter(tag):
            url = el.get("url", "")
            kind = el.get("type", "") or el.get("medium", "")
            if url.startswith("http") and (not kind or "image" in kind):
                return url
    return ""


def fetch_telegram(name):
    """Latest posts from a public Telegram channel's web preview (t.me/s/NAME)."""
    req = urllib.request.Request(f"https://t.me/s/{name}", headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        page = r.read().decode("utf-8", "replace")
    out = []
    for block in page.split('class="tgme_widget_message_wrap')[1:]:
        m = re.search(r'data-post="([^"]+)"', block)
        t = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', block, re.S)
        if not m or not t:
            continue
        raw = re.sub(r"<br\s*/?>", "\n", t.group(1))
        full = html.unescape(re.sub(r"<[^>]+>", "", raw)).strip()
        body = re.sub(r"\s+", " ", full)
        first = re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”’)]))\s|\n", body)[0]
        title = first if len(first) <= 200 else first[:197] + "..."
        d = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        if title:
            out.append({"id": "tg:" + m.group(1), "title": title,
                        "link": "https://t.me/" + m.group(1),
                        "date": d.group(1) if d else "", "full": full})
    return out


def fetch_feed(url):
    if url.startswith("telegram:"):
        return fetch_telegram(url.split(":", 1)[1].lstrip("@"))
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    atom = "{http://www.w3.org/2005/Atom}"
    items = root.findall(".//item") or root.findall(f".//{atom}entry")
    out = []
    for it in items:
        title = text(it, "title", f"{atom}title")
        link = text(it, "link", f"{atom}link")
        guid = text(it, "guid", f"{atom}id") or link or title
        date = text(it, "pubDate", f"{atom}published", f"{atom}updated")
        if title:
            out.append({"id": guid, "title": html.unescape(title), "link": link,
                        "image": image_of(it), "date": date})
    return out


def load_symbols(tf):
    """Current S&P 500 list from the web, falling back to the saved copy."""
    path = os.path.join(HERE, tf.get("symbols_file", "sp500.txt"))
    try:
        req = urllib.request.Request(SP500_CSV, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r:
            rows = csv.DictReader(io.StringIO(r.read().decode()))
            syms = [row["Symbol"].replace(".", "-") for row in rows]
        if len(syms) > 400:
            return syms
    except Exception as e:
        log("S&P 500 list download failed, using saved copy:", e)
    return [l.strip() for l in open(path) if l.strip()]


def all_feeds():
    feeds = list(CONFIG.get("feeds", []))
    tf = CONFIG.get("ticker_feed")
    if tf:
        syms = load_symbols(tf)
        n = int(tf.get("batch", 20))
        for i in range(0, len(syms), n):
            chunk = ",".join(syms[i:i + n])
            feeds.append({"name": tf["name"], "url": tf["url"].replace("{symbols}", chunk), "tmpl": tf["url"],
                          "domains": tf.get("domains", [])})
    return feeds


def norm(title):
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def wanted(item):
    if not KEYWORDS:
        return True
    t = item["title"].lower()
    return any(k in t for k in KEYWORDS)


def telegram(method, params):
    data = urllib.parse.urlencode(params).encode()
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, data=data, timeout=30) as r:
                return json.load(r).get("ok", False)
        except urllib.error.HTTPError as e:
            body = json.loads(e.read() or b"{}")
            wait = body.get("parameters", {}).get("retry_after")
            if e.code == 429 and wait:
                time.sleep(wait + 1)
                continue
            log("Telegram error", method, e.code, body.get("description"))
            return False
        except Exception as e:
            log("Telegram error", method, e)
            return False
    return False


def send_photo(path, caption, extra_html="", raw_html=False):
    boundary = "----newsbot" + str(int(time.time() * 1000))
    cap = caption if raw_html else alerts.to_html(caption) + extra_html
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in (("chat_id", CHANNEL), ("caption", cap), ("parse_mode", "HTML"))]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="chart.png"\r\n'
                 f'Content-Type: image/png\r\n\r\n'.encode() + open(path, "rb").read() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.load(r)
        if res.get("ok"):  # keep the id so a bad post can be deleted by the bot
            log("sent message_id", res["result"]["message_id"])
        return res.get("ok", False)
    except Exception as e:
        log("Telegram error sendPhoto", e)
        return False


def send(text, media=True, source=None, gif=True, person=""):
    """Post a short alert. Strong-mood news gets a matching reaction GIF; news
    about a stock, Bitcoin or an index gets our own 30-day price chart;
    otherwise text only. Never a link."""
    text = alerts.with_mood(text)
    link_html = ""
    if False and source and source[1]:  # Ken 2026-12-11: no "Source:" credit lines
        link_html = f'\n\nSource: <a href="{html.escape(source[1])}">{html.escape(source[0])}</a>'
    if gif and not (person or known_person(text)) and len(text) <= 1000:
        gif = gifs.pick(text)  # strong-mood alerts get a matching reaction GIF
        if gif and telegram("sendAnimation", {"chat_id": CHANNEL, "animation": gif,
                                              "caption": alerts.to_html(text) + link_html, "parse_mode": "HTML"}):
            return True
    # Ken 2026-12-24: a picture on every message. Our own drawing that shows at
    # a glance if the news is good or bad (pictures.pick), else text.
    if len(text) <= 1000:
        try:
            import pictures
            label = "HEADS-UP" if text.startswith(("⏰", "📅")) else "JUST IN:"
            who = person or known_person(text)  # Ken 2026-12-24: person stories = photo + line
            photo = person_photo(who) if who else ""
            path = pictures.pick(alerts.clean(text), alerts.mood(text) or "🟡🟡🟡", photo, label=label,
                                 tickers=re.findall(r"\$([A-Z]{1,5})\b", text))
            if path and send_photo(path, text, link_html):
                return True
        except Exception as e:
            log("picture failed, sending text:", e)
    return telegram("sendMessage", {"chat_id": CHANNEL, "text": alerts.to_html(text) + link_html, "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"})


def recent24(state):
    """Headlines and post texts from the last 24 hours (plus the older short list)."""
    now = time.time()
    return [t for ts, t in state.get("posted", []) if now - ts < 86400] + state.get("recent", [])


def remember(state, *texts):
    now = time.time()
    keep = [p for p in state.get("posted", []) if now - p[0] < 86400]
    state["posted"] = (keep + [[now, t] for t in texts if t])[-300:]


def is_repeat(state, title, extra=(), ask_ai=False):
    """Same story already posted in the last 24h, from any outlet?"""
    sure, maybe = alerts.dup_candidates(title, recent24(state) + list(extra))
    if sure:
        return True
    if ask_ai and maybe:
        return plain.same_story_ai(alerts.clean(title), maybe) is True
    return False


PEOPLE = {k: v for k, v in CONFIG.get("people", {}).items() if not k.startswith("_")}


def known_person(text):
    """A person from config "people" (confirmed official profiles) named in the text."""
    low = (text or "").lower()
    for name, p in PEOPLE.items():
        if any(re.search(r"\b" + re.escape(a) + r"\b", low) for a in p.get("aliases", [name.lower()])):
            return name
    return ""


def profile_photo(name):
    """Profile picture from a person's confirmed official page (config "people"),
    e.g. TOGI's own YouTube channel. '' if none."""
    p = PEOPLE.get(name)
    if not p:
        return ""
    try:
        bua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                             "Chrome/130.0 Safari/537.36", "Accept-Language": "en-US,en;q=0.9"}
        req = urllib.request.Request(p["profile"], headers=bua)
        page = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
        img = html.unescape(re.search(r'<meta property="og:image" content="([^"]+)"', page).group(1))
        data = urllib.request.urlopen(urllib.request.Request(img, headers=bua), timeout=20).read()
        path = os.path.join(HERE, "person.jpg")
        open(path, "wb").write(data)
        return path
    except Exception as e:
        log("no profile photo for", name, e)
        return ""


def person_photo(name):
    """Download a real photo of a well-known person (Wikipedia lead image, or a
    confirmed official profile picture from config "people"); returns a local
    file path or ''. Telegram can't fetch Wikimedia URLs itself."""
    if name in PEOPLE:
        return profile_photo(name)
    if not name or len(name.split()) < 2:
        return ""
    ua = {"User-Agent": "SteadyInvestorNewsBot/1.0 (https://github.com/HuangTaooooo/stocks-news-bot)"}
    try:
        url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(name.replace(" ", "_"))
        with urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=20) as r:
            d = json.load(r)
        if d.get("type") != "standard":
            return ""
        src = (d.get("originalimage") or d.get("thumbnail") or {}).get("source", "")
        if not src or src.lower().endswith(".svg"):
            return ""
        with urllib.request.urlopen(urllib.request.Request(src, headers=ua), timeout=30) as r:
            data = r.read()
        if len(data) > 9_000_000:  # Telegram photo limit 10 MB: use the small version
            src = (d.get("thumbnail") or {}).get("source", "")
            with urllib.request.urlopen(urllib.request.Request(src, headers=ua), timeout=30) as r:
                data = r.read()
        path = os.path.join(HERE, "person.jpg")
        open(path, "wb").write(data)
        return path
    except Exception as e:
        log("no photo for", name, e)
        return ""


def send_brief(kind, html_text):
    """Briefs with a picture too (Ken 2026-12-24 "all messages"): the live S&P 500
    heat map for market recaps, a calendar card for the week ahead. Falls back
    to text if the picture fails or the brief is too long for a caption."""
    if len(html_text) <= 1000:
        try:
            import heatmap, pictures
            path = os.path.join(HERE, "brief.png")
            if kind == "weekahead":
                pictures.mood_card("Key US dates and big earnings this week", "🟡🟡🟡", path, label="WEEK AHEAD")
            else:
                stocks = heatmap.live(heatmap.load())
                path = heatmap.draw_logos(stocks, path) if len(stocks) >= 400 else ""
            if path and send_photo(path, html_text, raw_html=True):
                return True
        except Exception as e:
            log("brief picture failed, sending text:", e)
    return telegram("sendMessage", {"chat_id": CHANNEL, "text": html_text, "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"})


def send_meme(body):
    """Ken 2026-12-14: memes in our own words, no label, with a real picture
    of the person it's about (else a reaction GIF, else text)."""
    text, person = plain.rephrase(alerts.format_meme(body))
    if not text:
        log("skipped meme (could not make it bite-size):", body[:100])
        return ""
    caption = html.escape(text, quote=False)
    photo = person_photo(person)
    if "--dry" in sys.argv:
        print("meme:", text, "| person:", person, "| photo:", photo and os.path.getsize(photo))
        m = alerts.mood(text); print("mood:", m)
        if photo and m in ("🔴🔴🔴", "🟢🟢🟢"):
            charts.mood_collage(photo, m == "🔴🔴🔴", "-80%", os.path.join(HERE, "meme.png")); print("collage ok")
            import base64
            from PIL import Image
            im = Image.open(os.path.join(HERE, "meme.png")).convert("RGB"); im.thumbnail((800, 400))
            im.save(os.path.join(HERE, "small.jpg"), quality=70)
            print("IMGB64:" + base64.b64encode(open(os.path.join(HERE, "small.jpg"), "rb").read()).decode())
        return text
    m = alerts.mood(text)
    if photo and m in ("🔴🔴🔴", "🟢🟢🟢"):  # show good/bad at a glance (Ken)
        pm = re.search(r"[+-]?\d+(?:\.\d+)?%", text)
        label = pm.group(0) if pm else ("CRASH" if m == "🔴🔴🔴" else "UP")
        if label[0].isdigit():
            label = ("-" if m == "🔴🔴🔴" else "+") + label
        try:
            photo = charts.mood_collage(photo, m == "🔴🔴🔴", label, os.path.join(HERE, "meme.png"))
        except Exception as e:
            log("collage failed, using the photo alone:", e)
    if photo and send_photo(photo, text):
        log("meme posted with photo of", person)
        return text
    gif = gifs.pick(text)
    if gif and telegram("sendAnimation", {"chat_id": CHANNEL, "animation": gif, "caption": caption, "parse_mode": "HTML"}):
        return text
    return text if telegram("sendMessage", {"chat_id": CHANNEL, "text": caption, "parse_mode": "HTML"}) else ""


def load_state():
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))  # Singapore day
    try:
        st = json.load(open(STATE_FILE))
    except Exception:
        st = {}
    if st.get("day") != today:
        st = {**st, "day": today, "count": 0, "recent": st.get("recent", [])[-40:]}  # keep other keys
    return st


def safe_fetch(feed):
    try:
        try:
            return feed, fetch_feed(feed["url"])
        except Exception:
            time.sleep(2)  # one retry for brief server errors
            return feed, fetch_feed(feed["url"])
    except Exception as e:
        log("feed failed:", feed["name"], feed["url"][:90], e)
        return feed, []


def run_once(seen, first_run, preview=False):
    feeds = all_feeds()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(safe_fetch, feeds))
    log(f"read {sum(1 for _, i in results if i)}/{len(feeds)} feeds")
    new, mirror = [], []
    for feed, items in results:
        marker = "feed:" + feed["url"]
        fresh = marker not in seen  # a newly added source: record, don't post
        if items and not preview:
            seen.add(marker)
        for item in items:
            key = "t:" + norm(item["title"])  # same story from several feeds
            if feed.get("mirror"):
                key = item["id"]  # mirrored channel: by post id only, so a repeated
                # line like "Happy Friday, everyone." still goes out each week (Ken 2026-12-18)
            if not preview:
                if item["id"] in seen or key in seen:
                    continue
                seen.add(item["id"]); seen.add(key)
                if first_run or fresh:
                    continue
            if feed.get("mirror"):
                mirror.append((item, feed))
            elif wanted(item):
                new.append((item, feed))
    mainstream = [it["title"] for f, items in results
                  if not f["url"].startswith("telegram:") for it in items]

    # 1. importance first (cheap), 2. self-check only the ones worth posting
    picks = []
    for item, feed in new:
        if not alerts.in_focus(item["title"], sp500_hit="{symbols}" in feed.get("tmpl", "")):
            continue  # not US or Singapore market news
        sc = alerts.score(item["title"])
        if sc < alerts.MIN_SCORE - 2:       # can't reach the bar even with a price bonus
            continue
        ok, why, confirmed = verify.check(item, feed, mainstream)
        sc = alerts.score(item["title"], confirmed)
        if not ok:
            log("HELD:", item["title"][:110], "|", why)
        elif sc >= alerts.MIN_SCORE:
            picks.append((sc, item, feed))
    picks.sort(key=lambda p: -p[0])

    state = load_state()
    chosen = []
    now = time.time()
    recent_topics = {t for t, ts in state.get("topics", {}).items() if now - ts < 4 * 3600}
    for sc, item, feed in picks:
        if alerts.is_minor_company(item["title"], "{symbols}" in feed.get("tmpl", "")):
            continue  # Ken 2026-12-11: no posts about random/smaller stocks
        if alerts.is_earnings(item["title"]):
            continue  # Ken 2026-12-11: earnings go in the market recaps, not separate posts
        if is_repeat(state, item["title"], [c[1]["title"] for c in chosen]):
            continue
        tp = alerts.topic(item["title"])
        if tp and (tp in recent_topics or tp in {alerts.topic(c[1]["title"]) for c in chosen}):
            continue  # one alert per subject every 4 hours
        chosen.append((sc, item, feed))
    # Mirrored channels: every new post is rewritten as our own alert, after the
    # same freshness and price self-check (no importance score, no topic limit).
    mirror_out = []
    # Ken 2026-12-24: "post every post daytradingIG sends out". No topic, size,
    # earnings, repeat, number, rumour or advice filters here: every new post goes
    # out in our own short words. Only posts older than MAX_AGE_HOURS are held
    # (the channel's page sometimes re-shows week-old posts).
    for item, feed in sorted(mirror, key=lambda p: p[0].get("date", "")):
        body = item.get("full") or item["title"]
        ok, why = verify.fresh(item)
        if not ok:
            log("HELD (mirror, old post):", item["title"][:110], "|", why)
            continue
        hello = alerts.greeting(item["title"]) or alerts.greeting(body)
        if hello:  # "Happy Friday, everyone." -> our own live heat map + greeting
            mirror_out.append(("\x00GREET" + hello, item))
            continue
        # Satire / jokes (e.g. "inverse Cramer"): posted as a meme with a picture
        joke = alerts.looks_satire(body) or plain.is_satire(body) is True
        if joke and alerts.format_meme(body):
            log("meme:", item["title"][:100])
            mirror_out.append(("\x00MEME" + body, item))
            continue
        new, who = plain.rephrase(body)  # our own words, never a copy (Ken)
        if not new:  # too long to shorten: cut the first sentence down instead of skipping
            new = plain.cut_short(alerts.clean(item["title"]))
        item["person"] = who
        mirror_out.append((alerts.format_mirror(new), item))
    if preview:
        print(f"\n{len(mirror_out)} mirrored posts would go out:\n")
        for text, _ in mirror_out[:10]:
            if text.startswith("\x00GREET"):
                print("[live S&P 500 heat map]", text[6:], "\n")
                continue
            print(("[meme] " + plain.rephrase(text[5:])[0]) if text.startswith("\x00MEME") else text, "\n")
    else:
        for text, item in mirror_out[:MIRROR_MAX]:
            if text.startswith("\x00GREET"):
                import heatmap  # Ken 2026-12-18: greeting posts always carry the heat map
                hello = text[6:]
                text = hello if heatmap.manual(hello, False) else (hello if send(hello) else "")
            elif text.startswith("\x00MEME"):
                body = text[5:]
                text = send_meme(body)
                if not text:  # meme picture failed: still post it as text
                    short = plain.rephrase(body)[0] or plain.cut_short(alerts.clean(body))
                    text = short if short and send(short) else ""
            elif not send(text, person=item.get("person", "")):
                text = ""
            if not text:
                log("FAILED to post (mirror):", item["title"][:120])
            if text:
                log("posted (mirror):", text[:120])
                state["recent"] = (state["recent"] + [item["title"]])[-40:]
                remember(state, item["title"], text)
                if alerts.topic(item["title"]) == "bitcoin":
                    state.setdefault("topics", {})["bitcoin"] = time.time()
            time.sleep(3)
    if preview:
        print(f"\n{len(chosen)} alerts would qualify right now (top 15, best first):\n")
        for sc, item, feed in chosen[:6]:
            ok, plain_text, how = plain.judge(alerts.clean(item["title"]))
            if not ok:
                print(f"[score {sc}, {feed['name']}] SKIPPED ({how}): {item['title']}\n")
                continue
            text = alerts.with_context(alerts.format_alert(plain_text), verify.context_line(plain_text))
            print(f"[score {sc}, {feed['name']}, {how}]\n{alerts.with_mood(text)}\n")
        return
    # Breaking alerts share a 2-a-day budget with market-move and data posts
    # (Ken's spec); only the strongest stories qualify.
    chosen = [c for c in chosen if c[0] >= BREAKING_MIN and not alerts.is_advice(c[1]["title"])]
    room = max(0, min(MAX_POSTS, DAILY_LIMIT - state["count"], alerts.breaking_room(state)))
    if len(chosen) > room:
        log(f"{len(chosen)} alerts qualify, posting {room} (limits: {MAX_POSTS}/run, {DAILY_LIMIT}/day)")
    posted = 0
    for sc, item, feed in chosen[:room + 3]:   # a few spares in case some are too niche
        if posted >= room:
            break
        # plain-English check: skip confusing/niche headlines, rewrite the rest simply
        ok, plain_text, how = plain.judge(alerts.clean(item["title"]))
        if not ok:
            log("SKIPPED (not plain/clear):", item["title"][:110], "|", how)
            continue
        # the price line must be about what the post says, so it's read from the
        # rewritten text (a stray word like "gold" in the original can't sneak in)
        att = plain.attention(plain_text)
        if (att if att is not None else (8 if sc >= 8 else 0)) < ATTENTION_MIN:
            log(f"SKIPPED (not attention-grabbing, {att}):", item["title"][:110])
            continue
        if is_repeat(state, item["title"], ask_ai=True) or is_repeat(state, plain_text, ask_ai=False):
            log("SKIPPED (same story already posted in 24h):", item["title"][:110])
            continue
        text = alerts.with_context(alerts.format_alert(plain_text), verify.context_line(plain_text))
        if send(text, source=(feed["name"], item.get("link", ""))):
            alerts.use_breaking(state)
            posted += 1
            log("posted:", text)
            state["count"] += 1
            state["recent"] = (state["recent"] + [item["title"]])[-40:]
            remember(state, item["title"], plain_text)
            if alerts.topic(item["title"]):
                state.setdefault("topics", {})[alerts.topic(item["title"])] = time.time()
        time.sleep(3)
    json.dump(state, open(STATE_FILE, "w"))
    save_seen(seen)


def main():
    if "--preview" in sys.argv:  # show what would post; never posts
        run_once(set(), False, preview=True)
        return
    if not TOKEN:
        sys.exit("Set TELEGRAM_BOT_TOKEN first.")
    if "--alert" in sys.argv:  # one hand-written alert, posted only if the self-check passes
        text = sys.argv[sys.argv.index("--alert") + 1]
        ok, why, _ = verify.check_numbers(alerts.clean(text))
        log("self-check:", "PASS" if ok else "HELD", "|", why)
        if not ok:
            sys.exit("Not posted: the self-check didn't confirm it.")
        if "--dry" in sys.argv:  # preview the picture, never posts
            import pictures, base64
            from PIL import Image
            t = alerts.with_mood(text)
            print("CAPTION:", t, "| GIF:", ("none (--no-gif)" if "--no-gif" in sys.argv else gifs.pick(t) or "none"))
            who = known_person(t)
            print("PERSON:", who or "none")
            path = pictures.pick(alerts.clean(t), alerts.mood(t) or "🟡🟡🟡", person_photo(who) if who else "",
                                 tickers=re.findall(r"\$([A-Z]{1,5})\b", t))
            im = Image.open(path).convert("RGB"); im.thumbnail((900, 900)); im.save("prev.jpg", quality=75)
            print("IMGB64:" + base64.b64encode(open("prev.jpg", "rb").read()).decode())
            sys.exit(0)
        sys.exit(0 if send(text, gif="--no-gif" not in sys.argv) else 1)
    if "--meme" in sys.argv:  # one hand-picked meme, re-worded, with a photo of the person
        sys.exit(0 if send_meme(sys.argv[sys.argv.index("--meme") + 1]) else 1)
    if "--test" in sys.argv:
        sys.exit(0 if send("Test post: news bot is connected ✅") else 1)
    seen = load_seen()
    first = seen is None
    seen = seen if seen is not None else Seen()
    if first:
        log("First run: recording current headlines without posting them.")
    if "--once" in sys.argv:  # used by the GitHub Actions schedule
        run_once(seen, first)
        return
    while True:
        run_once(seen, first)
        first = False
        time.sleep(POLL)


if __name__ == "__main__":
    main()
