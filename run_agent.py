"""Headless run for schedulers (GitHub Actions / cron / Task Scheduler):
scrape -> clean -> analyse -> history -> email.   python run_agent.py [--no-email]"""
import logging
import sys
from datetime import datetime, timezone

from agent import emailer as E, feeds as F, history as H, prices as P, sentiment as S

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler("agent.log"), logging.StreamHandler()])

print("1/5 collecting feeds ...")
items, statuses = F.fetch_all(F.DEFAULT_FEEDS)
print(f"    {sum(s['ok'] for s in statuses)}/{len(statuses)} feeds ok, {len(items)} headlines")
print("2/5 analysing ...")
items, per_source, overall = S.analyze_lexicon(items)
overall["engine"] = "lexicon"
print(f"    {overall['sentiment']} ({overall['confidence']}/10)")
print("3/5 prices ...")
pr = P.get_prices()
print("4/5 saving history ...")
H.upsert_today(dict(date=datetime.now(timezone.utc).strftime("%Y-%m-%d"), sentiment=overall["sentiment"],
                    score=overall["score"], confidence=overall["confidence"], headlines=len(items),
                    wti=pr.get("WTI", {}).get("last"), brent=pr.get("Brent", {}).get("last")))
report = dict(timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), overall=overall,
              per_source=per_source, prices=pr, links=[(f["name"], f["home"]) for f in F.DEFAULT_FEEDS])
if "--no-email" not in sys.argv:
    print("5/5 sending email ...")
    E.send_email(report, E.get_cfg())
print("done")
