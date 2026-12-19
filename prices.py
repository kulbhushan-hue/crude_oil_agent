"""Latest WTI (CL=F) and Brent (BZ=F) prices via yfinance (optional)."""
import logging

log = logging.getLogger("oil_agent")


def get_prices(period="1mo"):
    out = {}
    try:
        import yfinance as yf
        for name, tk in (("WTI", "CL=F"), ("Brent", "BZ=F")):
            h = yf.Ticker(tk).history(period=period)["Close"].dropna()
            if len(h) >= 2:
                out[name] = dict(last=float(h.iloc[-1]), prev=float(h.iloc[-2]), series=h)
    except Exception as ex:                                   # noqa: BLE001
        log.warning("Price fetch failed: %s", ex)
    return out
