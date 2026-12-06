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
