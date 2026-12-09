"""Checks which candidate sources answer from GitHub Actions (never posts)."""
import json, os, sys, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
      "Accept": "application/json, text/xml, */*"}
URLS = sys.argv[1:] or [
 "https://www.federalreserve.gov/feeds/press_all.xml",
 "https://www.bls.gov/feed/bls_latest.rss",
 "https://apps.bea.gov/rss/rss.xml",
 "https://www.mas.gov.sg/rss/news",
 "https://www.mas.gov.sg/api/v1/search?q=*&rows=5&fq=mas_mediatype_s:%22News%22&sort=mas_date_tdt%20desc",
 "https://api.sgx.com/announcements/v1.1/?periodstart=20261204_160000&periodend=20261206_155959&pagestart=0&pagesize=20",
 "https://news.google.com/rss/search?q=when:1d+site:theedgesingapore.com&hl=en-SG&gl=SG&ceid=SG:en",
 "https://news.google.com/rss/search?q=when:1d+site:reuters.com+markets&hl=en-US&gl=US&ceid=US:en",
 "https://finance.yahoo.com/news/rssindex",
 "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPC&region=US&lang=en-US",
 "https://www.cpf.gov.sg/member/infohub/news/rss",
 "https://news.google.com/rss/search?q=when:7d+(T-bill+OR+%22Singapore+Savings+Bond%22)+site:businesstimes.com.sg&hl=en-SG&gl=SG&ceid=SG:en",
 "https://query1.finance.yahoo.com/v8/finance/chart/SGD=X?range=5d&interval=1d",
 "https://query1.finance.yahoo.com/v8/finance/chart/D05.SI?range=5d&interval=1d",
 "https://query1.finance.yahoo.com/v7/finance/quote?symbols=D05.SI,O39.SI",
 "https://www.sec.gov/news/pressreleases.rss",
]
for u in URLS:
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20) as r:
            b = r.read()
        print("OK ", r.status, len(b), u[:110], "|", b[:160].decode("utf-8", "replace").replace("\n", " "))
        if os.environ.get("DUMP"):  # print readable text of the page
            import re as _re
            t = b.decode("utf-8", "replace")
            t = _re.sub(r"(?s)<(script|style)[^>]*>.*?</\\1>", " ", t)
            t = _re.sub(r"<[^>]+>", " ", t)
            print(_re.sub(r"\s+", " ", t)[:40000])
    except Exception as e:
        print("ERR", u[:110], "|", str(e)[:120])
