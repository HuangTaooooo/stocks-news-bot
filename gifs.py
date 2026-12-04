"""Pick a reaction GIF that matches an alert's mood, from GIPHY.

Only strong-mood alerts get a GIF (crashes, surges, record highs, money
printing...). Needs the GIPHY_API_KEY secret; without it this does nothing.
"""
import json, os, random, re, urllib.parse, urllib.request

KEY = os.environ.get("GIPHY_API_KEY", "").strip()

MOODS = [  # (pattern in the alert, GIPHY searches to pick from)
    (r"down (nearly |over |more than )?-?\d{2}(\.\d+)?%|-\d{2}(\.\d+)?%|crash|plunge|plummet|tumble|tank|collapse|wiped out|bloodbath|sell-?off|extreme fear|meltdown",
     ["stock market crash", "this is fine fire", "panic", "money burning", "crying wolf of wall street"]),
    (r"up (nearly |over |more than )?\+?\d{2}(\.\d+)?%|\+\d{2}(\.\d+)?%|soar|surge|skyrocket|best day|record high|all-time high|rall(y|ies)|to the moon|jumps? \+?\d{2}",
     ["stonks", "money rain", "celebration dance", "wolf of wall street money", "to the moon rocket"]),
    (r"rate cut|money print|stimulus|quantitative easing|(buys?|bought) back .*debt|buyback",
     ["money printer go brrr", "printing money", "make it rain money"]),
    (r"rate hike|inflation (rises|jumps|hits|accelerat)|hawkish",
     ["expensive", "shocked face money", "not stonks"]),
    (r"bankrupt|chapter 11|fraud|probe|lawsuit|investigation",
     ["uh oh", "busted", "oh no"]),
]


def pick(text):
    """Returns a GIF URL for strong-mood alerts, else ''."""
    if not KEY:
        return ""
    low = text.lower()
    for pat, queries in MOODS:
        if re.search(pat, low):
            q = random.choice(queries)
            url = ("https://api.giphy.com/v1/gifs/search?" + urllib.parse.urlencode(
                {"api_key": KEY, "q": q, "limit": 20, "rating": "pg", "lang": "en"}))
            try:
                with urllib.request.urlopen(url, timeout=15) as r:
                    data = json.load(r).get("data", [])
            except Exception:
                return ""
            data = [d for d in data[:12] if d.get("images", {}).get("original", {}).get("mp4")]
            if data:
                return random.choice(data)["images"]["original"]["mp4"]
            return ""
    return ""
