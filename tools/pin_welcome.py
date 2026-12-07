"""Posts the welcome message to the channel and pins it (run once)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json, urllib.parse, urllib.request
import newsbot
TEXT = """<b>📌 Welcome to Steady Investor SG</b>

Market news for Singapore investors who hold SG and US stocks, in plain English.

• 8:00 AM Morning Brief
• 12:30 PM SG Midday
• 5:30 PM SG Close
• US Open, 15 minutes after the bell
• Saturday 9:00 AM Weekly Wrap
• Breaking news only when it really matters

All times are Singapore time.

Follow us:
📸 <a href="https://www.instagram.com/steadyinvestor.sg">Instagram</a>
👍 <a href="https://www.facebook.com/share/1ddVwBYSxP/">Facebook</a>
🎵 <a href="https://www.tiktok.com/@steadyinvestorsg">TikTok</a>

General information only, not financial advice."""
url = f"https://api.telegram.org/bot{newsbot.TOKEN}/"
def call(m, p):
    with urllib.request.urlopen(url + m, data=urllib.parse.urlencode(p).encode(), timeout=30) as r:
        return json.load(r)
# Edit the pinned welcome post in place if there is one (no new notification);
# otherwise post a new one and pin it.
pinned = call("getChat", {"chat_id": newsbot.CHANNEL}).get("result", {}).get("pinned_message")
if pinned and "Welcome to Steady Investor SG" in pinned.get("text", ""):
    r = call("editMessageText", {"chat_id": newsbot.CHANNEL, "message_id": pinned["message_id"], "text": TEXT,
                                 "parse_mode": "HTML", "disable_web_page_preview": "true"})
    print("edited pinned post:", r.get("ok"))
else:
    r = call("sendMessage", {"chat_id": newsbot.CHANNEL, "text": TEXT, "parse_mode": "HTML",
                             "disable_web_page_preview": "true"})
    print("sent:", r.get("ok"))
    print("pinned:", call("pinChatMessage", {"chat_id": newsbot.CHANNEL, "message_id": r["result"]["message_id"],
                                             "disable_notification": "true"}).get("ok"))
