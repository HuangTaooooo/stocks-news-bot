"""Tell Ken when something scheduled fails.

1. Opens (or comments on) a GitHub issue in this repo. GitHub emails the repo
   owner about new issues, so Ken gets an email and a phone notification if
   he has the GitHub app.
2. If the repo secret ADMIN_CHAT_ID is set (Ken's own Telegram chat id with
   the bot), also sends him a private Telegram message.
3. Always appends a line to errors.log in the repo.
"""
import json, os, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("GITHUB_REPOSITORY", "HuangTaooooo/stocks-news-bot")
GH = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", "")


def _gh(method, path, body=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}{path}", method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {GH}", "Accept": "application/vnd.github+json",
                                          "User-Agent": "stocks-news-bot"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def alert(title, body):
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    try:
        with open(os.path.join(HERE, "errors.log"), "a") as f:
            f.write(f"{stamp} {title}\n")
    except Exception:
        pass
    print("ALERT:", title, flush=True)
    if GH:
        try:
            open_issues = _gh("GET", "/issues?state=open&labels=bot-failure&per_page=50")
            same = next((i for i in open_issues if i["title"] == title), None)
            if same:
                _gh("POST", f"/issues/{same['number']}/comments", {"body": f"Happened again at {stamp}.\n\n{body}"})
            else:
                _gh("POST", "/issues", {"title": title, "body": f"{stamp}\n\n{body}", "labels": ["bot-failure"]})
        except Exception as e:
            print("could not open GitHub issue:", e, flush=True)
    admin = os.environ.get("ADMIN_CHAT_ID", "").strip()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if admin and token:
        try:
            data = urllib.parse.urlencode({"chat_id": admin, "text": f"⚠️ Bot problem: {title}\n{stamp}"}).encode()
            urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=20)
        except Exception as e:
            print("could not DM admin:", e, flush=True)
