"""Step 7 & 8 - HTML email report + smtplib sending. Secrets come from env / st.secrets."""
import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

log = logging.getLogger("oil_agent")
COL = {"Bullish": "#1e9e5a", "Bearish": "#d64545", "Neutral": "#e0a100"}


def build_html(r: dict) -> str:
    c = COL.get(r["overall"]["sentiment"], "#666")
    p = r.get("prices", {})
    price_txt = " &nbsp;|&nbsp; ".join(
        f'{k}: <b>${v["last"]:.2f}</b>' for k, v in p.items()) or "Prices unavailable"
    rows = "".join(
        f'<tr><td style="padding:6px;border-bottom:1px solid #eee">{s["source"]}</td>'
        f'<td style="padding:6px;border-bottom:1px solid #eee;color:{COL[s["sentiment"]]}"><b>{s["sentiment"]}</b></td>'
        f'<td style="padding:6px;border-bottom:1px solid #eee">{s["score"]:+.2f}</td></tr>'
        for s in r["per_source"])
    reasons = "".join(f"<li>{x}</li>" for x in r["overall"]["reasons"])
    links = "".join(f'<li><a href="{u}">{n}</a></li>' for n, u in r.get("links", []))
    return f"""<html><body style="font-family:Arial,sans-serif;max-width:640px;margin:auto">
<h2>🛢️ Crude Oil Sentiment Report</h2><p style="color:#666">{r["timestamp"]} &nbsp;·&nbsp; engine: {r["overall"].get("engine","lexicon")}</p>
<p>{price_txt}</p>
<div style="background:{c};color:#fff;padding:14px;border-radius:8px;font-size:20px">
Overall: <b>{r["overall"]["sentiment"].upper()}</b> &nbsp; (confidence {r["overall"]["confidence"]}/10)</div>
<h3>Summary</h3><p>{r["overall"]["summary"]}</p>
<h3>Key reasons</h3><ol>{reasons}</ol>
<h3>Per-source sentiment</h3>
<table style="border-collapse:collapse;width:100%"><tr><th align="left">Source</th><th align="left">Sentiment</th><th align="left">Score</th></tr>{rows}</table>
<h3>Sources</h3><ul>{links}</ul>
<p style="color:#999;font-size:12px">For learning only - not financial advice.</p></body></html>"""


def get_cfg(secrets=None):
    g = lambda k, d="": (secrets.get(k) if secrets and k in secrets else os.getenv(k, d))  # noqa: E731
    return dict(user=g("EMAIL_ADDRESS"), pwd=g("EMAIL_APP_PASSWORD"), to=g("EMAIL_TO") or g("EMAIL_ADDRESS"),
                host=g("SMTP_HOST", "smtp.gmail.com"), port=int(g("SMTP_PORT", "587")))


def send_email(report: dict, cfg: dict, to_override: str = ""):
    if not cfg["user"] or not cfg["pwd"]:
        raise RuntimeError("EMAIL_ADDRESS / EMAIL_APP_PASSWORD are not configured.")
    to = to_override or cfg["to"]
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f'Crude Oil Sentiment: {report["overall"]["sentiment"]} ({report["overall"]["confidence"]}/10)'
    msg["From"], msg["To"] = cfg["user"], to
    msg.attach(MIMEText(build_html(report), "html"))
    with smtplib.SMTP(cfg["host"], cfg["port"], timeout=30) as s:
        s.starttls()
        s.login(cfg["user"], cfg["pwd"])
        s.sendmail(cfg["user"], [to], msg.as_string())
    log.info("Email sent to %s", to)
