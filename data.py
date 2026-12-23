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


# Yeni Chrome/Firefox profillerinin güvenli bağlantı açılış paketi büyük olduğu için bazı ağlarda takılıp zaman
# aşımına uğruyor; chrome110 profili küçük paket gönderir ve sorunsuz bağlanır.
_SESSION = _YahooSession(impersonate="chrome110")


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


def _gunluk(symbol: str, period: str) -> pd.DataFrame:
    df = _ticker(symbol).history(period=period, auto_adjust=True)
    if df is None or df.empty:
        return pd.DataFrame()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])


def son_gunu_ekle(df: pd.DataFrame, son: pd.DataFrame) -> pd.DataFrame:
    """`son` içindeki, df'nin son gününden yeni mumları ekler."""
    yeni = son[son.index > df.index[-1]] if len(son) else son
    return pd.concat([df, yeni]) if len(yeni) else df


@disk_cache(ttl_hours=6)
def get_prices(symbol: str, period: str = "max") -> pd.DataFrame:
    df = _gunluk(symbol, period)
    # Yahoo gece yarısından sonra son günün mumunu geçici olarak boş döndürüyor; tek günlük sorguda değer var
    if len(df) and df.index[-1].date() < pd.Timestamp.now(tz="Europe/Istanbul").date():
        df = son_gunu_ekle(df, _gunluk(symbol, "1d"))
    return df


@disk_cache(ttl_hours=0.25)
def guncel_fiyat(symbol: str) -> pd.DataFrame:
    """Son 5 yıl, en çok 15 dakikalık. Sabah özeti ve portföy ekranı aynı indirmeyi paylaşır."""
    return get_prices.__wrapped__(symbol, period="5y")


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
