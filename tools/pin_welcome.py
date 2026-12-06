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

General information only, not financial advice."""
url = f"https://api.telegram.org/bot{newsbot.TOKEN}/"
def call(m, p):
    with urllib.request.urlopen(url + m, data=urllib.parse.urlencode(p).encode(), timeout=30) as r:
        return json.load(r)
r = call("sendMessage", {"chat_id": newsbot.CHANNEL, "text": TEXT, "parse_mode": "HTML"})
print("sent:", r.get("ok"))
mid = r["result"]["message_id"]
print("pinned:", call("pinChatMessage", {"chat_id": newsbot.CHANNEL, "message_id": mid, "disable_notification": "true"}).get("ok"))
