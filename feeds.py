"""Step 3 & 4 - collect headlines through RSS / Atom feeds (instead of HTML scraping).

feedparser understands RSS 0.9x/1.0/2.0 AND Atom 0.3/1.0 and gives both the
same shape (entries with title / summary / link / published), so the rest of
the app does not care which format a site uses.
"""
import html
import logging
import re
import time
from calendar import timegm
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import feedparser
import requests

log = logging.getLogger("oil_agent")

UA = "Mozilla/5.0 (compatible; CrudeOilSentimentBot/1.0; educational project)"

# 'filter' = the feed is general business news, so keep only oil-related items.
# Sites without a public feed (Reuters, OPEC) are read through a Google News
# RSS query restricted to that site - still RSS, still polite.
DEFAULT_FEEDS = [
    dict(name="OilPrice.com", url="https://oilprice.com/rss/main",
         home="https://oilprice.com", filter=False),
    dict(name="U.S. EIA - Today in Energy", url="https://www.eia.gov/rss/todayinenergy.xml",
         home="https://www.eia.gov/petroleum/", filter=True),
    dict(name="Investing.com - Commodities", url="https://www.investing.com/rss/news_11.rss",
         home="https://www.investing.com/commodities/crude-oil", filter=True),
    dict(name="CNBC - Energy",
         url="https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=19836768",
         home="https://www.cnbc.com/energy/", filter=True),
    dict(name="MarketWatch - Market Pulse", url="https://feeds.content.dowjones.io/public/rss/mw_marketpulse",
         home="https://www.marketwatch.com/investing/future/cl.1", filter=True),
    dict(name="Reuters Energy (via Google News)",
         url="https://news.google.com/rss/search?q=crude+oil+site:reuters.com+when:2d&hl=en-US&gl=US&ceid=US:en",
         home="https://www.reuters.com/business/energy/", filter=False),
    dict(name="OPEC (via Google News)",
         url="https://news.google.com/rss/search?q=OPEC+oil+when:7d&hl=en-US&gl=US&ceid=US:en",
         home="https://www.opec.org", filter=False),
    dict(name="Yahoo Finance - WTI (CL=F)", url="https://finance.yahoo.com/rss/headline?s=CL=F",
         home="https://finance.yahoo.com/quote/CL=F", filter=False),
]

OIL_WORDS = re.compile(
    r"\b(oil|crude|wti|brent|opec|petroleum|barrel|barrels|refiner\w*|gasoline|diesel|"
    r"energy|shale|lng|pipeline|bpd|tanker\w*|sanction\w*)\b", re.I)


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _entry_time(e):
    t = e.get("published_parsed") or e.get("updated_parsed")
    if not t:
        return None
    return datetime.fromtimestamp(timegm(t), tz=timezone.utc)


def fetch_feed(src: dict, max_items: int = 15, max_age_hours: int = 72):
    """Returns (items, status_dict). Never raises - a broken feed is skipped (Step 10)."""
    status = dict(source=src["name"], url=src["url"], ok=False, format="-",
                  entries=0, kept=0, seconds=0.0, error="")
    start = time.time()
    items = []
    try:
        r = requests.get(src["url"], headers={"User-Agent": UA}, timeout=12)
        r.raise_for_status()
        parsed = feedparser.parse(r.content)
        status["format"] = parsed.version or "unknown"      # rss20, atom10, ...
        if parsed.bozo and not parsed.entries:
            raise ValueError(f"Feed could not be parsed: {parsed.bozo_exception}")
        status["entries"] = len(parsed.entries)
        cutoff = time.time() - max_age_hours * 3600
        for e in parsed.entries:
            title = _clean(e.get("title", ""))
            summary = _clean(e.get("summary", ""))[:400]
            if not title:
                continue
            if src.get("filter") and not OIL_WORDS.search(title + " " + summary):
                continue
            ts = _entry_time(e)
            if ts and ts.timestamp() < cutoff:
                continue
            items.append(dict(source=src["name"], title=title, summary=summary,
                              link=e.get("link", src.get("home", "")), published=ts))
            if len(items) >= max_items:
                break
        status["ok"] = True
        status["kept"] = len(items)
    except Exception as ex:                                   # noqa: BLE001
        status["error"] = str(ex)[:200]
        log.warning("Feed failed: %s - %s", src["name"], ex)
    status["seconds"] = round(time.time() - start, 2)
    return items, status


def fetch_all(sources, max_items=15, max_age_hours=72):
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda s: fetch_feed(s, max_items, max_age_hours), sources))
    seen, items, statuses = set(), [], []
    for its, st in results:
        statuses.append(st)
        for it in its:                                        # remove repeated headlines
            key = re.sub(r"\W+", " ", it["title"].lower()).strip()
            if key in seen:
                continue
            seen.add(key)
            items.append(it)
    return items, statuses


def inspect_url(url: str, n: int = 5):
    """Used by the RSS/Atom lab tab to test any feed."""
    r = requests.get(url, headers={"User-Agent": UA}, timeout=12)
    r.raise_for_status()
    p = feedparser.parse(r.content)
    return dict(format=p.version or "unknown", title=p.feed.get("title", ""),
                entries=[dict(title=_clean(e.get("title", "")), link=e.get("link", ""),
                              published=e.get("published", e.get("updated", ""))) for e in p.entries[:n]])
