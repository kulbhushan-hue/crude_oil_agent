"""Step 5 & 6 - sentiment engines.

1. 'lexicon'  : fast, free, runs anywhere (Streamlit Cloud). Oil-specific rules.
2. 'ollama'   : sends the combined text to a local/remote Ollama model (JSON reply).
"""
import json
import logging
import math
import re

import requests

log = logging.getLogger("oil_agent")

# ---- Oil-specific context rules (applied first, then removed from the text) ----
CONTEXT_RULES = [
    # inventories / stocks FALLING = tighter market = bullish
    (r"(stocks?|inventor\w+|stockpiles?|supplies)\W+(?:\w+\W+){0,3}(fall|fell|drop\w*|declin\w*|draw\w*|shrank|shrink\w*|plung\w*|cut)", +2.0),
    (r"(draw|drawdown)s?\W+(?:\w+\W+){0,3}(stocks?|inventor\w+|stockpiles?)", +2.0),
    # inventories RISING = oversupply = bearish
    (r"(stocks?|inventor\w+|stockpiles?|supplies)\W+(?:\w+\W+){0,3}(rise|rose|jump\w*|build\w*|climb\w*|increas\w*|swell\w*|surg\w*)", -2.0),
    (r"(build|buildup)s?\W+(?:\w+\W+){0,3}(stocks?|inventor\w+|stockpiles?)", -2.0),
    # OPEC+ cutting output = bullish; raising output = bearish
    (r"(opec\+?|saudi\w*|russia\w*)\W+(?:\w+\W+){0,4}(cut\w*|reduc\w*|curb\w*|extend\w*\s+cuts?|lower\w*)\W+(?:\w+\W+){0,3}(output|production|supply|supplies)", +2.5),
    (r"(opec\+?|saudi\w*|russia\w*|u\.?s\.?)\W+(?:\w+\W+){0,4}(rais\w*|boost\w*|increas\w*|ramp\w*|hik\w*)\W+(?:\w+\W+){0,3}(output|production|supply|supplies)", -2.5),
    (r"(output|production)\s+cuts?", +2.0),
]

BULLISH = {
    "surge": 2, "surges": 2, "surged": 2, "soar": 2, "soars": 2, "soared": 2, "rally": 2, "rallies": 2,
    "jump": 1.5, "jumps": 1.5, "jumped": 1.5, "climb": 1, "climbs": 1, "climbed": 1, "gain": 1, "gains": 1,
    "gained": 1, "rise": 1, "rises": 1, "rose": 1, "higher": 1, "rebound": 1.5, "rebounds": 1.5,
    "tighten": 1.5, "tightening": 1.5, "tight supply": 2, "shortage": 2, "deficit": 1.5, "outage": 1.5,
    "disruption": 1.5, "disruptions": 1.5, "attack": 1.5, "attacks": 1.5, "tensions": 1.5, "escalat": 1.5,
    "sanctions": 1, "strong demand": 2, "demand growth": 1.5, "demand rebound": 2, "optimism": 1,
    "optimistic": 1, "boost": 1, "boosts": 1, "bullish": 2, "upgrade": 1, "upgrades": 1, "stimulus": 1.5,
    "backwardation": 1.5, "supply risk": 1.5, "highest": 1, "recovery": 1, "recovers": 1,
}
BEARISH = {
    "fall": -1, "falls": -1, "fell": -1, "slump": -2, "slumps": -2, "plunge": -2, "plunges": -2,
    "plunged": -2, "tumble": -2, "tumbles": -2, "tumbled": -2, "drop": -1, "drops": -1, "dropped": -1,
    "decline": -1, "declines": -1, "declined": -1, "lower": -1, "slide": -1.5, "slides": -1.5,
    "sinks": -1.5, "sink": -1.5, "slips": -1, "slip": -1, "weak demand": -2, "weaker demand": -2,
    "demand fears": -2, "demand concerns": -2, "glut": -2, "oversupply": -2, "surplus": -1.5,
    "recession": -2, "slowdown": -1.5, "slowing": -1, "concerns": -0.5, "fears": -1, "worries": -1,
    "ceasefire": -1.5, "peace": -1.5, "truce": -1.5, "deal": -0.5, "downgrade": -1, "downgrades": -1,
    "tariff": -1, "tariffs": -1, "strong dollar": -1.5, "stronger dollar": -1.5, "selloff": -2,
    "sell-off": -2, "bearish": -2, "lowest": -1, "losses": -1, "loses": -1, "weakness": -1,
    "weak": -1, "contango": -1.5, "pressure": -0.5, "pressured": -1,
}
NEGATORS = {"not", "no", "without", "fails", "fail", "despite", "unlikely", "avoid", "avoids"}
LEXICON = {**BULLISH, **BEARISH}
_PHRASES = sorted(LEXICON, key=len, reverse=True)
_PHRASE_RE = re.compile(r"\b(" + "|".join(re.escape(p) for p in _PHRASES) + r")", re.I)


def score_text(text: str) -> float:
    """-1 (very bearish) ... +1 (very bullish)."""
    t = " " + text.lower() + " "
    raw = 0.0
    for pat, w in CONTEXT_RULES:
        for m in re.finditer(pat, t):
            raw += w
        t = re.sub(pat, " ", t)
    for m in _PHRASE_RE.finditer(t):
        w = LEXICON[m.group(1).lower()]
        before = t[:m.start()].split()[-2:]
        if any(b in NEGATORS for b in before):
            w = -w * 0.7
        raw += w
    return round(math.tanh(raw / 3.0), 3)


def label(score: float, thr: float = 0.12) -> str:
    return "Bullish" if score > thr else "Bearish" if score < -thr else "Neutral"


def analyze_lexicon(items):
    """Adds a score to every item, returns (items, per_source list, overall dict)."""
    for it in items:
        it["score"] = score_text(it["title"] + ". " + it["summary"])
        it["label"] = label(it["score"])
    by_src = {}
    for it in items:
        by_src.setdefault(it["source"], []).append(it)
    per_source = []
    for name, its in by_src.items():
        avg = sum(i["score"] for i in its) / len(its)
        per_source.append(dict(source=name, headlines=len(its), score=round(avg, 3), sentiment=label(avg)))
    if not per_source:
        return items, [], dict(sentiment="Neutral", score=0.0, confidence=1, reasons=[],
                               summary="No headlines were collected, so no sentiment can be given.")
    overall_score = sum(p["score"] for p in per_source) / len(per_source)   # each source counts once
    lab = label(overall_score)
    agree = sum(1 for p in per_source if p["sentiment"] == lab) / len(per_source)
    strength = min(1.0, abs(overall_score) / 0.4)
    confidence = int(max(1, min(10, round(1 + 9 * (0.6 * strength + 0.4 * agree)))))
    if lab == "Bullish":
        pool = sorted([i for i in items if i["score"] > 0], key=lambda i: -i["score"]) or items
    elif lab == "Bearish":
        pool = sorted([i for i in items if i["score"] < 0], key=lambda i: i["score"]) or items
    else:
        pool = sorted(items, key=lambda i: abs(i["score"]))
    reasons = [f'{i["title"]}  ({i["source"]})' for i in pool[:3]]
    n_b = sum(p["sentiment"] == "Bullish" for p in per_source)
    n_r = sum(p["sentiment"] == "Bearish" for p in per_source)
    n_n = len(per_source) - n_b - n_r
    summary = (f"Across {len(per_source)} sources and {len(items)} headlines the overall mood is {lab.upper()} "
               f"(score {overall_score:+.2f}). {n_b} source(s) lean bullish, {n_r} bearish and {n_n} neutral. "
               f"Confidence is {confidence}/10 based on signal strength and how many sources agree.")
    return items, per_source, dict(sentiment=lab, score=round(overall_score, 3), confidence=confidence,
                                   reasons=reasons, summary=summary)


PROMPT = """You are a crude oil market analyst. Read the news below and decide if the overall sentiment for crude oil prices is Bullish, Bearish or Neutral. Reply only in JSON with these keys: sentiment, confidence (1-10), reasons (list of 3), summary (one paragraph).

News:
{text}"""


def _build_text(items, max_words=2500):
    words, out = 0, []
    for it in items:
        line = f'[{it["source"]}] {it["title"]}. {it["summary"]}'
        words += len(line.split())
        if words > max_words:
            break
        out.append(line)
    return "\n".join(out)


def analyze_ollama(items, host="http://localhost:11434", model="llama3.1", timeout=180):
    """Step 5 with retry once (Step 10). Raises on final failure."""
    text = _build_text(items)
    last = None
    for attempt in range(2):
        try:
            r = requests.post(f"{host.rstrip('/')}/api/chat", timeout=timeout, json=dict(
                model=model, stream=False, format="json",
                messages=[dict(role="user", content=PROMPT.format(text=text))]))
            r.raise_for_status()
            data = json.loads(r.json()["message"]["content"])
            sent = str(data.get("sentiment", "Neutral")).strip().capitalize()
            if sent not in ("Bullish", "Bearish", "Neutral"):
                raise ValueError(f"Unexpected sentiment: {sent}")
            return dict(sentiment=sent, confidence=int(float(data.get("confidence", 5))),
                        reasons=[str(x) for x in (data.get("reasons") or [])][:3],
                        summary=str(data.get("summary", "")), engine=f"ollama:{model}")
        except Exception as ex:                                # noqa: BLE001
            last = ex
            log.warning("Ollama attempt %s failed: %s", attempt + 1, ex)
    raise RuntimeError(f"Ollama failed after retry: {last}")
