"""Bonus: save daily results in a CSV and chart the trend."""
import os
import pandas as pd

PATH = "sentiment_history.csv"
COLS = ["date", "sentiment", "score", "confidence", "headlines", "wti", "brent"]


def load():
    if os.path.exists(PATH):
        return pd.read_csv(PATH)
    return pd.DataFrame(columns=COLS)


def upsert_today(row: dict):
    df = load()
    df = df[df["date"] != row["date"]]
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True).sort_values("date")
    df.to_csv(PATH, index=False)
    return df
