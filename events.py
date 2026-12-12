#!/usr/bin/env python3
"""Scheduled market events for the channel.

- Monday morning (Singapore): "this week" post with CPI, jobs report, Fed
  decision and big-company earnings (market value over $100B).
- Heads-up once a key event is <24h away (from 8 AM SGT), plus "in 30 minutes" for Fed/CPI/jobs/MAS.
- CPI and jobs report: the numbers, posted as soon as BLS publishes them.

Runs inside the news loop: python3 events.py   (or --preview to print only)
"""
import json, os, sys, time, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
CAL = json.load(open(os.path.join(HERE, "calendar.json")))
STATE_FILE = os.path.join(HERE, "state.json")
ET, SG = ZoneInfo("America/New_York"), ZoneInfo("Asia/Singapore")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36", "Accept": "application/json"}
PREVIEW = "--preview" in sys.argv


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def load_state():
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        return {}


def save_state(st):
    json.dump(st, open(STATE_FILE, "w"))


def sg_time(date_str, hhmm_et):
    """'Wed 10 Dec, 9:30 PM' in Singapore time for an ET release time."""
    h, m = map(int, hhmm_et.split(":"))
    dt = datetime.fromisoformat(date_str).replace(hour=h, minute=m, tzinfo=ET).astimezone(SG)
    return dt.strftime("%a %d %b, %-I:%M %p")


def events_between(start, end):
    """Macro events with ET dates in [start, end]."""
    out = []
    for d, month in CAL["cpi"]:
        out.append((d, "08:30", "cpi", f"🇺🇸 CPI inflation ({month[:3]})"))
    for d, month in CAL["jobs"]:
        out.append((d, "08:30", "jobs", f"🇺🇸 Jobs report: payrolls + unemployment ({month[:3]})"))
    for d in CAL["fomc"]:
        out.append((d, "14:00", "fomc", "🇺🇸 Fed rate decision + Powell press conference"))
    for kind, ev in CAL.get("extra", {}).items():
        for d, ref in ev["dates"]:
            label = ev["label"] + (f" ({ref})" if ref else "")
            if ev.get("tz") == "SG":  # store everything as ET so sg_time() works the same
                h, m = map(int, ev["time"].split(":"))
                t = datetime.fromisoformat(d).replace(hour=h, minute=m, tzinfo=SG).astimezone(ET)
                out.append((t.date().isoformat(), t.strftime("%H:%M"), kind, label))
            else:
                out.append((d, ev["time"], kind, label))
    return sorted(e for e in out if start <= e[0] <= end)


MAG7 = ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "GOOG", "META", "TSLA"]


def big_earnings(day):
    """Companies over the market-value bar reporting on an ET date."""
    url = f"https://api.nasdaq.com/api/calendar/earnings?date={day}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
            rows = (json.load(r).get("data") or {}).get("rows") or []
    except Exception as e:
        log("earnings calendar failed:", day, e)
        return []
    out = []
    for row in rows:
        try:
            cap = float(str(row.get("marketCap", "0")).replace("$", "").replace(",", "") or 0)
        except ValueError:
            cap = 0
        if cap >= CAL.get("earnings_min_market_cap", 1e11):
            when = {"time-pre-market": "before the open", "time-after-hours": "after the close"}.get(row.get("time"), "")
            out.append((cap, row.get("symbol", ""), row.get("name", ""), when))
    # Magnificent 7 first (Ken's list), then other giants by size
    return sorted(out, key=lambda r: (r[1] not in MAG7, -r[0]))


# ---------- BLS data ----------
SERIES = {"cpi_nsa": "CUUR0000SA0", "core_nsa": "CUUR0000SA0L1E", "cpi_sa": "CUSR0000SA0",
          "payrolls": "CES0000000001", "unemployment": "LNS14000000"}


def bls(series_ids):
    req = urllib.request.Request("https://api.bls.gov/publicAPI/v1/timeseries/data/",
                                 data=json.dumps({"seriesid": series_ids}).encode(),
                                 headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    out = {}
    for s in res.get("Results", {}).get("series", []):
        rows = []
        for x in s.get("data", []):
            if not x["period"].startswith("M") or x["period"] == "M13":
                continue
            try:
                rows.append((int(x["year"]), int(x["period"][1:]), float(x["value"])))
            except ValueError:  # BLS marks missing months with "-"
                continue
        out[s["seriesID"]] = rows
    return out


def value(rows, y, m):
    return next((v for yy, mm, v in rows if yy == y and mm == m), None)


MONTHS = "January February March April May June July August September October November December".split()


def cpi_message(ref):
    """Numbers for the reference month, or None if BLS hasn't published it yet."""
    y, m = datetime.strptime(ref, "%b %Y").year, datetime.strptime(ref, "%b %Y").month
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    d = bls([SERIES["cpi_nsa"], SERIES["core_nsa"], SERIES["cpi_sa"]])
    head, core, sa = d.get(SERIES["cpi_nsa"], []), d.get(SERIES["core_nsa"], []), d.get(SERIES["cpi_sa"], [])
    if value(head, y, m) is None:
        return None
    def yoy(rows, yy, mm):
        a, b = value(rows, yy, mm), value(rows, yy - 1, mm)
        return (a / b - 1) * 100 if a and b else float("nan")
    h_now, h_prev = yoy(head, y, m), yoy(head, py, pm)
    c_now, c_prev = yoy(core, y, m), yoy(core, py, pm)
    a, b = value(sa, y, m), value(sa, py, pm)
    mom = (a / b - 1) * 100 if a and b else float("nan")
    import math
    ok = lambda *xs: all(not math.isnan(x) for x in xs)
    parts = []
    if ok(h_now, h_prev):
        trend = ("rises to" if round(h_now, 1) > round(h_prev, 1)
                 else "falls to" if round(h_now, 1) < round(h_prev, 1) else "holds at")
        parts.append(f"JUST IN: 🇺🇸 US CPI inflation {trend} {h_now:.1f}% in {MONTHS[m-1]} (previous: {h_prev:.1f}%).")
    elif ok(h_now):
        parts.append(f"JUST IN: 🇺🇸 US CPI inflation is {h_now:.1f}% in {MONTHS[m-1]}.")
    elif ok(mom):  # a year-ago month is missing (e.g. Oct 2025, not collected in the shutdown)
        parts.append(f"JUST IN: 🇺🇸 US consumer prices rose {mom:.1f}% in {MONTHS[m-1]}.")
        mom = None
    else:
        return None
    if ok(c_now, c_prev):
        parts.append(f"Core inflation, which leaves out food and energy, is {c_now:.1f}% (previous: {c_prev:.1f}%).")
    if mom is not None and ok(mom):
        parts.append(f"Prices rose {mom:.1f}% from the month before.")
    return "\n\n".join(parts)


def jobs_message(ref):
    y, m = datetime.strptime(ref, "%b %Y").year, datetime.strptime(ref, "%b %Y").month
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    d = bls([SERIES["payrolls"], SERIES["unemployment"]])
    pay, un = d.get(SERIES["payrolls"], []), d.get(SERIES["unemployment"], [])
    if value(pay, y, m) is None or value(un, y, m) is None:
        return None
    added = (value(pay, y, m) - value(pay, py, pm)) * 1000  # series is in thousands
    verb = "added" if added >= 0 else "lost"
    return (f"JUST IN: 🇺🇸 The US economy {verb} {abs(added):,.0f} jobs in {MONTHS[m-1]}.\n\n"
            f"The unemployment rate is {value(un, y, m):.1f}% (previous: {value(un, py, pm):.1f}%).")


# ---------- what to post now ----------
# Heads-up posts before Ken's key events (Ken 2026-12-09): one post once the
# event is less than 24 hours away, plus a "starts in 30 min" post for the
# biggest ones. Nothing between 1 AM and 8 AM Singapore time.
WHY = {
    "fomc": "Sets US interest rates, which move stocks, bonds and the dollar.",
    "cpi": "Shows US inflation, a big input to the Fed's next rate move.",
    "jobs": "Shows how many US jobs were added, a big input for the Fed.",
    "ppi": "Shows US wholesale prices, an early sign of where inflation is going.",
    "pce": "The Fed's favourite inflation gauge.",
    "gdp": "Shows how fast the US economy is growing.",
    "fomc_minutes": "Shows what Fed officials said at their last meeting.",
    "mas_mps": "Singapore's central bank sets the Singapore dollar policy.",
    "sg_cpi": "Shows Singapore inflation.",
}
SOON = {"fomc", "cpi", "jobs", "mas_mps"}
TITLE = {"fomc": "Fed rate decision", "cpi": "US inflation (CPI)", "jobs": "US jobs report",
         "ppi": "US producer prices (PPI)", "pce": "US PCE inflation", "gdp": "US GDP",
         "fomc_minutes": "Fed minutes", "mas_mps": "MAS policy decision", "sg_cpi": "Singapore inflation"}


def when_word(release_sg, now_sg):
    hours = (release_sg - now_sg).total_seconds() / 3600
    if hours < 6:
        return f"in about {max(1, round(hours))} hour{'s' if round(hours) > 1 else ''}"
    days = (release_sg.date() - now_sg.date()).days
    if days == 0:
        return "tonight" if release_sg.hour >= 18 else "today"
    if days == 1 and release_sg.hour < 6:
        return "tonight"  # e.g. Fed at 3 AM Singapore time
    return "tomorrow" if days == 1 else release_sg.strftime("%A")


def heads_up(now_utc, done):
    now_sg = now_utc.astimezone(SG)
    if 1 <= now_sg.hour < 8:
        return []
    out = []
    d0 = now_utc.astimezone(ET).date()
    for d, t, kind, label in events_between((d0 - timedelta(days=1)).isoformat(), (d0 + timedelta(days=2)).isoformat()):
        rel = datetime.fromisoformat(d).replace(hour=int(t[:2]), minute=int(t[3:]), tzinfo=ET).astimezone(SG)
        mins = (rel - now_sg).total_seconds() / 60
        clock = f"{rel:%a %-d %b, %-I:%M %p} SGT"
        if kind in SOON and 0 < mins <= 35 and f"soon:{kind}:{d}" not in done:
            out.append((f"soon:{kind}:{d}", f"⏰ {TITLE.get(kind, label)} in {max(5, round(mins / 5) * 5):.0f} minutes\n\n"
                                            f"{label}\n🕒 {clock}"))
            done.add(f"head:{kind}:{d}")  # too late for the day-ahead post
        elif 35 < mins <= 24 * 60 and f"head:{kind}:{d}" not in done and (
                now_sg.hour >= 8 or rel < now_sg.replace(hour=8, minute=0)):  # wait for 8 AM unless it's before then
            out.append((f"head:{kind}:{d}", f"⏰ HEADS-UP: {TITLE.get(kind, label)} {when_word(rel, now_sg)}\n\n"
                                            f"{label.replace(') (', ', ')}\n🕒 {clock}\n\n💡 {WHY.get(kind, '')}".rstrip("\n💡 ")))
    return out


NAMES = {"NVDA": "Nvidia", "AAPL": "Apple", "MSFT": "Microsoft", "AMZN": "Amazon", "GOOGL": "Alphabet (Google)",
         "GOOG": "Alphabet (Google)", "META": "Meta", "TSLA": "Tesla"}


def earnings_heads_up(now_utc, st, done):
    """From 8 AM Singapore time: Magnificent 7 companies reporting in tonight's
    US session (one Nasdaq calendar check a day)."""
    now_sg = now_utc.astimezone(SG)
    day = now_sg.date().isoformat()  # US trading day that starts tonight SGT
    key = f"earn:{day}"
    if not (8 <= now_sg.hour < 23) or key in done or st.get("earn_checked") == day or now_sg.weekday() > 4:
        return []
    st["earn_checked"] = day
    rows = [r for r in big_earnings(day) if r[1] in MAG7]
    lines, seen = [], set()
    for cap, sym, name, when in rows:
        if NAMES[sym] in seen:
            continue
        seen.add(NAMES[sym])
        slot = {"before the open": "before the US open (tonight SGT)",
                "after the close": "after the US close (tomorrow morning SGT)"}.get(when, "date confirmed, time not set")
        lines.append(f"🇺🇸 {NAMES[sym]} (${sym}): {slot}")
    if not lines:
        return []
    title = f"{NAMES[rows[0][1]]} earnings" if len(lines) == 1 else "Big Tech earnings"
    return [(key, f"⏰ HEADS-UP: {title} coming up\n\n" + "\n".join(lines) +
             "\n\n💡 Big Tech results can move the whole US market.")]


MAS_AUCTIONS = "https://www.mas.gov.sg/api/v1/bondsandbills/m/listbondsandbills?rows=30&sort=auction_date%20desc"


def tbill_heads_up(now_utc, st, done):
    """Day before a 6-month (BS) or 1-year (BY) T-bill auction that MAS has
    announced: one heads-up from 8 AM Singapore time (MAS API, checked once a day)."""
    now_sg = now_utc.astimezone(SG)
    today = now_sg.date()
    if not (8 <= now_sg.hour < 23) or st.get("tbill_checked") == today.isoformat():
        return []
    st["tbill_checked"] = today.isoformat()
    try:
        with urllib.request.urlopen(urllib.request.Request(MAS_AUCTIONS, headers=UA), timeout=20) as r:
            recs = json.load(r)["result"]["records"]
    except Exception as e:
        log("MAS auction list failed:", e)
        return []
    out = []
    for rec in recs:
        code, auc = rec.get("issue_code", ""), rec.get("auction_date") or ""
        kind = {"BS": "6-month", "BY": "1-year"}.get(code[:2])
        if not kind or not auc:
            continue
        auc_d = datetime.fromisoformat(auc).date()
        key = f"tbill:{code}"
        if auc_d - today == timedelta(days=1) and key not in done:
            out.append((key, f"⏰ HEADS-UP: Singapore {kind} T-bill auction tomorrow\n\n"
                             f"🇸🇬 {kind} T-bill ({code})\n🕒 Auction: {auc_d:%a %-d %b}\n\n"
                             "💡 The cut-off yield shows what Singapore savers can earn on T-bills."))
    return out


def due_posts(now_utc, st):
    posts = []
    now_et, now_sg = now_utc.astimezone(ET), now_utc.astimezone(SG)
    today_et = now_et.date().isoformat()
    done = set(st.get("events_done", []))

    if not CAL.get("legacy_calendar_posts", False):
        posts += heads_up(now_utc, done)
        # Ken 2026-12-11: no separate earnings posts (earnings_heads_up off)
        # tbill_heads_up off: US-only channel (Ken 2026-12-12)
        return data_posts(now_utc, st, posts)  # weekly calendar is now in the scheduled briefs
    # 1. Monday 8 AM Singapore: this week's calendar
    monday = (now_sg - timedelta(days=now_sg.weekday())).date()
    key = f"week:{monday}"
    if now_sg.weekday() == 0 and now_sg.hour >= 8 and key not in done:
        start, end = monday - timedelta(days=1), monday + timedelta(days=5)  # ET dates Sun..Sat
        lines = [f"{label}: {sg_time(d, t)}" for d, t, _, label in events_between(start.isoformat(), end.isoformat())]
        earn = []
        for i in range(5):
            day = (monday + timedelta(days=i)).isoformat()  # ET trading days Mon..Fri
            for cap, sym, name, when in big_earnings(day):
                earn.append(f"${sym} ({datetime.fromisoformat(day):%a}{', ' + when if when else ''})")
        if lines or earn:
            is_cpi = any(e[2] == "cpi" for e in events_between(start.isoformat(), end.isoformat()))
            title = "📅 CPI WEEK: key events this week" if is_cpi else "📅 Key market events this week"
            body = [title, ""] + lines + ([""] + ["💰 Big earnings: " + ", ".join(earn[:12])] if earn else [])
            body += ["", "Times are Singapore time."]
            posts.append((key, "\n".join(body)))

    # 2. Reminder from 8 AM Singapore, once the release is less than 20 hours away
    near = [(now_et.date() + timedelta(days=k)).isoformat() for k in (-1, 0, 1)]
    for d, t, kind, label in events_between(near[0], near[2]):
        key = f"remind:{kind}:{d}"
        release_sg = datetime.fromisoformat(d).replace(hour=int(t[:2]), minute=int(t[3:]), tzinfo=ET).astimezone(SG)
        ahead = (release_sg - now_sg).total_seconds() / 3600
        if key not in done and now_sg.hour >= 8 and 0 < ahead <= 20:
            when = "tonight" if release_sg.date() == now_sg.date() and release_sg.hour >= 18 else release_sg.strftime("%a")
            posts.append((key, f"⏰ REMINDER: {label} is out {when} at {release_sg:%-I:%M %p} Singapore time."))

    return data_posts(now_utc, st, posts)


def data_posts(now_utc, st, posts):
    now_et = now_utc.astimezone(ET)
    today_et = now_et.date().isoformat()
    done = set(st.get("events_done", []))
    # 3. CPI / jobs numbers, from 8:30 to 11:00 ET on release day, a few tries only
    for kind, fn in (("cpi", cpi_message), ("jobs", jobs_message)):
        for d, ref in CAL[kind]:
            key = f"data:{kind}:{d}"
            if d != today_et or key in done:
                continue
            if not ((now_et.hour, now_et.minute) >= (8, 31) and now_et.hour < 11):
                continue
            tries = st.get("bls_tries", {}).get(key, 0)
            if tries >= 6:  # BLS free API allows ~25 calls a day; stay well under
                continue
            last = st.get("bls_last", {}).get(key, 0)
            if time.time() - last < 240:
                continue
            st.setdefault("bls_tries", {})[key] = tries + 1
            st.setdefault("bls_last", {})[key] = time.time()
            try:
                msg = fn(ref)
            except Exception as e:
                log("BLS failed:", kind, e)
                msg = None
            if msg:
                posts.append((key, msg))
    return posts


def main():
    st = load_state()
    now = datetime.now(ZoneInfo("UTC"))
    if PREVIEW:
        # Show this week's post and the latest CPI/jobs numbers as they'd look
        st = {}
        fake = now.astimezone(SG)
        fake = (fake - timedelta(days=fake.weekday())).replace(hour=8, minute=5)
        if fake < now.astimezone(SG):
            fake += timedelta(days=7)
        for _, text in due_posts(fake.astimezone(ZoneInfo("UTC")), st):
            print("---\n" + text)
        # Latest month BLS has published, shown as it would be posted
        for name, fn in (("CPI", cpi_message), ("jobs report", jobs_message)):
            msg, d = None, now.date().replace(day=1)
            for _ in range(4):
                d = (d - timedelta(days=1)).replace(day=1)
                try:
                    msg = fn(d.strftime("%b %Y"))
                except Exception as e:
                    msg = f"(failed: {e})"
                if msg:
                    break
            print(f"--- latest {name} as it would post ({d:%b %Y}):\n{msg}")
        return
    posts = due_posts(now, st)
    if posts:
        import newsbot  # reuse its Telegram sending (bold label, charts, GIFs)
        import alerts
        for key, text in posts:
            media = key.startswith("data:")  # numbers can get a GIF; calendar posts stay text
            if key.startswith("data:") and not alerts.breaking_room(st):
                log("data post skipped, today's 2 breaking posts are used (it goes in the US Open brief):", key)
                st.setdefault("events_done", []).append(key)
                continue
            src = ("BLS", "https://www.bls.gov/news.release/" + ("cpi.nr0.htm" if ":cpi:" in key else "empsit.nr0.htm"))
            if newsbot.send(text, media=media, source=src if key.startswith("data:") else None):
                log("posted event:", key)
                if key.startswith("data:"):
                    alerts.use_breaking(st)
                st.setdefault("events_done", []).append(key)
                if key.startswith("data:"):  # news sites' takes on the same numbers don't post again
                    st.setdefault("topics", {})["jobs" if ":jobs:" in key else "inflation"] = time.time()
            time.sleep(3)
        st["events_done"] = st.get("events_done", [])[-200:]
    save_state(st)


if __name__ == "__main__":
    main()
