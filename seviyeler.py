"""Grafik AL sinyali (yukarı CHoCH/BOS) veren BIST hisseleri için alış bölgesi ve stop.

Kural:
- Aday: son yapı olayı yukarı kırılım, en çok 10 işlem günü önce, fiyat hâlâ kırılan seviyenin üstünde.
- Alış bölgesi: kırılan seviye ile seviye + 1 ATR arası. Fiyat üstündeyse geri çekilme beklenir.
- Stop: geçersizlik dibi - 0,25 ATR (dibin altına inerse yükseliş yapısı bozulmuş olur).
- 2R: alış ile stop arasındaki riskin iki katı kadar yukarısı (hedef tahmini değil, ölçü).

Kullanım: python seviyeler.py
"""
import sys

import numpy as np
import pandas as pd

import structure
from data import BIST_DEFAULT, get_prices, guncel_fiyat, yf_symbol

RECENT, BUF, MAX_BARS, YEARS = 10, 0.25, 60, 8


def atr_series(px, n=14):
    h, l, c = px["High"], px["Low"], px["Close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def kapanmis_mumlar(px, now=None):
    """Seans sürerken bugünün mumu kesinleşmemiştir; kırılım kapanışla ölçüldüğü için onu dışarıda bırak."""
    now = now if now is not None else pd.Timestamp.now(tz="Europe/Istanbul")
    acik = now.hour * 60 + now.minute < 18 * 60 + 45
    if len(px) and acik and px.index[-1].date() == now.date():
        return px.iloc[:-1]
    return px


def seviye(tk, px):
    """Son yapı olayına göre alış bölgesi, stop ve durum."""
    ev = structure.analyze(px, 5)["events"]
    if ev.empty:
        return None
    last, p, a = ev.iloc[-1], float(px.Close.iloc[-1]), float(atr_series(px).iloc[-1])
    stop, top = last.gecersizlik - BUF * a, last.seviye + a
    entry = min(p, top)
    return {"hisse": tk, "veri": px.index[-1].date(),
            "aday": bool(last.yon == "yukarı" and last.bar_once <= RECENT and p > last.seviye),
            "olay": f"{last.yon} {last.tur}", "gun": int(last.bar_once), "fiyat": p, "alis_alt": last.seviye,
            "alis_ust": top, "stop": stop, "risk%": (entry - stop) / entry * 100, "2R": entry + 2 * (entry - stop),
            "bolgede": bool(p <= top), "atr%": a / p * 100, "hacim": last.hacim_orani,
            "ma200_ustu": bool(p > px.Close.rolling(200).mean().iloc[-1])}


def tara(tickers=BIST_DEFAULT):
    """Güncel fiyatla tarar. (adaylar, verisi alınamayanlar, en son veri tarihi)"""
    rows, eksik = [], []
    for tk in tickers:
        if not rows and len(eksik) >= 3:  # Yahoo'ya hiç ulaşılamıyor; kullanıcıyı bekletme
            eksik.append(tk)
            continue
        try:
            px = kapanmis_mumlar(guncel_fiyat(yf_symbol(tk, "BIST")))
            r = seviye(tk, px) if len(px) >= 250 else None
        except Exception:
            r = None
        if r:
            rows.append(r)
        else:
            eksik.append(tk)
    adaylar = sorted((r for r in rows if r["aday"]), key=lambda r: (not r["bolgede"], r["gun"]))
    return adaylar, eksik, max((r["veri"] for r in rows), default=None)


def trade_r(px, i, dist):
    """i. mumun ertesi açılışında gir; stop = giriş - dist, hedef = 2R, en çok MAX_BARS mum. Sonuç R cinsinden."""
    o, h, l, c = (px[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    if i + 1 + MAX_BARS >= len(c) or not dist > 0:
        return None
    e = o[i + 1]
    stop, tgt = e - dist, e + 2 * dist
    for t in range(i + 1, i + 1 + MAX_BARS):
        if l[t] <= stop:  # aynı mumda ikisi de görülürse stop sayılır (temkinli)
            return (min(o[t], stop) - e) / dist
        if h[t] >= tgt:
            return 2.0
    return (c[i + MAX_BARS] - e) / dist


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows, sig, rnd = [], [], []
    rng = np.random.default_rng(0)
    for tk in BIST_DEFAULT:
        px = kapanmis_mumlar(get_prices(yf_symbol(tk, "BIST")))
        if px.empty:
            print(tk, "VERİ YOK")
            continue
        atr = atr_series(px)
        ev = structure.analyze(px, 5)["events"]
        start = int(np.searchsorted(px.index, px.index[-1] - pd.DateOffset(years=YEARS)))
        for _, e in ev[(ev.yon == "yukarı") & (ev.i >= start)].iterrows():
            d = e.kapanis - (e.gecersizlik - BUF * atr.iloc[e.i])
            r = trade_r(px, int(e.i), d)
            if r is None:
                continue
            sig.append(r)
            for j in rng.integers(start, len(px) - MAX_BARS - 2, 5):  # aynı ATR mesafesiyle rastgele giriş
                x = trade_r(px, int(j), d / atr.iloc[e.i] * atr.iloc[j])
                if x is not None:
                    rnd.append(x)
        rows.append(seviye(tk, px))
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(df.sort_values(["aday", "gun"], ascending=[False, True]).round(2).to_string(index=False))
    for ad, x in (("Sinyal", sig), ("Rastgele", rnd)):
        x = np.array(x)
        print(f"{ad}: n={len(x)} ort={x.mean():+.3f}R kazanan=%{(x > 0).mean() * 100:.0f} "
              f"stop=%{(x <= -0.999).mean() * 100:.0f} se={x.std() / len(x) ** .5:.3f}")


if __name__ == "__main__":
    main()
