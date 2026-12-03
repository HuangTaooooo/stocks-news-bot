#!/usr/bin/env python3
"""Stock news -> Telegram channel.

Checks RSS/Atom feeds every POLL_SECONDS and posts new items to the channel.
Standard library only. Settings come from config.json next to this file;
the bot token comes from the TELEGRAM_BOT_TOKEN environment variable.
Run with --once for a single check (GitHub Actions), or with no flag to loop.
"""
import csv, html, io, json, os, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = json.load(open(os.path.join(HERE, "config.json")))
SEEN_FILE = os.path.join(HERE, "seen.json")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHANNEL = CONFIG["channel"]
POLL = int(CONFIG.get("poll_seconds", 60))
KEYWORDS = [k.lower() for k in CONFIG.get("keywords", [])]
MAX_POSTS = int(CONFIG.get("max_posts_per_run", 30))
SP500_CSV = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
UA = {"User-Agent": "Mozilla/5.0 (newsbot)"}


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def load_seen():
    try:
        return set(json.load(open(SEEN_FILE)))
    except Exception:
        return None  # first run


def save_seen(seen):
    tmp = SEEN_FILE + ".tmp"
    json.dump(list(seen)[-30000:], open(tmp, "w"))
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


def fetch_feed(url):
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
        if title:
            out.append({"id": guid, "title": html.unescape(title), "link": link})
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
            feeds.append({"name": tf["name"], "url": tf["url"].replace("{symbols}", chunk)})
    return feeds


def norm(title):
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def wanted(item):
    if not KEYWORDS:
        return True
    t = item["title"].lower()
    return any(k in t for k in KEYWORDS)


def send(item, source):
    msg = f"<b>{html.escape(item['title'])}</b>\n{html.escape(source)}"
    if item["link"]:
        msg += f' · <a href="{html.escape(item["link"])}">Read</a>'
    data = urllib.parse.urlencode({
        "chat_id": CHANNEL, "text": msg, "parse_mode": "HTML",
        "disable_web_page_preview": "false",
    }).encode()
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, data=data, timeout=20) as r:
                return json.load(r).get("ok", False)
        except urllib.error.HTTPError as e:
            body = json.loads(e.read() or b"{}")
            wait = body.get("parameters", {}).get("retry_after")
            if e.code == 429 and wait:
                time.sleep(wait + 1)
                continue
            log("Telegram error", e.code, body.get("description"))
            return False
    return False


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


def run_once(seen, first_run):
    new = []
    feeds = all_feeds()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(safe_fetch, feeds))
    ok = sum(1 for _, items in results if items)
    log(f"read {ok}/{len(feeds)} feeds")
    for feed, items in results:
        for item in items:
            key = "t:" + norm(item["title"])  # same story from several feeds
            if item["id"] in seen or key in seen:
                continue
            seen.add(item["id"]); seen.add(key)
            if not first_run and wanted(item):
                new.append((item, feed["name"]))
    if len(new) > MAX_POSTS:
        log(f"{len(new)} new headlines, posting the first {MAX_POSTS}")
        new = new[:MAX_POSTS]
    for item, source in new:
        if send(item, source):
            log("posted:", item["title"])
        time.sleep(3)  # stay well under Telegram's channel rate limit
    save_seen(seen)


def main():
    if not TOKEN:
        sys.exit("Set TELEGRAM_BOT_TOKEN first.")
    if "--test" in sys.argv:
        ok = send({"title": "Test post: news bot is connected ✅", "link": ""}, "newsbot")
        sys.exit(0 if ok else 1)
    seen = load_seen()
    first = seen is None
    seen = seen or set()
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
