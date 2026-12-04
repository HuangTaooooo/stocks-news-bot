"""Price chart for an alert: the asset's last 30 days, drawn by us."""
import json, time, urllib.parse, urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"}
NAMES = {"BTC-USD": "Bitcoin", "ETH-USD": "Ethereum", "^GSPC": "S&P 500", "^IXIC": "Nasdaq",
         "^DJI": "Dow Jones", "^RUT": "Russell 2000", "GC=F": "Gold", "CL=F": "Crude oil", "^VIX": "VIX"}


def price_chart(sym, path):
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
    color = "#2fbf71" if up else "#e5484d"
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
