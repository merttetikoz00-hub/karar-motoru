"""Piyasa verisi: fiyat geçmişi ve finansal tablolar (yfinance), disk önbellekli."""
from __future__ import annotations

import hashlib
import os
import pickle
import time
from functools import wraps

import pandas as pd
import yfinance as yf
from curl_cffi import requests as curl_requests


class _YahooSession(curl_requests.Session):
    """Yahoo'nun query2 sunucusuna bazı ağlardan ulaşılamıyor (zaman aşımı); aynı API'yi sunan
    query1'e yönlendir."""

    def request(self, method, url, *args, **kwargs):
        return super().request(method, url.replace("://query2.finance.yahoo.com", "://query1.finance.yahoo.com"),
                               *args, **kwargs)


_SESSION = _YahooSession(impersonate="chrome")


def _ticker(symbol: str) -> yf.Ticker:
    return yf.Ticker(symbol, session=_SESSION)


def _is_empty(result) -> bool:
    if isinstance(result, pd.DataFrame):
        return result.empty
    if isinstance(result, dict) and "info" in result:
        return not result["info"] and all(getattr(v, "empty", True) for k, v in result.items() if k != "info")
    return False

CACHE_DIR = os.path.join(os.path.dirname(__file__), ".cache")
os.makedirs(CACHE_DIR, exist_ok=True)

BIST_DEFAULT = [
    "AKBNK", "ARCLK", "ASELS", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO",
    "GARAN", "ISCTR", "KCHOL", "KRDMD", "PETKM", "PGSUS", "SAHOL", "SASA",
    "SISE", "TCELL", "THYAO", "TOASO", "TTKOM", "TUPRS", "YKBNK",
]
US_DEFAULT = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "BRK-B", "JPM", "V",
    "JNJ", "PG", "KO", "XOM", "UNH", "HD", "COST",
]
BENCHMARK = {"BIST": "XU100.IS", "ABD": "SPY"}


def yf_symbol(ticker: str, market: str) -> str:
    t = ticker.strip().upper()
    if market == "BIST" and not t.endswith(".IS"):
        return t + ".IS"
    return t


def disk_cache(ttl_hours: float):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = hashlib.md5(f"{fn.__name__}{args}{sorted(kwargs.items())}".encode()).hexdigest()
            path = os.path.join(CACHE_DIR, key + ".pkl")
            if os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl_hours * 3600:
                try:
                    with open(path, "rb") as f:
                        cached = pickle.load(f)
                    if not _is_empty(cached):
                        return cached
                except Exception:
                    pass
            result = fn(*args, **kwargs)
            if _is_empty(result):  # geçici veri hatasını önbelleğe yazma, bir sonraki çağrıda tekrar dene
                return result
            try:
                with open(path, "wb") as f:
                    pickle.dump(result, f)
            except Exception:
                pass
            return result
        return wrapper
    return deco


@disk_cache(ttl_hours=6)
def get_prices(symbol: str, period: str = "max") -> pd.DataFrame:
    df = _ticker(symbol).history(period=period, auto_adjust=True)
    if df is None or df.empty:
        return pd.DataFrame()
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])


@disk_cache(ttl_hours=24)
def get_fundamentals(symbol: str) -> dict:
    t = _ticker(symbol)
    out ={"info": {}, "bs": pd.DataFrame(), "is": pd.DataFrame(), "cf": pd.DataFrame()}
    try:
        out["info"] = t.info or {}
    except Exception:
        pass
    for key, attr in (("bs", "balance_sheet"), ("is", "income_stmt"), ("cf", "cashflow")):
        try:
            df = getattr(t, attr)
            if df is not None and not df.empty:
                out[key] = df.sort_index(axis=1, ascending=False)  # en yeni yıl solda
        except Exception:
            pass
    return out
