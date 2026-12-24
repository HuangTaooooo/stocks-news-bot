#!/usr/bin/env python3
"""Plain-English filter and rewriter for alerts.

Uses Google's Gemini API (free tier, repo secret GEMINI_API_KEY) to:
  1. skip headlines a regular investor wouldn't understand or care about
     (analysis, predictions, niche market plumbing, jargon), and
  2. rewrite the rest as one short, simple sentence.
Safety: the rewrite may not add any number that wasn't in the headline.
Without a key (or if Gemini fails), simple word swaps make the headline
plainer ("rout" -> "sell-off", "25 basis points" -> "0.25%"), and anything
still full of jargon or analysis words is skipped.

  python3 plain.py "headline"    # test one headline
"""
import json, os, re, sys, urllib.error, urllib.request

TOKEN = os.environ.get("GEMINI_API_KEY", "")
MODELS = [os.environ.get("PLAIN_MODEL", "gemini-3.5-flash-lite"), "gemini-flash-lite-latest", "gemini-flash-latest"]
URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

SWAPS = [  # jargon -> everyday words
    (r"\b(\d+) basis points?\b|\b(\d+) ?bps\b", lambda m: f"{int(m.group(1) or m.group(2)) / 100:g}%"),
    (r"\brout\b", "sell-off"), (r"\bslump(s|ed)?\b", "drop"),
    (r"\bhawkish\b", "leaning toward higher rates"), (r"\bdovish\b", "leaning toward rate cuts"),
    (r"\bguidance\b", "forecast"), (r"\boutlook\b", "forecast"), (r"\by/y\b|\byoy\b", "from a year ago"),
    (r"\bq/q\b", "from last quarter"), (r"\bm/m\b", "from last month"), (r"\bEPS\b", "profit per share"),
    (r"\bbps\b", "basis points"), (r"\bbn\b", "billion"), (r"\btn\b", "trillion"),
    (r"\bequities\b", "stocks"), (r"\bbourse\b", "stock market"), (r"\bgreenback\b", "US dollar"),
]

JARGON = re.compile(
    r"unlikely|\blikely\b|\bmay\b|poised|set to\b|\bseen\b|\bbets?\b|weighs?|\beyes?\b|unwind|[+-]\d+(\.\d+)?k\b|ringgit|singdollar|yuan|rupiah|baht|\bwon\b|peso|"
    r"stablecoin|holdings|positioning|\bflows?\b|basis trade|curve|steepen|flatten|term premium|\brepo\b|"
    r"liquidity|duration|carry trade|strategists?|analysts?|economists?|according to|hedge|spreads?\b|"
    r"tightening|easing cycle|dovish|hawkish|issuance|tranche|convertible|"
    r"\bnotes?\b|coupon|derivatives?|options? (market|traders)|implied|\bfx\b|basis points|"
    r"\bvs\.?\b|\bamid\b|despite|\bkey\b|\bwhat\b|\bwhy\b|\bhow\b", re.I)

PROMPT = """You pick and write posts for a Telegram channel read by ordinary retail investors in the US and Singapore.

Given one news headline, decide if a regular person would instantly understand it AND care.
POST only clear, concrete events: big stock/index/crypto moves, crashes, records, earnings beats or misses,
Fed/central bank rate decisions, inflation or jobs numbers, big deals, bankruptcies, layoffs,
government actions that hit markets, and ANY news about famous CEOs of big companies (Jensen Huang, Elon Musk,
Tim Cook, etc.): scandals, affairs, lawsuits, testimony, exits, health. Readers love those, always POST them.
SKIP anything about futures (stock index, oil, gold or any other futures), currency moves (Australian dollar, yen, euro, Singapore dollar, etc.), other countries' central banks
(anything that is not the US Fed or Singapore's MAS), minor foreign economic data, analysis, opinions, predictions ("unlikely", "could", "may"), explainers, niche market plumbing
(stablecoin reserves, bond curve, repo, flows, positioning), and anything a beginner would find confusing.

If POST, rewrite it as ONE short plain-English sentence (max 18 words, bite-size, never article-like) a beginner understands:
say what happened, using everyday words (e.g. "rout" -> "sell-off", "25 basis points" -> "0.25%").
Keep company names, $TICKERS and numbers exactly. Do NOT add any fact, number, name or reason that is not in the headline.
No emoji, no hashtags, no links, no "JUST IN".
Never keep vague teaser wording ("its next one", "this could", "here's why"). If the headline is a teaser that
does not clearly say what happened, SKIP it.

Reply with JSON only: {"post": true or false, "text": "..."}"""


def nums(s):
    return set(re.findall(r"\d+(?:\.\d+)?", s.replace(",", "")))


def simplify(title):
    for pat, rep in SWAPS:
        title = re.sub(pat, rep, title, flags=re.I)
    return title


def rule_check(title):
    easy = simplify(title)
    if JARGON.search(easy):
        return False, title, "jargon/analysis words"
    return True, easy, "word swaps"


def judge(title):
    """Returns (post?, text, how)."""
    if not TOKEN:
        return rule_check(title)
    res = None
    for model in MODELS:
        body = json.dumps({"model": model, "temperature": 0, "max_tokens": 2000,
                           "reasoning_effort": "low",
                           "messages": [{"role": "system", "content": PROMPT},
                                        {"role": "user", "content": title}]}).encode()
        req = urllib.request.Request(URL, data=body, headers={
            "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        raw = b""
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                raw = r.read()
            out = json.loads(raw)["choices"][0]["message"]["content"]
            res = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
            break
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError):
                raw = e.read()
            print("plain-English model failed:", model, str(e)[:120], raw[:200], file=sys.stderr)
    if res is None:
        return rule_check(title)
    if not res.get("post"):
        return False, title, "model: too niche/confusing"
    text = (res.get("text") or "").strip().strip('"')
    if not text or len(text) > 220:
        return rule_check(title)
    if not nums(text) <= nums(title) | nums(simplify(title)):   # self-check: no invented numbers
        return rule_check(title)
    return True, text, "Gemini rewrite"


SATIRE_PROMPT = """You check posts from a meme-heavy stock trading Telegram channel before we repost them.
Answer whether the post is satire, a joke, a meme, sarcasm or a running gag rather than straight news.
Examples of jokes: "inverse Cramer" posts (Jim Cramer says sell, so stocks go up), made-up quotes for laughs,
exaggerated or absurd claims, posts mocking a person or company.
Reply with JSON only: {"satire": true or false}"""


def is_satire(text):
    """True/False from Gemini; None if no key or the model failed."""
    if not TOKEN:
        return None
    for model in MODELS:
        body = json.dumps({"model": model, "temperature": 0, "max_tokens": 500, "reasoning_effort": "low",
                           "messages": [{"role": "system", "content": SATIRE_PROMPT},
                                        {"role": "user", "content": text[:1500]}]}).encode()
        req = urllib.request.Request(URL, data=body, headers={
            "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                out = json.loads(r.read())["choices"][0]["message"]["content"]
            return bool(json.loads(re.search(r"\{.*\}", out, re.S).group(0)).get("satire"))
        except Exception as e:
            print("satire check failed:", model, str(e)[:120], file=sys.stderr)
    return None


SAME_PROMPT = """You check a news channel for repeats. Given a NEW headline and a list of headlines
already posted in the last 24 hours, answer whether the NEW one reports the same story or event as any of them
(even if from a different outlet, worded differently, or with a few extra details). Follow-ups and updates on the
same ongoing story ARE the same story (e.g. "Trump signs spending bill to prevent shutdown" then "Shutdown averted,
Trump to meet Xi"). Only a genuinely big new development (e.g. a shutdown actually starting after talks failed,
a decision after a rumour) is NOT the same story.
Reply with JSON only: {"same": true or false}"""


def same_story_ai(new, posted):
    """True/False from Gemini; None if no key or the model failed."""
    if not TOKEN or not posted:
        return None
    msg = "NEW: " + new + "\n\nPOSTED:\n" + "\n".join("- " + p for p in posted[:25])
    for model in MODELS:
        body = json.dumps({"model": model, "temperature": 0, "max_tokens": 500, "reasoning_effort": "low",
                           "messages": [{"role": "system", "content": SAME_PROMPT},
                                        {"role": "user", "content": msg}]}).encode()
        req = urllib.request.Request(URL, data=body, headers={
            "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                out = json.loads(r.read())["choices"][0]["message"]["content"]
            return bool(json.loads(re.search(r"\{.*\}", out, re.S).group(0)).get("same"))
        except Exception as e:
            print("same-story check failed:", model, str(e)[:120], file=sys.stderr)
    return None


ATTN_PROMPT = """You are the editor of a Telegram channel for ordinary US stock market investors.
Ken, the owner, wants ONLY news that makes people stop scrolling, so readers never feel the channel is spam.
Rate the NEWS from 1 to 10 for how attention-grabbing it is for a typical retail investor.
9-10: Fed rate decision, CPI or jobs report surprise, a market crash or "$1 trillion wiped off stocks", record highs,
  huge new tariffs or a trade war with China, a government shutdown actually STARTING, a scandal, arrest, death or exit
  of a famous CEO (Jensen Huang, Elon Musk...), a giant company's shock news (export ban, huge fine, mega merger).
7-8: big news about Big Tech or the whole market that people will talk about today.
1-6: routine politics (bills signed, shutdown averted, meetings planned), trade talks or deals with smaller countries,
  minor deals, appointments, previews, follow-ups to yesterday's story, anything people would shrug at.
Reply with JSON only: {"score": number}"""


def attention(text):
    """1-10 from Gemini; None if no key or the model failed."""
    if not TOKEN:
        return None
    for model in MODELS:
        body = json.dumps({"model": model, "temperature": 0, "max_tokens": 500, "reasoning_effort": "low",
                           "messages": [{"role": "system", "content": ATTN_PROMPT},
                                        {"role": "user", "content": "NEWS: " + text}]}).encode()
        req = urllib.request.Request(URL, data=body, headers={
            "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                out = json.loads(r.read())["choices"][0]["message"]["content"]
            return float(json.loads(re.search(r"\{.*\}", out, re.S).group(0)).get("score"))
        except Exception as e:
            print("attention check failed:", model, str(e)[:120], file=sys.stderr)
    return None


REPHRASE_PROMPT = """You repost a post from another stock-market Telegram channel in YOUR OWN words, so it is never a copy.
Rewrite it as ONE short, punchy sentence of at most 18 words: bite-size quick news, never an article.
Keep only the single most important fact (the headline). Drop side details, extra figures, ranges, "roughly",
"could hit", "upon conversion" and anything a beginner would not get at a glance. At most 2 numbers.
Good: "Amazon's $18 billion bet on Anthropic is now worth about $270 billion."
Bad (too long): "Amazon's $18 billion Anthropic investment is valued at roughly $270-280 billion and could hit ~$500B upon full note conversion, while $ANT has gained about $700-800 billion in market value post-IPO."
If the post says someone recommends buying or selling, report it as what THEY said ("Jim Cramer says..."), never as advice from us.
Keep the numbers, $TICKERS and names you use exactly as written. Do NOT add any fact, number or name. No emoji, no hashtags, no links, no "JUST IN", no labels like "meme" or "joke".
Also give the full name of the ONE real person the post is mainly about (e.g. "Eric Trump", "Jim Cramer"), or "" if none.
Reply with JSON only: {"text": "...", "person": "..."}"""


def rephrase(text):
    """(our own wording, main person or ''). Falls back to the original wording."""
    if not TOKEN:
        return short_original(text), ""
    for model in MODELS:
        body = json.dumps({"model": model, "temperature": 0.4, "max_tokens": 800, "reasoning_effort": "low",
                           "messages": [{"role": "system", "content": REPHRASE_PROMPT},
                                        {"role": "user", "content": text[:1500]}]}).encode()
        req = urllib.request.Request(URL, data=body, headers={
            "Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                out = json.loads(r.read())["choices"][0]["message"]["content"]
            res = json.loads(re.search(r"\{.*\}", out, re.S).group(0))
            new = (res.get("text") or "").strip().strip('"')
            person = (res.get("person") or "").strip()
            # self-check: bite-size (Ken 2026-12-19) and no invented numbers
            if new and len(new) <= MAX_LEN and len(nums(new)) <= 3 and nums(new) <= nums(text):
                return new, person
            print("rephrase rejected (too long or new numbers):", model, new[:160], file=sys.stderr)
        except Exception as e:
            print("rephrase failed:", model, str(e)[:120], file=sys.stderr)
    return short_original(text), ""


def cut_short(text):
    """Last resort so a repost is never skipped: the first sentence, cut at a
    word boundary to MAX_LEN characters."""
    first = re.split(r"(?<=[.!?])\s", (text or "").strip().split("\n")[0])[0].strip()
    if len(first) <= MAX_LEN:
        return first
    return first[:MAX_LEN - 1].rsplit(" ", 1)[0].rstrip(",;:-") + "…"


MAX_LEN = 150  # characters: one line on a phone screen, two at most


def short_original(text):
    """Fallback when the rewrite fails: the original's first sentence if it is
    short enough, else "" (the caller then skips the post rather than send an essay)."""
    first = re.split(r"(?<=[.!?])\s", (text or "").strip().split("\n")[0])[0].strip()
    return first if 0 < len(first) <= MAX_LEN else ""


if __name__ == "__main__":
    for h in sys.argv[1:] or ["Crypto rout unlikely to fuel unwind of stablecoin Treasury holdings"]:
        print(h, "=>", judge(h), "| attention:", attention(h))
        print("REPOST AS:", rephrase(h))
