"""Shows what the bot sees on the mirrored Telegram channel (never posts)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import newsbot, alerts, verify
items = newsbot.fetch_telegram("daytradingIG")
print(len(items), "posts parsed")
seen = newsbot.load_seen() or set()
for it in items:
    ok_f, why = verify.fresh(it)
    print("---", it["id"], it["date"], "| seen:", it["id"] in seen or ("t:" + newsbot.norm(it["title"])) in seen,
          "| focus:", alerts.in_focus(it["title"]), "| fresh:", ok_f, why)
    print("   ", it["title"][:150])

# Raw page check: how many posts are on the page, and how many have text.
import urllib.request, re
page = urllib.request.urlopen(urllib.request.Request("https://t.me/s/daytradingIG", headers=newsbot.UA), timeout=20).read().decode("utf-8", "replace")
blocks = page.split('class="tgme_widget_message_wrap')[1:]
print("\nRAW: page bytes", len(page), "| post blocks", len(blocks),
      "| with text", sum('tgme_widget_message_text' in b for b in blocks))
for b in blocks[-8:]:
    post = re.search(r'data-post="([^"]+)"', b)
    when = re.search(r'datetime="([^"]+)"', b)
    kinds = [k for k in ("photo_wrap", "video_player", "message_text", "grouped", "document", "poll") if k in b]
    print("RAW:", post and post.group(1), when and when.group(1), kinds)
if not blocks:
    print("RAW head:", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))[:800])
