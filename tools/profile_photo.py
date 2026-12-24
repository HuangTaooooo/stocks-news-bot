"""Print a public profile page's title, description and profile picture (base64
thumbnail) so we can confirm it is the right person. Never posts."""
import base64, html, io, re, sys, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}
for u in sys.argv[1:]:
    try:
        page = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20).read().decode("utf-8", "replace")
    except Exception as e:
        print("ERR", u, e); continue
    meta = lambda p: html.unescape((re.search(r'<meta (?:property|name)="%s" content="([^"]*)"' % p, page) or [None, ""])[1])
    subs = re.search(r'"(\d[\d.,]*[KMB]? subscribers)"', page)
    print("PAGE", u, "| title:", meta("og:title"), "| subs:", subs and subs.group(1))
    print("DESC", meta("og:description")[:300])
    img = meta("og:image")
    print("IMG URL", img)
    if img:
        from PIL import Image
        im = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(img, headers=UA), timeout=20).read())).convert("RGB")
        print("IMG SIZE", im.size)
        im.thumbnail((400, 400)); b = io.BytesIO(); im.save(b, "JPEG", quality=75)
        print("IMGB64:" + base64.b64encode(b.getvalue()).decode())
