"""Price chart for an alert: the asset's last 30 days, drawn by us."""
import json, time, urllib.parse, urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
NAMES = {"BTC-USD": "Bitcoin", "ETH-USD": "Ethereum", "^GSPC": "S&P 500", "^IXIC": "Nasdaq",
         "^DJI": "Dow Jones", "^RUT": "Russell 2000", "GC=F": "Gold", "CL=F": "Crude oil", "^VIX": "VIX"}


def price_chart(sym, path, color=None):
    """Draw a 30-day chart to path. Returns True if drawn."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        import matplotlib.ticker
    except ImportError:
        return False
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym)
           + "?range=1mo&interval=1h")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            res = json.load(r)["chart"]["result"][0]
    except Exception:
        return False
    pts = [(datetime.fromtimestamp(t, timezone.utc), c)
           for t, c in zip(res.get("timestamp", []), res["indicators"]["quote"][0]["close"]) if c]
    if len(pts) < 10:
        return False
    xs, ys = zip(*pts)
    up = ys[-1] >= ys[0]
    color = color or ("#2fbf71" if up else "#e5484d")
    pct = (ys[-1] / ys[0] - 1) * 100
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=110, facecolor="#16161c")
    ax.set_facecolor("#16161c")
    ax.plot(xs, ys, color=color, linewidth=2)
    ax.fill_between(xs, ys, min(ys), color=color, alpha=0.12)
    ax.set_ylim(min(ys) * 0.995, max(ys) * 1.005)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors="#9a9aa6", labelsize=10)
    ax.yaxis.tick_right()
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 100 else f"{v:,.2f}"))
    ax.grid(axis="y", color="#2a2a33", linewidth=0.8)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    name = NAMES.get(sym, sym)
    fig.text(0.03, 0.93, f"{name}  {ys[-1]:,.2f}", color="white", fontsize=20, weight="bold")
    fig.text(0.03, 0.87, f"{pct:+.1f}% over 30 days", color=color, fontsize=13)
    fig.text(0.97, 0.03, time.strftime("%d %b %Y %H:%M UTC", time.gmtime()), color="#6b6b78",
             fontsize=9, ha="right")
    fig.subplots_adjust(left=0.03, right=0.9, top=0.82, bottom=0.1)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return True


def mood_collage(photo_path, down, label, out_path):
    """Ken 2026-12-15 (daytradingIG style): one image, 50/50 edge to edge.
    Left: the person's photo. Right: our own glowing red crash line (or green
    surge) on a dark grid with volume bars. No text on the image."""
    import random
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from PIL import Image
    W, H = 1600, 900
    img = Image.open(photo_path).convert("RGB")
    w, h = img.size
    tw, th = W // 2, H  # cover-crop to the left half, keep the top (faces)
    scale = max(tw / w, th / h)
    img = img.resize((int(w * scale) + 1, int(h * scale) + 1))
    x0 = (img.size[0] - tw) // 2
    y0 = min(int((img.size[1] - th) * 0.15), img.size[1] - th)
    img = img.crop((x0, y0, x0 + tw, y0 + th))
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    ax1 = fig.add_axes([0, 0, 0.5, 1]); ax1.imshow(img); ax1.axis("off")
    ax2 = fig.add_axes([0.5, 0, 0.5, 1]); ax2.axis("off")
    line = "#ff3b30" if down else "#34ff6a"
    dark = (np.array([0.18, 0.02, 0.03]) if down else np.array([0.02, 0.15, 0.05]))
    grad = np.linspace(1.0, 0.35, 256)[:, None, None] * dark  # lighter top, darker bottom
    ax2.imshow(np.repeat(grad, 2, axis=1), extent=[0, 100, 0, 100], aspect="auto", zorder=0)
    for g in range(0, 101, 10):  # faint grid
        ax2.axhline(g, color=line, alpha=0.08, linewidth=1, zorder=1)
        ax2.axvline(g, color=line, alpha=0.08, linewidth=1, zorder=1)
    random.seed(11)
    n, y, xs, ys = 90, 88.0 if down else 30.0, [], []
    for k in range(n):
        xs.append(k * 100 / (n - 1)); ys.append(y)
        jump = random.uniform(-3.2, 2.4) if down else random.uniform(-2.4, 3.2)
        y = max(25, min(92, y + jump - (0.35 if down else -0.35)))
    for lw, a in ((22, 0.06), (13, 0.12), (7, 0.28), (3.2, 1.0)):  # glow
        ax2.plot(xs, ys, color=line if lw > 3 else ("#ff5a4f" if down else "#5dff86"), linewidth=lw, alpha=a,
                 solid_capstyle="round", solid_joinstyle="round", zorder=3)
    for k in range(60):  # volume bars
        hgt = random.uniform(2, 14) * (1.6 if random.random() < 0.15 else 1)
        ax2.bar(k * 100 / 59, hgt, width=1.1, bottom=0, color=line, alpha=0.22, zorder=2)
    ax2.set_xlim(0, 100); ax2.set_ylim(0, 100)
    fig.savefig(out_path, dpi=100)
    plt.close(fig)
    return out_path
