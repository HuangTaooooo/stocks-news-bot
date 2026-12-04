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
      "Accept": "application/json, text/plain, */*"}
SP500_CSV = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
SCREENER = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true"


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode()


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
    rows = json.loads(get(SCREENER))["data"]["rows"]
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


def main():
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
