#!/usr/bin/env python3
"""Draw an S&P 500 heat map (box size = market value, colour = today's % move)
and post it to the Telegram channel. Usage: python3 heatmap.py [label]"""
import csv, io, json, os, re, sys, time, urllib.request
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import squarify

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = json.load(open(os.path.join(HERE, "config.json")))
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
      "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9",
      "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
SP500_CSV = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
SCREENER = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true"


def get(url, tries=4):
    """Nasdaq's screener sometimes hangs from GitHub runners: retry a few times."""
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.read().decode()
        except Exception as e:
            print(f"fetch failed ({n + 1}/{tries}): {url[:60]} {e}")
            if n == tries - 1:
                raise
            time.sleep(5 * (n + 1))


def key(sym):
    return re.sub(r"[^A-Z0-9]", "", sym.upper())


def num(x):
    try:
        return float(str(x).replace("%", "").replace("$", "").replace(",", ""))
    except ValueError:
        return None


def load():
    members = {key(r["Symbol"]): (r["Symbol"], r["GICS Sector"])
               for r in csv.DictReader(io.StringIO(get(SP500_CSV)))}
    try:
        rows = json.loads(get(SCREENER, tries=2))["data"]["rows"]
    except Exception as e:
        # Nasdaq blocks GitHub runners some days (2026-12-18): sizes from
        # companiesmarketcap.com instead; % moves come from live() (Yahoo).
        print("screener failed, using companiesmarketcap.com sizes:", e)
        rows = [{"symbol": r["Symbol"], "marketCap": r["marketcap"], "pctchange": "0"}
                for r in csv.DictReader(io.StringIO(get("https://companiesmarketcap.com/?download=csv")))]
    stocks = []
    for r in rows:
        k = key(r.get("symbol", ""))
        if k in members:
            cap, pct = num(r.get("marketCap")), num(r.get("pctchange"))
            if cap and pct is not None:
                sym, sector = members.pop(k)
                stocks.append({"sym": sym, "sector": sector, "cap": cap, "pct": pct})
    return stocks


def draw(stocks, title, path):
    W, H = 1600, 1000
    cmap = LinearSegmentedColormap.from_list("rg", ["#c62828", "#3d3d46", "#2e7d32"])
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor="#16161c")
    ax = fig.add_axes([0, 0, 1, 0.94]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
    ax.invert_yaxis()
    fig.text(0.01, 0.965, title, color="white", fontsize=20, weight="bold", va="center")
    sectors = {}
    for s in stocks:
        sectors.setdefault(s["sector"], []).append(s)
    order = sorted(sectors, key=lambda k: -sum(x["cap"] for x in sectors[k]))
    sizes = [sum(x["cap"] for x in sectors[k]) for k in order]
    for name, rect in zip(order, squarify.squarify(squarify.normalize_sizes(sizes, W, H), 0, 0, W, H)):
        group = sorted(sectors[name], key=lambda x: -x["cap"])
        x0, y0, w0, h0 = rect["x"], rect["y"], rect["dx"], rect["dy"]
        top = 18 if h0 > 60 else 0
        boxes = squarify.squarify(squarify.normalize_sizes([g["cap"] for g in group], w0 - 2, h0 - top - 2),
                                  x0 + 1, y0 + top + 1, w0 - 2, h0 - top - 2)
        for g, b in zip(group, boxes):
            c = cmap((max(-3, min(3, g["pct"])) + 3) / 6)
            ax.add_patch(plt.Rectangle((b["x"], b["y"]), b["dx"], b["dy"], facecolor=c,
                                       edgecolor="#16161c", linewidth=1))
            if b["dx"] > 34 and b["dy"] > 22:
                chars = max(len(g["sym"]), 6)
                fs = min(22, b["dx"] / (0.75 * chars), b["dy"] / 3)
                if fs < 5:
                    continue
                ax.text(b["x"] + b["dx"] / 2, b["y"] + b["dy"] / 2,
                        f'{g["sym"]}\n{g["pct"]:+.2f}%' if b["dy"] > 2.6 * fs else g["sym"],
                        ha="center", va="center", color="white", fontsize=fs, weight="bold",
                        linespacing=1.1)
        if top:
            ax.text(x0 + 4, y0 + 10, name.upper()[:max(0, int(w0 / 8))], color="#cfcfd6", fontsize=9, va="center",
                    weight="bold", clip_on=True)
    fig.savefig(path, facecolor=fig.get_facecolor())


def post(path, caption):
    boundary = "----newsbot" + str(int(time.time()))
    parts = []
    for k, v in (("chat_id", CONFIG["channel"]), ("caption", caption), ("parse_mode", "HTML")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="heatmap.png"\r\n'
                 f'Content-Type: image/png\r\n\r\n'.encode() + open(path, "rb").read() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("ok", False)


def due():
    """Once a day after the US close (21:15 UTC on weekdays)."""
    t = time.gmtime()
    if t.tm_wday > 4 or (t.tm_hour, t.tm_min) < (21, 15):
        return False
    try:
        st = json.load(open(os.path.join(HERE, "state.json")))
    except Exception:
        st = {}
    return st.get("heatmap_day") != time.strftime("%Y-%m-%d", t)


def mark_done():
    path = os.path.join(HERE, "state.json")
    try:
        st = json.load(open(path))
    except Exception:
        st = {}
    st["heatmap_day"] = time.strftime("%Y-%m-%d", time.gmtime())
    json.dump(st, open(path, "w"))


# ---- Big market day (Ken 2026-12-12): a daytradingIG-style heat map post when
# the whole market is very green or very red. Rare on purpose: S&P 500 at least
# 1.5% up or down, 75%+ of S&P stocks moving the same way, after the first hour
# of US trading, once per direction per US trading day.
BIG_PCT, BIG_BREADTH = 1.5, 0.75


def live(stocks):
    """Replace the screener's % change (can be a day old) with Yahoo live quotes."""
    from concurrent.futures import ThreadPoolExecutor
    import verify
    with ThreadPoolExecutor(24) as ex:
        qs = list(ex.map(lambda s: verify.quote(s["sym"].replace(".", "-")), stocks))
    return [dict(s, pct=q["pct"]) for s, q in zip(stocks, qs) if q and q.get("pct") is not None]


def big_day():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import verify
    now = datetime.now(ZoneInfo("America/New_York"))
    test = "--test" in sys.argv  # preview: ignore time, size and once-a-day rules, never posts
    if test:
        sys.argv.append("--no-post")
    if not test and now.weekday() > 4 or not ((10, 30) <= (now.hour, now.minute) < (16, 0)):
        return
    spx = verify.quote("^GSPC")
    if not spx or spx.get("pct") is None or (abs(spx["pct"]) < BIG_PCT and not test):
        return
    if datetime.fromtimestamp(spx.get("time", 0), ZoneInfo("America/New_York")).date() != now.date():
        return  # market closed today (holiday): Yahoo shows the last session
    up = spx["pct"] > 0
    path = os.path.join(HERE, "state.json")
    st = json.load(open(path)) if os.path.exists(path) else {}
    key = f"bigday:{now.date()}:{'up' if up else 'down'}"
    if key in st.get("events_done", []) and not test:
        return
    stocks = live(load())
    if len(stocks) < 400:
        print("big day: too few live prices", len(stocks)); return
    same = sum(1 for s in stocks if (s["pct"] > 0) == up)
    if same / len(stocks) < BIG_BREADTH and not test:
        print(f"big day: S&P {spx['pct']:+.1f}% but only {same}/{len(stocks)} stocks agree"); return
    if not test:
        st.setdefault("events_done", []).append(key)
        json.dump(st, open(path, "w"))  # mark first: never post twice
    ndq, dow = verify.quote("^IXIC"), verify.quote("^DJI")
    idx = "\n".join(f"📊 {n} {q['pct']:+.1f}%" for n, q in (("S&amp;P 500", spx), ("Nasdaq", ndq), ("Dow", dow))
                     if q and q.get("pct") is not None)
    # Ken: short, light-hearted line like daytradingIG ("We are back" / "We are doomed")
    GREEN = ["We are back. 🚀", "Green everywhere. 🤑", "Bulls are eating today. 🐂", "Sea of green. 💚",
             "Everything is up. Enjoy it. 😎", "Wall Street is partying. 🎉"]
    RED = ["We are doomed. 💀", "Sea of red. 🩸", "Bears are feasting today. 🐻", "Nowhere to hide. 😬",
           "Pain. Just pain. 🫠", "Red everywhere. 🚨"]
    lines = GREEN if up else RED
    n = st.get("bigday_n", 0)
    head = ("🟢🟢🟢 " if up else "🔴🔴🔴 ") + f"<b>{lines[n % len(lines)]}</b>"
    if not test:
        st["bigday_n"] = n + 1
        json.dump(st, open(path, "w"))
    caption = f"{head}\n\n{idx}"
    draw_logos(stocks, os.path.join(HERE, "heatmap.png"))  # Ken 2026-12-18 style
    if "--no-post" in sys.argv:
        print(caption); return
    print("big day posted" if post(os.path.join(HERE, "heatmap.png"), caption) else "big day post failed")


LOGO_DIR = os.path.join(HERE, ".logos")


def logo(sym):
    """Company logo (PNG, transparent) or None. Cached on disk for the run."""
    from PIL import Image
    os.makedirs(LOGO_DIR, exist_ok=True)
    f = os.path.join(LOGO_DIR, sym + ".png")
    if not os.path.exists(f):
        s = sym.replace(".", "-")
        for url in (f"https://companiesmarketcap.com/img/company-logos/256/{s}.png",
                    f"https://companiesmarketcap.com/img/company-logos/64/{s}.png",
                    f"https://financialmodelingprep.com/image-stock/{s}.png"):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
                    data = r.read()
                if len(data) > 200:
                    open(f, "wb").write(data); break
            except Exception:
                pass
        else:
            open(f, "wb").close()
    try:
        return Image.open(f).convert("RGBA") if os.path.getsize(f) else None
    except Exception:
        return None


def tile_colour(pct):
    """daytradingIG-style shades: bigger move = brighter green / red."""
    g = max(0.0, min(1.0, abs(pct) / 3.0))
    if abs(pct) < 0.05:
        return (62, 62, 70)
    lo, hi = ((38, 92, 44), (92, 206, 92)) if pct > 0 else ((110, 36, 36), (232, 70, 66))
    return tuple(int(a + (b - a) * (0.25 + 0.75 * g)) for a, b in zip(lo, hi))


def draw_logos(stocks, path, W=1600, H=900):
    """Heat map like the one Ken likes: one treemap by market cap (no sector
    boxes), each tile with the company logo in a white circle, ticker and %."""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image, ImageDraw, ImageFont
    fdir = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
    font = lambda n: ImageFont.truetype(os.path.join(fdir, "DejaVuSans-Bold.ttf"), max(6, int(n)))
    st = sorted(stocks, key=lambda x: -x["cap"])
    rects = squarify.squarify(squarify.normalize_sizes([x["cap"] for x in st], W, H), 0, 0, W, H)
    big = [x["sym"] for x, r in zip(st, rects) if min(r["dx"], r["dy"]) >= 14]
    with ThreadPoolExecutor(16) as ex:
        logos = dict(zip(big, ex.map(logo, big)))
    S = 2  # draw at 2x, then shrink for smooth edges
    img = Image.new("RGB", (W * S, H * S), (20, 20, 24))
    d = ImageDraw.Draw(img)
    for x, r in zip(st, rects):
        x0, y0, w, h = (v * S for v in (r["x"], r["y"], r["dx"], r["dy"]))
        col = tile_colour(x["pct"])
        d.rectangle([x0, y0, x0 + w, y0 + h], fill=col, outline=tuple(int(c * 0.72) for c in col), width=2 * S)
        m = min(w, h) / S
        if m < 14:
            continue
        lg = logos.get(x["sym"])
        show_text = m >= 34
        dia = int(min(w, h) * (0.32 if show_text else 0.66))
        txt = font(min(w, h) * 0.105)
        lines = [x["sym"], f"{x['pct']:+.2f}%"] if show_text else []
        th = sum(d.textbbox((0, 0), t, font=txt)[3] for t in lines) + (len(lines) - 1) * 4 * S
        top = y0 + (h - dia - (th + 8 * S if lines else 0)) / 2
        cx = x0 + w / 2
        # logo in a white circle
        circ = Image.new("L", (dia, dia), 0); ImageDraw.Draw(circ).ellipse([0, 0, dia - 1, dia - 1], fill=255)
        disc = Image.new("RGBA", (dia, dia), (255, 255, 255, 255))
        if lg is not None:
            inner = int(dia * 0.68)
            l2 = lg.copy(); l2.thumbnail((inner, inner), Image.LANCZOS)
            disc.alpha_composite(l2, ((dia - l2.width) // 2, (dia - l2.height) // 2))
        else:
            f2 = font(dia * 0.42); t = x["sym"][:1]
            bb = ImageDraw.Draw(disc).textbbox((0, 0), t, font=f2)
            ImageDraw.Draw(disc).text(((dia - bb[2]) / 2, (dia - bb[3]) / 2 - bb[1] / 2), t, font=f2, fill=col)
        img.paste(disc.convert("RGB"), (int(cx - dia / 2), int(top)), circ)
        y = top + dia + 8 * S
        for t in lines:
            bb = d.textbbox((0, 0), t, font=txt)
            d.text((cx - bb[2] / 2, y), t, font=txt, fill=(255, 255, 255))
            y += bb[3] + 4 * S
    img.resize((W, H), Image.LANCZOS).save(path)
    return path


def manual(text, dry, quiet=False):
    """One-off post Ken asks for (e.g. "Happy Friday everyone"): live heat map +
    his line + today's index moves. --dry prints a preview and never posts."""
    import html as _h, base64
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import verify
    stocks = live(load())
    if len(stocks) < 400:
        print(f"too few live prices ({len(stocks)}), not posting")
        return False
    qs = [(n, verify.quote(s)) for n, s in (("S&amp;P 500", "^GSPC"), ("Nasdaq", "^IXIC"), ("Dow", "^DJI"))]
    idx = "\n".join(f"📊 {n} {q['pct']:+.1f}%" for n, q in qs if q and q.get("pct") is not None)
    now = datetime.now(ZoneInfo("America/New_York"))
    out = os.path.join(HERE, "heatmap.png")
    draw_logos(stocks, out)
    caption = f"<b>{_h.escape(text)}</b>\n\n{idx}"
    print("CAPTION:", caption)
    if dry:
        from PIL import Image
        im = Image.open(out).convert("RGB"); im.thumbnail((900, 900)); im.save("hm.jpg", quality=72)
        print("IMGB64:" + base64.b64encode(open("hm.jpg", "rb").read()).decode())
        return True
    ok = post(out, caption)
    print("posted" if ok else "post failed")
    return ok


def main():
    if "--manual" in sys.argv:
        i = sys.argv.index("--manual")
        sys.exit(0 if manual(sys.argv[i + 1], "--dry" in sys.argv) else 1)
    if "--if-big" in sys.argv:
        return big_day()
    if "--if-due" in sys.argv:
        if not due():
            return
        sys.argv = [sys.argv[0], "Close"]
        mark_done()  # mark first, so a failure never causes repeat posts
    label = sys.argv[1] if len(sys.argv) > 1 else "Today"
    stocks = load()
    print(f"{len(stocks)} S&P 500 stocks with prices")
    if len(stocks) < 400:
        sys.exit("Too few prices, not posting.")
    day = time.strftime("%a %d %b %Y", time.gmtime())
    draw(stocks, f"S&P 500 heat map · {label} · {day}", "heatmap.png")
    up = sorted(stocks, key=lambda s: -s["pct"])
    breadth = sum(1 for s in stocks if s["pct"] > 0)
    fmt = lambda xs: ", ".join(f'{s["sym"]} {s["pct"]:+.1f}%' for s in xs)
    caption = (f"<b>S&amp;P 500 heat map · {label}</b>\n"
               f"{breadth} up, {len(stocks) - breadth} down\n"
               f"🟢 Top: {fmt(up[:3])}\n🔴 Bottom: {fmt(up[-3:][::-1])}")
    if "--no-post" in sys.argv:
        return
    print("posted" if post("heatmap.png", caption) else "post failed")


if __name__ == "__main__":
    main()
