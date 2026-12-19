import json
import logging
from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from agent import emailer as E
from agent import feeds as F
from agent import history as H
from agent import prices as P
from agent import sentiment as S

logging.basicConfig(filename="agent.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
st.set_page_config(page_title="Crude Oil Sentiment Agent", page_icon="🛢️", layout="wide")
COL = {"Bullish": "#1e9e5a", "Bearish": "#d64545", "Neutral": "#e0a100"}
ICON = {"Bullish": "🟢", "Bearish": "🔴", "Neutral": "🟡"}

st.markdown("""<style>
.big{font-size:2.4rem;font-weight:800;margin:0}
.card{background:#1a1f2b;padding:18px 22px;border-radius:12px;border-left:6px solid var(--c)}
</style>""", unsafe_allow_html=True)


@st.cache_data(ttl=900, show_spinner=False)
def collect(src_json: str, max_items: int, max_age: int):
    return F.fetch_all(json.loads(src_json), max_items, max_age)


@st.cache_data(ttl=900, show_spinner=False)
def prices():
    return P.get_prices()


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("🛢️ Oil Sentiment Agent")
    st.caption("RSS / Atom → sentiment → dashboard → email")
    names = [f["name"] for f in F.DEFAULT_FEEDS]
    chosen = st.multiselect("Sources (use at least 5)", names, default=names)
    sources = [f for f in F.DEFAULT_FEEDS if f["name"] in chosen]
    with st.expander("➕ Add your own RSS/Atom feed"):
        cn = st.text_input("Name", key="cn")
        cu = st.text_input("Feed URL", key="cu")
        cf = st.checkbox("General news feed (keep only oil-related items)", value=True)
        if cn and cu:
            sources.append(dict(name=cn, url=cu, home=cu, filter=cf))
    max_items = st.slider("Max headlines per feed", 5, 30, 15)
    max_age = st.slider("Ignore items older than (hours)", 6, 168, 72)
    st.divider()
    engine = st.radio("Sentiment engine", ["Lexicon (works on Streamlit Cloud)", "Ollama (local model)"])
    host = model = None
    if engine.startswith("Ollama"):
        host = st.text_input("Ollama host", "http://localhost:11434")
        model = st.text_input("Model", "llama3.1")
        st.caption("Ollama must be reachable from where this app runs. "
                   "Streamlit Cloud cannot reach your laptop, so use this mode locally.")
    st.divider()
    if st.button("🔄 Refresh now", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

# ------------------------------------------------------------------ pipeline
if len(sources) < 1:
    st.warning("Select at least one source.")
    st.stop()

with st.spinner("Reading feeds…"):
    items, statuses = collect(json.dumps(sources), max_items, max_age)
    px_data = prices()

items = [dict(i) for i in items]
items, per_source, overall = S.analyze_lexicon(items)
overall["engine"] = "lexicon"
warn = None
if engine.startswith("Ollama") and items:
    try:
        with st.spinner(f"Asking {model} on Ollama…"):
            o = S.analyze_ollama(items, host, model)
        overall.update(o)
    except Exception as ex:                                   # noqa: BLE001
        warn = f"Ollama unavailable ({ex}). Showing lexicon result instead."
        logging.warning(warn)

now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
report = dict(timestamp=now, overall=overall, per_source=per_source, prices=px_data,
              links=[(s["name"], s["home"]) for s in sources])

if items:
    H.upsert_today(dict(date=datetime.now(timezone.utc).strftime("%Y-%m-%d"), sentiment=overall["sentiment"],
                        score=overall["score"] if "score" in overall else 0,
                        confidence=overall["confidence"], headlines=len(items),
                        wti=px_data.get("WTI", {}).get("last"), brent=px_data.get("Brent", {}).get("last")))

# ------------------------------------------------------------------ tabs
tabs = st.tabs(["📊 Overview", "🏢 Sources", "📰 Headlines", "📈 Trend & Prices",
                "📡 RSS / Atom Lab", "✉️ Email", "ℹ️ About"])

with tabs[0]:
    st.subheader("Crude oil market mood")
    if warn:
        st.warning(warn)
    ok = sum(s["ok"] for s in statuses)
    if ok < 5:
        st.info(f"Only {ok} feed(s) responded. The assignment asks for 5+ sources - check the RSS/Atom Lab tab.")
    c = COL[overall["sentiment"]]
    left, mid, right = st.columns([1.2, 1, 1.4])
    with left:
        st.markdown(f'<div class="card" style="--c:{c}"><div>Overall sentiment</div>'
                    f'<p class="big" style="color:{c}">{ICON[overall["sentiment"]]} {overall["sentiment"].upper()}</p>'
                    f'<div>Confidence: <b>{overall["confidence"]}/10</b></div>'
                    f'<div style="color:#999">{now} · engine: {overall["engine"]}</div></div>', unsafe_allow_html=True)
        for k in ("WTI", "Brent"):
            if k in px_data:
                d = px_data[k]
                st.metric(f"{k} ($/bbl)", f'{d["last"]:.2f}', f'{d["last"] - d["prev"]:+.2f}')
    with mid:
        val = overall.get("score", 0)
        fig = go.Figure(go.Indicator(mode="gauge+number", value=val, number=dict(valueformat="+.2f"),
                                     gauge=dict(axis=dict(range=[-1, 1]), bar=dict(color="#ffffff"),
                                                steps=[dict(range=[-1, -0.12], color="#d64545"),
                                                       dict(range=[-0.12, 0.12], color="#e0a100"),
                                                       dict(range=[0.12, 1], color="#1e9e5a")])))
        fig.update_layout(height=250, margin=dict(t=30, b=0, l=20, r=20), paper_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Bearish ◄ −1 … +1 ► Bullish (lexicon score)")
    with right:
        st.markdown("**Top 3 reasons**")
        for r_ in overall["reasons"]:
            st.markdown(f"- {r_}")
        st.markdown("**Summary**")
        st.write(overall["summary"])
    if items:
        counts = pd.Series([i["label"] for i in items]).value_counts().reindex(
            ["Bullish", "Neutral", "Bearish"]).fillna(0).reset_index()
        counts.columns = ["Sentiment", "Headlines"]
        f2 = px.bar(counts, x="Sentiment", y="Headlines", color="Sentiment", color_discrete_map=COL, height=260)
        f2.update_layout(showlegend=False, margin=dict(t=10, b=10))
        st.plotly_chart(f2, use_container_width=True)
    st.caption("For learning only - not financial advice.")

with tabs[1]:
    st.subheader("Per-source sentiment - who agrees, who disagrees")
    if per_source:
        df = pd.DataFrame(per_source).sort_values("score")
        f = px.bar(df, x="score", y="source", orientation="h", color="sentiment",
                   color_discrete_map=COL, text="headlines", range_x=[-1, 1], height=420)
        f.add_vline(x=0, line_color="#888")
        f.update_traces(texttemplate="%{text} headlines", textposition="inside")
        st.plotly_chart(f, use_container_width=True)
        agree = [p["source"] for p in per_source if p["sentiment"] == overall["sentiment"]]
        dis = [p["source"] for p in per_source if p["sentiment"] != overall["sentiment"]]
        a, b = st.columns(2)
        a.success("**Agree with overall:** " + (", ".join(agree) or "none"))
        b.warning("**Disagree:** " + (", ".join(dis) or "none"))
        st.dataframe(df, use_container_width=True, hide_index=True)

with tabs[2]:
    st.subheader(f"{len(items)} unique headlines")
    if items:
        df = pd.DataFrame(items)
        fs = st.multiselect("Filter sentiment", ["Bullish", "Neutral", "Bearish"],
                            default=["Bullish", "Neutral", "Bearish"])
        q = st.text_input("Search headlines")
        df = df[df["label"].isin(fs)]
        if q:
            df = df[df["title"].str.contains(q, case=False)]
        st.dataframe(df[["published", "source", "title", "label", "score", "link"]].sort_values(
            "published", ascending=False, na_position="last"), use_container_width=True, hide_index=True,
            column_config=dict(link=st.column_config.LinkColumn("Link", display_text="open"),
                               score=st.column_config.ProgressColumn("Score", min_value=-1, max_value=1,
                                                                     format="%.2f")))

with tabs[3]:
    st.subheader("Sentiment history & price")
    h = H.load()
    if len(h) >= 2:
        f = px.line(h, x="date", y="score", markers=True, title="Daily sentiment score")
        f.add_hline(y=0, line_color="#888")
        st.plotly_chart(f, use_container_width=True)
    else:
        st.info("History builds up one row per day (sentiment_history.csv). Come back tomorrow, "
                "or let the GitHub Action in this repo run daily.")
    st.dataframe(h, use_container_width=True, hide_index=True)
    if px_data:
        sdf = pd.DataFrame({k: v["series"] for k, v in px_data.items()})
        sdf.index = sdf.index.tz_localize(None)
        st.plotly_chart(px.line(sdf, title="WTI vs Brent - last month (yfinance)"), use_container_width=True)
    else:
        st.caption("Price data unavailable right now.")

with tabs[4]:
    st.subheader("RSS / Atom feed health")
    st.dataframe(pd.DataFrame(statuses), use_container_width=True, hide_index=True)
    st.markdown("""
**RSS vs Atom in one minute**

| | RSS 2.0 | Atom 1.0 |
|---|---|---|
| Root tag | `<rss><channel>` | `<feed>` |
| Item | `<item>` | `<entry>` |
| Headline | `<title>` | `<title>` |
| Link | `<link>text</link>` | `<link href="…"/>` |
| Date | `<pubDate>` (RFC 822) | `<updated>` / `<published>` (ISO 8601) |
| Body | `<description>` | `<summary>` / `<content>` |

`feedparser` hides these differences, so one code path handles both. Feeds are meant for
machines, so they are lighter and more polite than scraping HTML, and they skip menus, ads and JavaScript.
""")
    st.markdown("**Test any feed URL**")
    t = st.text_input("Feed URL", "https://oilprice.com/rss/main", key="lab")
    if st.button("Inspect feed"):
        try:
            res = F.inspect_url(t)
            st.success(f'Detected format: **{res["format"]}** · title: {res["title"]}')
            st.dataframe(pd.DataFrame(res["entries"]), use_container_width=True, hide_index=True)
        except Exception as ex:                               # noqa: BLE001
            st.error(str(ex))

with tabs[5]:
    st.subheader("Email report")
    cfg = E.get_cfg(st.secrets if hasattr(st, "secrets") else None)
    st.caption("Credentials are read from Streamlit secrets or environment variables - never from code.")
    to = st.text_input("Send to", cfg["to"] or "")
    with st.expander("Preview", expanded=True):
        st.components.v1.html(E.build_html(report), height=620, scrolling=True)
    if st.button("📨 Send report now"):
        try:
            E.send_email(report, cfg, to)
            st.success("Email sent.")
        except Exception as ex:                               # noqa: BLE001
            logging.error("Email failed: %s", ex)
            st.error(f"Could not send: {ex}")

with tabs[6]:
    st.markdown("""
### How it works
1. **Collect** - `agent/feeds.py` reads RSS/Atom feeds in parallel, skips any that fail, de-duplicates headlines.
2. **Analyse** - `agent/sentiment.py` scores each headline with an oil-aware lexicon
   (e.g. *inventories fall* = bullish, *OPEC raises output* = bearish), averages per source, then across sources.
   Optionally the combined text goes to an **Ollama** model with the assignment's JSON prompt.
3. **Show** - this dashboard. **Report** - HTML email via `smtplib`. **Schedule** - GitHub Actions (`run_agent.py`).

### Limits
Headline sentiment is a rough signal. Lexicon scoring misses sarcasm and context. Not financial advice.
""")
    try:
        st.download_button("Download log", open("agent.log").read(), "agent.log")
    except FileNotFoundError:
        pass
