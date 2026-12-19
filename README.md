# 🛢️ Crude Oil Sentiment AI Agent (Streamlit)

Reads crude-oil news from **RSS / Atom feeds**, scores sentiment (Bullish / Bearish / Neutral),
shows a dashboard, and emails an HTML report.

## Run locally
```bash
pip install -r requirements.txt
streamlit run app.py
```
Optional Ollama mode: `ollama pull llama3.1`, then choose *Ollama* in the sidebar.

## Deploy on Streamlit Community Cloud
1. Push this folder to a GitHub repo (`.gitignore` already protects secrets).
2. share.streamlit.io → **New app** → pick the repo, main file `app.py`.
3. *Settings → Secrets*: paste the keys from `.streamlit/secrets.toml.example` (Gmail **App Password**).
> Ollama cannot run on Streamlit Cloud, so the cloud app uses the lexicon engine.

## Daily email (Step 11)
Streamlit apps sleep and cannot schedule themselves. `.github/workflows/daily.yml` runs
`run_agent.py` every weekday 09:00 IST. Add repo secrets `EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`, `EMAIL_TO`.
Locally you can use cron / Windows Task Scheduler: `python run_agent.py`.

## Structure
`app.py` dashboard · `run_agent.py` headless job · `agent/feeds.py` RSS/Atom · `agent/sentiment.py`
· `agent/emailer.py` · `agent/prices.py` · `agent/history.py`

Feeds that need a different URL can be edited in `DEFAULT_FEEDS` or added from the sidebar.
For learning only - not financial advice.
