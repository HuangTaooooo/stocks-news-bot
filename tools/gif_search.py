"""Search GIPHY and print the top results (title, user, mp4) with a small still
frame as base64, so a person's clip can be checked before posting. Never posts."""
import base64, io, json, os, sys, urllib.parse, urllib.request
KEY = os.environ["GIPHY_API_KEY"].strip()
for q in sys.argv[1:]:
    url = "https://api.giphy.com/v1/gifs/search?" + urllib.parse.urlencode(
        {"api_key": KEY, "q": q, "limit": 10, "rating": "pg-13", "lang": "en"})
    data = json.load(urllib.request.urlopen(url, timeout=20)).get("data", [])
    print(f"=== {q}: {len(data)} results")
    for i, d in enumerate(data):
        im = d.get("images", {})
        print(f"GIF {q}#{i} | {d.get('title')} | user={d.get('username')} | {im.get('original', {}).get('mp4')}")
        still = im.get("480w_still", {}).get("url") or im.get("original_still", {}).get("url")
        try:
            from PIL import Image
            raw = urllib.request.urlopen(still, timeout=20).read()
            img = Image.open(io.BytesIO(raw)).convert("RGB"); img.thumbnail((320, 320))
            b = io.BytesIO(); img.save(b, "JPEG", quality=60)
            print(f"STILL {q}#{i}:" + base64.b64encode(b.getvalue()).decode())
        except Exception as e:
            print("no still:", e)
