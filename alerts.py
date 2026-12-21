"""Pick the news that matters to investors and write it as a short alert:

    JUST IN: 🇺🇸 Fed holds rates steady, signals two cuts next year.

score() rates a headline; anything under MIN_SCORE is skipped.
"""
import re

MIN_SCORE = 5

WEIGHTS = [
    # big-picture market movers
    (5, r"\bfed\b|\bfomc\b|powell|bessent|rate cuts?\b|rate hikes?\b|interest rates?|inflation|\bcpi\b|\bppi\b|"
        r"\bpce\b|jobs report|payrolls|unemployment|\bgdp\b|recession|treasury|bond yields?|treasury yields?|"
        r"tariffs?|trade (war|deal)|sanctions|\bopec\b|debt ceiling|shutdown|stimulus|default|central bank|rate decision"),
    (2, r"s&p 500|\bnasdaq\b|\bdow\b|bitcoin|\bcrypto|\bgold\b|\boil\b|crude|\bdollar\b|\byen\b|"
        r"record (high|low)|all-time (high|low)|sell-?off|\brally\b|plunges?|soars?|surges?|tumbles?|crash|"
        r"jumps?|sinks?|slumps?|spikes?"),
    (2, r"earnings|profit|results|revenue|beats|misses|guidance|outlook|acquir|acquisition|merger|takeover|to buy\b|"
        r"bankrupt|chapter 11|layoffs|job cuts|\bipo\b|\bsec\b|antitrust|"
        r"downgrade|upgrade|stock split|buyback|dividend cut|halts?|probe|lawsuit"),
    (1, r"apple|microsoft|nvidia|amazon|alphabet|google|\bmeta\b|tesla|berkshire|jpmorgan|broadcom|"
        r"openai|\bchina\b|white house|trump|congress|senate"),
    (1, r"\$\s?\d[\d.,]*\s?(billion|trillion|bn|tn)\b|\d+(\.\d+)?%"),
    # CEO / founder news and scandals: a famous boss + a scandal word scores 5+
    (2, r"jensen huang|elon musk|tim cook|zuckerberg|satya nadella|sundar pichai|andy jassy|jamie dimon|"
        r"warren buffett|sam altman|lisa su|greg abel|\bceo\b|founder|chairman"),
    (3, r"\baffair\b|scandal|resigns?|steps? down|\bfired\b|ousted|arrested|charged|indicted|fraud|"
        r"investigation|misconduct|\bdies\b|\bdead\b|health scare|accounting irregularit"),
    # US-only channel (Ken 2026-12-12): Singapore stories score low
    (-6, r"singapore|\bsgx\b|straits times index|\bsti\b|\bmas\b|\bdbs\b|\bocbc\b|\buob\b|singtel|"
        r"capitaland|keppel|sembcorp|\bsats\b|singapore airlines|wilmar|genting singapore|"
        r"city developments|\breits?\b.*singapore|temasek|\bgic\b"),
    # clickbait, opinion, sponsored research: push down
    (-4, r"^(why|how|what|is|are|can|will|should)\b|\bexplain|\banalysis\b|\?|best stocks?|should you|no-brainer|to buy now|here'?s why|what to (know|watch|expect)|"
         r"how to\b|lessons|strategic business report|market (size|report)|forecasts? (to|growth)|"
         r"\bcould\b|\bmight\b|opinion|podcast|\bvideo\b|\bwatch\b|live updates?|dividend stocks|"
         r"top picks|live coverage|stock market today|recap|distribution|high-yield|\byield\b|millionaire|retire|passive income|i'?m buying|motley|cramer|\bsponsored\b|"
         r"unlikely|\blikely\b|unwind|stablecoin|holdings|positioning|\bflows?\b|basis trade|term premium|"
         r"\brepo\b|carry trade|strategists?|analysts? (say|see|expect)|economists? (say|see|expect)"),
]

FLAGS = [
    (r"\bfed\b|\bfomc\b|powell|treasury|\bu\.?s\.?\b|american|white house|trump|wall street|"
     r"s&p|nasdaq|\bdow\b|congress|senate|payrolls|jobs report", "🇺🇸"),
    (r"china|chinese|beijing|\bpboc\b|hong kong", "🇨🇳"),
    (r"japan|\bboj\b|\byen\b|tokyo|nikkei", "🇯🇵"),
    (r"\becb\b|europe|euro\b|eurozone|\beu\b|germany|france", "🇪🇺"),
    (r"\buk\b|britain|british|bank of england|london", "🇬🇧"),
    (r"canada|canadian", "🇨🇦"),
    (r"india|indian|rupee", "🇮🇳"),
    (r"singapore|\bsgx\b|\bmas\b", "🇸🇬"),
    (r"bitcoin|crypto|ether(eum)?\b", "🪙"),
    (r"\boil\b|crude|\bopec\b", "🛢"),
]


def clean(title):
    t = re.sub(r"\s+[-|–]\s+(Bloomberg(\.com)?|Reuters|CNBC|MarketWatch|Yahoo Finance)\s*$", "", title)
    t = re.sub(r"^\W*(JUST IN|BREAKING|NEW)\s*[:\-]\s*", "", t, flags=re.I)   # their prefix
    t = re.sub(r"^[\W_]+", "", t).strip()                                    # leading emoji
    return t


def score(title, price_confirmed=False):
    t = title.lower()
    return sum(w for w, pat in WEIGHTS if re.search(pat, t)) + (2 if price_confirmed else 0)


def format_alert(title):
    t = clean(title)
    low = t.lower()
    flag = next((f for pat, f in FLAGS if re.search(pat, low)), "")
    if t and t[-1] not in ".!":
        t += "."
    return f"JUST IN: {flag + ' ' if flag else ''}{t}"


def words(title):
    return set(re.findall(r"[a-z0-9$]{4,}", clean(title).lower()))


def same_story(a, b):
    wa, wb = words(a), words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


# ---- Same story from different outlets (Ken 2026-12-10: CNBC and Bloomberg
# both had "Nvidia CEO salary cut to $1" and both posted). One story = one post
# within 24 hours, whatever the source or wording.
STOP = set("""this that with from after amid over into says said will have been their about than more
most just also when what which while they them were your news today report reports update live
bloomberg reuters cnbc marketwatch yahoo finance times straits business""".split())


def key_tokens(text):
    t = clean(text).lower().replace("’", "'")
    t = re.sub(r"'s\b", "", t)
    toks = set()
    for w in re.findall(r"\$?\d[\d.,]*\s?(?:billion|million|trillion|bn|m|k|%)?|[a-z][a-z&-]{3,}", t):
        w = w.strip(" ,.")
        if w in STOP:
            continue
        if re.match(r"[a-z]", w) and w.endswith("s") and len(w) > 4 and not w.endswith("ss"):
            w = w[:-1]  # salaries/salary, cuts/cut
        toks.add(w.replace("salarie", "salary"))
    return toks


def dup_candidates(title, recent):
    """(definitely duplicate?, maybe-duplicates for an AI check)."""
    k = key_tokens(title)
    maybe = []
    for r in recent:
        kr = key_tokens(r)
        if not k or not kr:
            continue
        shared = k & kr
        if len(shared) / min(len(k), len(kr)) >= 0.6 or len(shared) >= 4:
            return True, []
        if len(shared) >= 2:
            maybe.append(r)
    return False, maybe


TOPICS = r"bitcoin|crypto|ether(eum)?|gold|oil|crude|\bfed\b|powell|treasury|tariffs?|jobs (report|data|numbers|market)|(shed|added|lost|adds|sheds|loses) [0-9,]* ?jobs|payrolls|unemployment|\bcpi\b|" \
         r"inflation|\byen\b|\bdollar\b|nvidia|apple|microsoft|amazon|alphabet|google|meta|tesla|" \
         r"salesforce|dollar general|kroger|hormel|netapp|lowe'?s|stellantis|bessent|china"


def topic(title):
    """Main subject, so one story (e.g. Bitcoin falling) posts once, not five times."""
    m = re.search(TOPICS, clean(title).lower())
    if not m:
        return ""
    t = m.group(0)
    if re.search(r"jobs|payrolls|unemployment", t):
        return "jobs"
    if t == "cpi":
        return "inflation"
    return t.replace("crude", "oil").replace("crypto", "bitcoin")


def format_mirror(text):
    """Rewrite another channel's post as our own alert: drop their links,
    hashtags, @mentions and sign-offs, keep the news, add our JUST IN label."""
    lines = []
    for line in text.splitlines():
        if re.search(r"\bjoin\b|subscribe|\bfollow\b|link in bio|promo|sponsored|giveaway", line, re.I):
            continue
        line = re.sub(r"https?://\S+|t\.me/\S+|@\w+|#\w+", "", line).strip()
        if not line:
            continue
        lines.append(line)
    if not lines:
        return ""
    lines[0] = format_alert(lines[0])
    out = "\n\n".join(lines)  # one blank line between paragraphs
    return out if len(out) <= 700 else out[:697].rsplit(" ", 1)[0] + "..."


# Satire / joke posts from mirrored channels (e.g. "inverse Cramer": when Jim
# Cramer says sell, stocks go up). Ken 2026-12-08: still post them, but framed
# clearly as a joke, never as JUST IN news.
SATIRE = re.compile(r"\bcramer\b|\binverse\b|satire|satirical|parody|\bjoke\b|\bjk\b|\blol\b|\blmao\b|"
                    r"\bmeme\b|😂|🤣|🤡|💀", re.I)
MEME_LABEL = "😂 MEME (a joke, not real news):"


EARNINGS = re.compile(r"\b(earnings|quarterly (results|profit|revenue|sales)|q[1-4] (results|earnings|profit|revenue|sales)|"
                      r"(beats?|miss(es|ed)?|tops?|topped) (estimates|expectations|forecasts)|results|net (profit|income)|"
                      r"profit (rises?|rose|falls?|fell|jumps?|drops?|surges?|plunges?)|revenue (rises?|rose|falls?|fell|jumps?|grew)|"
                      r"\beps\b|guidance|dpu)\b", re.I)


# Ken 2026-12-11: no posts about random/smaller stocks (e.g. "Edison International
# names Steven Powell as next CEO"). Company stories only for household names.
BIG = (r"nvidia|apple|microsoft|amazon|alphabet|google|\bmeta\b|facebook|tesla|berkshire|buffett|jpmorgan|"
       r"broadcom|netflix|walmart|eli lilly|visa\b|mastercard|exxon|costco|oracle|\bamd\b|intel\b|boeing|"
       r"disney|coca-cola|mcdonald|starbucks|nike|goldman sachs|bank of america|openai|anthropic|spacex|palantir|"
       r"\$(nvda|aapl|msft|amzn|googl?|meta|tsla|brk|jpm|avgo|nflx|wmt|lly|v|ma|xom|cost|orcl|amd|intc|ba|dis|pltr)\b|"
       r"jensen huang|elon musk|tim cook|zuckerberg|"
       r"nadella|pichai|jassy|jamie dimon|sam altman|lisa su")
MARKET = (r"stocks|\bmarkets?\b|s&p|nasdaq|\bdow\b|wall street|\bsti\b|\bfed\b|fomc|jerome powell|\bmas\b|"
          r"treasury|inflation|\bcpi\b|jobs report|payrolls|recession|tariff|trump|white house|congress|"
          r"bitcoin|crypto|\boil\b|\bgold\b|opec|economy|\bgdp\b|trillion|banks\b|tech (stocks|sector|giants)")
SG = r"singapore|\bsgx\b|straits times|\bsti\b|\bmas\b|\bdbs\b|\bocbc\b|\buob\b|temasek|\bsgd\b|singtel|capitaland|\breits?\b"
COMPANY = (r"\bceo\b|chief executive|chairman|founder|names .* (as )?(next|new)|appoint|successor|steps? down|"
           r"resign|retire|\bshares\b|\$[a-z]{1,5}\b|\binc\b|\bcorp\b|\bco\.|international|holdings|group\b")


def is_minor_company(title, sp500_hit=False):
    """A story about one ordinary company: skip unless it's a household name
    or the story is about the whole market."""
    t = clean(title).lower()
    if re.search(BIG, t) or re.search(MARKET, t):
        return False
    return bool(sp500_hit or re.search(COMPANY, t))


def is_earnings(text):
    return bool(EARNINGS.search(text or ""))


def looks_satire(text):
    return bool(SATIRE.search(text or ""))


def format_meme(text):
    """Ken 2026-12-14: memes go out plain, no "joke" label (it sounds bot-like)."""
    out = format_mirror(text)
    return re.sub(r"^JUST IN:\s*", "", out) if out else ""


def to_html(text):
    """Telegram HTML: bold JUST IN label, everything else escaped."""
    import html as _html
    body = _html.escape(text, quote=False)
    if body.startswith(MEME_LABEL):
        return f"<b>{MEME_LABEL}</b>" + body[len(MEME_LABEL):]
    if re.match(r"^(📅|⏰)", body):  # calendar posts: bold the title line
        first, _, rest = body.partition("\n")
        return f"<b>{first}</b>" + (("\n" + rest) if rest else "")
    return re.sub(r"^((?:🟢🟢🟢|🔴🔴🔴|🟡🟡🟡) )?JUST IN:", r"\1<b>JUST IN:</b>", body)


def with_context(alert, quote_line):
    """Add a second paragraph with live numbers, e.g.
    'Bitcoin is down -11.8% today at $51,920.'"""
    return f"{alert}\n\n{quote_line}" if quote_line else alert


# Ken's channel covers the US and Singapore markets only.
FOCUS = (r"\bu\.?s\.?\b|united states|american|america|wall street|\bfed\b|fomc|powell|treasury|"
         r"white house|trump|congress|senate|s&p|nasdaq|\bdow\b|nyse|\bsec\b|payrolls|jobs report|"
         r"bessent|warsh|bitcoin|crypto|ether|gold|\boil\b|crude|opec|\bdollar\b|"
         r"\bus\b")
OTHER = (r"india|indian|rupee|sensex|nifty|thai|thailand|\bbot\b|indonesia|malaysia|philippine|vietnam|"
         r"korea|korean|kospi|japan|japanese|nikkei|\bboj\b|\byen\b|china|chinese|pboc|hong kong|hang seng|"
         r"taiwan|australia|\brba\b|new zealand|europe|euro\b|eurozone|\becb\b|germany|german|france|"
         r"french|italy|spain|\buk\b|britain|british|bank of england|ftse|canada|canadian|mexico|brazil|"
         r"argentina|turkey|south africa|nigeria|russia|ukraine|saudi|israel|iran|switzerland|swiss|norway|"
         r"sweden|nordic|denmark|poland")


# Too niche for the channel (Ken 2026-12-08, e.g. "Australian dollar dropped to
# 85 Singapore cents after Australia's central bank kept rates steady"):
# currency crosses and foreign central banks other than the Fed and MAS.
# They still post if the same headline is about US/SG stocks or the Fed/MAS.
NICHE = (r"australian dollar|aussie|\baud\b|kiwi|ringgit|rupiah|rupee|\byuan\b|renminbi|\byen\b|\bwon\b|baht|peso|"
         r"\beuro\b|sterling|\bpound\b|swiss franc|loonie|singapore cents|(singapore|sing) dollar|singdollar|\bsgd\b|"
         r"\bforex\b|\bfx\b|currenc|exchange rate|"
         r"\brba\b|reserve bank of (australia|new zealand|india)|\brbnz\b|\brbi\b|\becb\b|\bboj\b|bank of (japan|england|canada|korea|thailand)|"
         r"\bboe\b|\bpboc\b|bank negara|bank indonesia|\bsnb\b|swiss national bank|norges|riksbank|lagarde|\bueda\b|"
         r"(australia|japan|europe|uk|britain|canada|china|india|korea|new zealand)\S* (central bank|interest rates?)")
CORE = (r"\bfed\b|fomc|powell|\bmas\b|monetary authority|s&p|nasdaq|\bdow\b|wall street|\bsti\b|"
        r"straits times index|\bsgx\b|\bstocks?\b|\bshares\b|bitcoin")


def is_niche(title):
    t = clean(title).lower()
    return bool(re.search(NICHE, t)) and not re.search(CORE, t)


def in_focus(title, sp500_hit=False):
    """True for US or Singapore market news. Stories mainly about other
    countries are skipped unless they also involve the US or Singapore."""
    t = clean(title).lower()
    if is_niche(t) or re.search(r"\bfutures?\b", t) or re.search(SG, t):  # US-only channel  # Ken 2026-12-10: no futures news
        return False
    if re.search(FOCUS, t) or sp500_hit:
        return True
    return not re.search(OTHER, t)


SCANDAL = re.compile(r"\baffair\b|scandal|arrested|charged|indicted|fraud|misconduct|\bdies\b|\bdead\b|"
                     r"resigns?|steps? down|\bfired\b|ousted|health scare", re.I)


def is_scandal(title):
    """Stories that do real damage if wrong: a Telegram post needs a major outlet to confirm."""
    return bool(SCANDAL.search(title))


# Bullish / bearish marker at the start of each alert (Ken's request):
# 🟢🟢🟢 for good news for investors, 🔴🔴🔴 for bad news, nothing if mixed.
BULL = (r"surg|soar|jump|rall(y|ies|ied)|skyrocket|record high|all-time high|best day|beats?\b|"
        r"tops? (estimates|expectations)|upgrade|rate cuts?|cuts? (interest )?rates|raises? (guidance|outlook|forecast)|"
        r"buys? back|bought back|buyback|stimulus|trade deal|rebound|gains?\b|gained|climb|rises?\b|rose\b|"
        r"\bup \+?\d|\+\d+(\.\d+)?%|approv")
BEAR = (r"crash|plung|plummet|tumbl|\btank|collaps|sell-?off|slump|\bsink|sank|\bdrop|\bfall|\bfell\b|"
        r"\bslid|slip|declin|\blower\b|\bdown\b|-\d+(\.\d+)?%|recession|layoffs|job cuts|bankrupt|chapter 11|default|"
        r"fraud|scandal|affair|arrest|indict|charged|probe|investigat|lawsuit|sued|resign|steps? down|"
        r"ousted|fired|miss(es|ed)\b|downgrad|cuts? (guidance|outlook|forecast)|rate hikes?|(hike|raise)[sd]? (interest )?rates|"
        r"higher (interest )?rates|tariff|fear|panic|wiped|erased|\bloss|shutdown|warn|halt|"
        r"worr|concern|hack|cyber ?attack|breach|outage|war\b|attack|threat|weak|slowdown|struggl|risk|"
        r"bubble|turmoil|volatil|plunge|selling|losses|deficit|downturn|cut jobs")
# things that are bad when they go UP (and good when they go down)
INVERSE = r"inflation|\bcpi\b|\bppi\b|prices|unemployment|jobless|bond yields?|treasury yields?|\bvix\b|fear index"
UP = r"ris|rose|jump|surg|spik|climb|hotter|higher|accelerat|soar|hits"
DOWN = r"fall|fell|cool|eas|slow|drop|lower|declin|sank"


def mood(text):
    """Ken 2026-12-11: bad news must never get green. Any bad word wins;
    green only when the story is clearly good with nothing bad in it."""
    t = text.lower()
    # "shutdown averted", "to avoid a 35% tariff": a bad thing that did NOT happen isn't bad news
    t = re.sub(r"\b(avert(ed|s)?|avoid(ed|s)?|prevent(ed|s)?|end(ed|s)?|lift(ed|s)?|eas(e|ed|es)|without|no)\s+(an?\s+|the\s+)?"
               r"(\w+\s+){0,2}(shutdown|tariffs?|recession|default|crash|strike|war|ban|sanctions?)\b", " ", t)
    t = re.sub(r"\b(shutdown|tariffs?|recession|default|crash|strike|war|ban|sanctions?)\s+(was\s+|is\s+)?"
               r"(averted|avoided|ended|lifted|eased|called off)\b", " ", t)
    bull = len(re.findall(BULL, t))
    bear = len(re.findall(BEAR, t))
    inv_good = inv_bad = 0
    for sent in re.split(r"[.\n]", t):
        if re.search(INVERSE, sent):
            if re.search(UP, sent):
                inv_bad += 1
            elif re.search(DOWN, sent):
                inv_good += 1
                bear = max(0, bear - len(re.findall(BEAR, sent)))  # "inflation fell" is good news
    bad, good = bool(inv_bad or bear), bool(bull or inv_good)
    # Ken 2026-12-14: neutral or mixed (could be good or bad) = 🟡🟡🟡;
    # a story with any bad sign is never green.
    if bad and not good:
        return "🔴🔴🔴"
    if good and not bad:
        return "🟢🟢🟢"
    return "🟡🟡🟡"


def with_mood(text):
    """Puts the marker in front of a JUST IN alert. Calendar posts and
    reminders (📅 ⏰) stay as they are."""
    if re.match(r"^(📅|⏰|🟢|🔴|🟡|😂)", text):
        return text
    m = mood(text)
    return f"{m} {text}" if m else text


# ---- Breaking news budget (Ken's spec: no more than 2 a day, big news only) ----
import json as _json, os as _os, time as _time
_CFG = _json.load(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "config.json")))
BREAKING_PER_DAY = int(_CFG.get("breaking_per_day", 2))


def _sg_day():
    return _time.strftime("%Y-%m-%d", _time.gmtime(_time.time() + 8 * 3600))


def breaking_room(st):
    b = st.get("breaking") or {}
    used = b.get("n", 0) if b.get("day") == _sg_day() else 0
    return max(0, BREAKING_PER_DAY - used)


def use_breaking(st):
    b = st.get("breaking") or {}
    if b.get("day") != _sg_day():
        b = {"day": _sg_day(), "n": 0}
    b["n"] += 1
    st["breaking"] = b


# Facts only: Ken is not a licensed adviser, so no recommendation language
ADVICE = re.compile(r"\b(strong buy|buy rating|sell rating|hold rating|rated (a )?(buy|sell|hold)|is a (buy|sell)|"
                    r"time to (buy|sell)|should (you )?(buy|sell)|stocks? to (buy|sell)|(buy|sell) (now|the dip)|"
                    r"accumulate|undervalued|overvalued|target price|price target|top picks?|"
                    r"outperform|underperform|overweight|underweight)\b", re.I)


def is_advice(text):
    return bool(ADVICE.search(text))


GREETING = re.compile(r"^\W*(happy [\w' -]{2,30}?,? (every(one|body)|all|folks|guys)|happy (mon|tues|wednes|thurs|fri)day|good morning|gm)\b[\w ,.!]{0,25}$", re.I)
DAY_EMOJI = {"monday": "☕", "tuesday": "📈", "wednesday": "🐪", "thursday": "💪", "friday": "🍻"}


def greeting(text):
    """daytradingIG's "Happy Friday, everyone." posts (they come with a heat map).
    Returns our own caption, or "" if the post isn't a greeting (Ken 2026-12-18)."""
    t = (text or "").strip()
    if not GREETING.match(t):
        return ""
    m = re.search(r"happy (\w+day)\b", t, re.I)
    if m:
        day = m.group(1).lower()
        return f"Happy {day.title()}, everyone! {DAY_EMOJI.get(day, '👋')}"
    m = re.search(r"happy ([\w' -]{2,30}?),? (every(one|body)|all|folks|guys)", t, re.I)
    if m:  # e.g. "Happy Santa Rally, everyone." (Ken 2026-12-21)
        what = m.group(1).strip()
        emoji = "🎅" if re.search(r"santa|christmas|xmas", what, re.I) else "🎉"
        return f"Happy {what[:1].upper() + what[1:]}, everyone! {emoji}"
    return "Good morning, everyone! ☀️"
