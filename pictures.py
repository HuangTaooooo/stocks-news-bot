"""A picture for every post (Ken 2026-12-16), so readers see at a glance if
the news is good (green), bad (red) or mixed (yellow). Scheduled briefs stay
text-only. Everything here is drawn by us from live data; nothing is copied.

pick(text, mood) -> path of a PNG, or "" if nothing could be drawn.
  Bitcoin story           -> Bitcoin quarterly returns table (this quarter boxed)
  whole-market story      -> live S&P 500 heat map with the headline on it
  story about a person    -> their photo + glowing red/green line (newsbot.send_meme style)
  one big stock / gold..  -> 5-day price chart, colour from the real move
Every data picture must agree with the post's colour: if the live data moves
the other way (e.g. green post, red heat map), we use the mood card instead.
  anything else           -> mood card: glowing line + the headline in big letters
"""
import json, os, re, textwrap, time, urllib.parse, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
RED, GREEN, YELLOW = "#ff3b30", "#2fd65f", "#ffc531"
BG = "#0f0f14"


def colour(mood):
    return {"🔴🔴🔴": RED, "🟢🟢🟢": GREEN}.get(mood, YELLOW)


def plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as p
    return p


def headline(text):
    """First sentence of the post, without JUST IN / markers, for the image."""
    t = re.sub(r"^(\W*(🟢|🔴|🟡)\W*)+", "", text)
    t = re.sub(r"^\s*(JUST IN|HEADS-UP|BREAKING):\s*", "", t, flags=re.I)
    t = re.sub(r"^[^\w$]+", "", t)
    t = t.split("\n")[0]
    t = re.split(r"(?<=[.!?])\s", t)[0].rstrip(".")
    words = t.split()
    return " ".join(words[:14]) + ("…" if len(words) > 14 else "")


def big_text(fig, text, col, y_top, size=46, width=26):
    """Bold white headline; numbers and % in the mood colour."""
    lines = textwrap.wrap(text.upper(), width)[:4]
    y = y_top
    for line in lines:
        parts = re.split(r"(\$?[+-]?\d[\d,.]*\s?(?:%|BILLION|TRILLION|MILLION|BN|K)?)", line)
        # draw word by word: measure with a renderer so coloured numbers sit inline
        r = fig.canvas.get_renderer()
        widths, texts = [], []
        for p in parts:
            if not p:
                continue
            t = fig.text(0, -1, p, fontsize=size, weight="bold", family="DejaVu Sans")
            widths.append(t.get_window_extent(r).width / fig.bbox.width); texts.append((t, p))
        x = 0.5 - sum(widths) / 2
        for (t, p), w in zip(texts, widths):
            t.set_position((x, y)); t.set_color(col if re.match(r"\$?[+-]?\d", p) else "white")
            x += w
        y -= size / 100 * 1.25 / (fig.get_size_inches()[1])
    return y


def glow_line(ax, down, col, seed=11, n=90):
    import random
    random.seed(seed)
    y, xs, ys = (85.0 if down else 30.0), [], []
    for k in range(n):
        xs.append(k * 100 / (n - 1)); ys.append(y)
        y = max(20, min(92, y + (random.uniform(-3.2, 2.4) if down else random.uniform(-2.4, 3.2))
                        - (0.35 if down else -0.35)))
    for lw, a in ((22, 0.06), (13, 0.12), (7, 0.28), (3.2, 1.0)):
        ax.plot(xs, ys, color=col, linewidth=lw, alpha=a, solid_capstyle="round", zorder=3)


def mood_card(text, mood, path, label="JUST IN:"):
    p = plt()
    import numpy as np
    col = colour(mood)
    rgb = np.array([int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    fig = p.figure(figsize=(12, 10), dpi=100, facecolor=BG)
    ax = fig.add_axes([0, 0.36, 1, 0.64]); ax.axis("off")
    grad = np.linspace(0.32, 0.06, 256)[:, None, None] * rgb
    ax.imshow(np.repeat(grad, 2, axis=1), extent=[0, 100, 0, 100], aspect="auto", zorder=0)
    for g in range(0, 101, 10):
        ax.axhline(g, color=col, alpha=0.07); ax.axvline(g, color=col, alpha=0.07)
    if mood == "🟡🟡🟡":  # mixed: a choppy sideways line
        import random
        random.seed(5); xs = [k * 100 / 89 for k in range(90)]
        y, ys = 55.0, []
        for _ in xs:  # sideways random walk, pulled back to the middle
            ys.append(y); y += random.uniform(-2.8, 2.8) + (55 - y) * 0.12
        for lw, a in ((22, 0.06), (13, 0.12), (7, 0.28), (3.2, 1.0)):
            ax.plot(xs, ys, color=col, linewidth=lw, alpha=a, zorder=3)
    else:
        glow_line(ax, mood == "🔴🔴🔴", col)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    fig.text(0.5, 0.29, label, color="white", fontsize=64, weight="bold", ha="center", va="center")
    big_text(fig, headline(text), col, 0.19, size=40, width=24)
    fig.savefig(path, facecolor=BG); p.close(fig)
    return path


def _yahoo(sym, rng, interval):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}"
           f"?range={rng}&interval={interval}")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    ts = res.get("timestamp", [])
    cl = res["indicators"]["quote"][0]["close"]
    return [(datetime.fromtimestamp(t, timezone.utc), c) for t, c in zip(ts, cl) if c], res["meta"]


def agrees(mood, pct):
    """True if a real move of pct% matches the post's colour (yellow: anything)."""
    return mood not in ("🔴🔴🔴", "🟢🟢🟢") or (pct < 0) == (mood == "🔴🔴🔴")


def stock_chart(sym, mood, path):
    """Chart of the latest move only, so the line's direction always matches its
    colour: the latest US session for stocks, the last 24h for crypto. Drawn
    without gaps, coloured by the real move. "" if it would contradict the post."""
    pts, meta = _yahoo(sym, "5d", "5m")
    if len(pts) < 20:
        return ""
    last = meta.get("regularMarketPrice") or pts[-1][1]
    if sym.endswith("-USD"):  # trades 24/7
        cut = pts[-1][0].timestamp() - 86400
        base = [c for d, c in pts if d.timestamp() <= cut][-1:] or [pts[0][1]]
        pts = [(d, c) for d, c in pts if d.timestamp() > cut]
        base, when = base[0], "in 24 hours"
    else:
        day = pts[-1][0].date()
        before = [c for d, c in pts if d.date() < day]
        base = before[-1] if before else (meta.get("chartPreviousClose") or pts[0][1])
        pts = [(d, c) for d, c in pts if d.date() == day]
        when = "today" if day == datetime.now(timezone.utc).date() else day.strftime("on %a %d %b")
    pts = [(pts[0][0], base)] + pts + [(pts[-1][0], last)]
    pct = (last / base - 1) * 100
    if not agrees(mood, pct):
        print(f"{sym} moved {pct:+.1f}%, disagrees with the post, using mood card")
        return ""
    col = RED if pct < 0 else GREEN
    ys = [c for _, c in pts]
    xs = list(range(len(ys)))
    p = plt()
    fig = p.figure(figsize=(12, 7), dpi=100, facecolor=BG)
    ax = fig.add_axes([0.04, 0.1, 0.84, 0.68]); ax.set_facecolor(BG)
    for w, a in ((10, 0.06), (6, 0.12), (3, 0.3)):
        ax.plot(xs, ys, color=col, linewidth=w, alpha=a, solid_capstyle="round")
    ax.plot(xs, ys, color=col, linewidth=2)
    ax.fill_between(xs, ys, min(ys), color=col, alpha=0.10)
    ax.set_ylim(min(ys) * 0.997, max(ys) * 1.003); ax.set_xlim(0, len(ys) - 1)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.yaxis.tick_right(); ax.tick_params(colors="#9a9aa6", labelsize=11)
    ax.grid(color="#23232c", linewidth=0.8)
    ax.set_xticks([])
    import charts
    name = charts.NAMES.get(sym, sym.replace("-USD", ""))
    fig.text(0.04, 0.92, f"{name}  {last:,.2f}", color="white", fontsize=30, weight="bold")
    fig.text(0.04, 0.85, f"{pct:+.1f}% {when}", color=col, fontsize=20, weight="bold")
    fig.savefig(path, facecolor=BG); p.close(fig)
    return path


def returns_table(sym, title, quarterly, mood, path, first_year):
    """Green/red returns table like daytradingIG's, current period boxed in the mood colour."""
    pts, meta = _yahoo(sym, "max", "1mo")
    pts.append((datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc), meta["regularMarketPrice"]))
    last = {}  # period -> last close in that period
    for d, c in pts:
        key = (d.year, (d.month - 1) // 3 if quarterly else d.month - 1)
        last[key] = c
    keys = sorted(last)
    ret = {}
    for prev, cur in zip(keys, keys[1:]):
        ret[cur] = (last[cur] / last[prev] - 1) * 100
    now = keys[-1]
    if not agrees(mood, ret.get(now, 0)):
        return ""  # e.g. a green Bitcoin post in a red quarter: the table would say the opposite
    years = [y for y in range(now[0], first_year - 1, -1)]
    cols = 4 if quarterly else 12
    heads = ["Q1", "Q2", "Q3", "Q4"] if quarterly else [m for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()]
    p = plt()
    fig = p.figure(figsize=(12, 1.6 + 0.42 * len(years)) if quarterly else (16, 1.6 + 0.36 * len(years)),
                   dpi=100, facecolor=BG)
    ax = fig.add_axes([0.08, 0.02, 0.9, 0.86 - 0.3 / fig.get_size_inches()[1]]); ax.axis("off")
    ax.set_xlim(0, cols); ax.set_ylim(len(years), -1)
    for j, h in enumerate(heads):
        ax.text(j + 0.5, -0.5, h, color="#cfcfd6", ha="center", va="center", fontsize=13, weight="bold")
    for i, y in enumerate(years):
        ax.text(-0.08, i + 0.5, str(y), color="#cfcfd6", ha="right", va="center", fontsize=12, weight="bold")
        for j in range(cols):
            v = ret.get((y, j))
            if v is None:
                continue
            c = "#e86a6a" if v < 0 else "#5fcf86"
            ax.add_patch(p.Rectangle((j + 0.04, i + 0.08), 0.92, 0.84, color=c, zorder=1))
            ax.text(j + 0.5, i + 0.5, f"{v:+.1f}%" if abs(v) < 1000 else f"{v:+.0f}%", color="white",
                    ha="center", va="center", fontsize=12 if quarterly else 10, weight="bold", zorder=2)
    i = years.index(now[0])  # box the current period
    ax.add_patch(p.Rectangle((now[1] + 0.01, i + 0.03), 0.98, 0.94, fill=False, edgecolor=colour(mood),
                             linewidth=4, zorder=3))
    fig.text(0.02, 1 - 0.25 / fig.get_size_inches()[1], title, color="white", fontsize=20, weight="bold", va="top")
    fig.savefig(path, facecolor=BG); p.close(fig)
    return path


def market_heatmap(text, mood, path):
    """Live S&P 500 heat map with the headline across the bottom."""
    import heatmap
    stocks = heatmap.live(heatmap.load())
    if len(stocks) < 400:
        return ""
    ups = sum(1 for x in stocks if x["pct"] > 0) / len(stocks)
    if (mood == "🔴🔴🔴" and ups > 0.5) or (mood == "🟢🟢🟢" and ups < 0.5):
        print("heat map colour disagrees with the post, using mood card")
        return ""
    raw = os.path.join(HERE, "hm_raw.png")
    heatmap.draw_logos(stocks, raw)
    p = plt()
    import numpy as np
    img = p.imread(raw)
    fig = p.figure(figsize=(12, 12), dpi=100, facecolor=BG)
    ax = fig.add_axes([0, 0.3, 1, 0.7]); ax.imshow(img, aspect="auto"); ax.axis("off")
    fade = fig.add_axes([0, 0.3, 1, 0.14]); fade.axis("off")
    rgba = np.zeros((64, 2, 4)); rgba[..., :3] = [int(BG[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgba[..., 3] = np.linspace(0, 1, 64)[:, None]
    fade.imshow(rgba, aspect="auto")
    fig.text(0.5, 0.25, "JUST IN:", color="white", fontsize=60, weight="bold", ha="center", va="center")
    big_text(fig, headline(text), colour(mood), 0.17, size=36, width=28)
    fig.savefig(path, facecolor=BG); p.close(fig)
    return path


MARKET = re.compile(r"s&p|\bdow\b|nasdaq|wall street|stock market|\bstocks\b|trillion|wiped", re.I)
BTC = re.compile(r"bitcoin|\bbtc\b|crypto", re.I)


def pick(text, mood, person_photo="", label="JUST IN:", tickers=()):
    out = os.path.join(HERE, "post.png")
    try:
        if BTC.search(text):
            q = (datetime.now(timezone.utc).month - 1) // 3 + 1
            path = returns_table("BTC-USD", f"Bitcoin quarterly returns · Q{q} {datetime.now(timezone.utc).year} so far",
                                 True, mood, out, 2015) or stock_chart("BTC-USD", mood, out)
            return path or mood_card(text, mood, out, label)
        if person_photo and mood in ("🔴🔴🔴", "🟢🟢🟢"):
            import charts
            return charts.mood_collage(person_photo, mood == "🔴🔴🔴", "", out)
        if MARKET.search(text):
            path = market_heatmap(text, mood, out)
            if path:
                return path
        import verify
        syms = [s for s in verify.assets_in(text) if not s.startswith("^")]
        syms += [t for t in list(tickers) + re.findall(r"\$([A-Z]{1,5})\b", text) if t not in syms]
        if syms and stock_chart(syms[0], mood, out):
            return out
        return mood_card(text, mood, out, label)
    except Exception as e:
        print("picture failed:", e)
        try:
            return mood_card(text, mood, out, label)
        except Exception as e2:
            print("mood card failed:", e2)
            return ""
