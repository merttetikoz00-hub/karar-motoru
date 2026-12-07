"""Piyasa yapısı: swing tepe/dipleri, BOS (Break of Structure) ve CHoCH (Change of Character).

- Swing tepe: solunda ve sağında `n` mumun en yükseğinden yüksek olan mum (dip için tersi).
  Bir swing ancak sağındaki `n` mum kapandıktan sonra kesinleşir; geleceğe bakış (look-ahead) yoktur.
- Kırılım kapanışla ölçülür (fitil değil): kapanış son kırılmamış swing tepenin üstündeyse yukarı kırılım.
- Yukarı kırılım, önceki yapı düşüş trendindeyse **CHoCH** (karakter değişimi = olası dönüş),
  zaten yükseliş trendindeyse **BOS** (yapı kırılımı = trend devamı) olarak etiketlenir.
- Yukarı kırılım anındaki son swing dip "geçersizlik" seviyesidir: altına kapanış, yükseliş
  yapısının bozulduğu (aşağı CHoCH) anlamına gelir.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def to_weekly(px: pd.DataFrame) -> pd.DataFrame:
    w = px.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return w.dropna(subset=["Close"])


def swings(px: pd.DataFrame, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Swing tepe ve dip indeksleri (pivot mumun konumu)."""
    h, l = px["High"].to_numpy(), px["Low"].to_numpy()
    win = 2 * n + 1
    hmax = pd.Series(h).rolling(win, center=True).max().to_numpy()
    lmin = pd.Series(l).rolling(win, center=True).min().to_numpy()
    sh = np.flatnonzero(h == hmax)
    sl = np.flatnonzero(l == lmin)
    # Aynı seviyede yan yana eşit tepeler varsa ilkini tut
    sh = sh[np.r_[True, np.diff(sh) > n]] if len(sh) else sh
    sl = sl[np.r_[True, np.diff(sl) > n]] if len(sl) else sl
    return sh, sl


def analyze(px: pd.DataFrame, n: int = 5) -> dict:
    """Tüm geçmiş boyunca yapı olaylarını ve güncel durumu çıkarır."""
    c, h, l = px["Close"].to_numpy(), px["High"].to_numpy(), px["Low"].to_numpy()
    vol = px["Volume"].to_numpy(dtype=float)
    vol_avg = pd.Series(vol).rolling(20, min_periods=5).mean().shift(1).to_numpy()
    sh_idx, sl_idx = swings(px, n)
    # Swing, pivot + n mumda kesinleşir
    sh_conf = {p + n: p for p in sh_idx if p + n < len(c)}
    sl_conf = {p + n: p for p in sl_idx if p + n < len(c)}

    trend = 0
    last_sh = last_sl = None  # kırılmamış son swing: (pivot indeksi, seviye)
    events = []
    for t in range(len(c)):
        if t in sh_conf:
            p = sh_conf[t]
            last_sh = (p, h[p])
        if t in sl_conf:
            p = sl_conf[t]
            last_sl = (p, l[p])
        if last_sh is not None and c[t] > last_sh[1]:
            kind = "CHoCH" if trend == -1 else "BOS"
            prot = float(l[last_sh[0]:t + 1].min())  # kırılımdan önce oluşan dip = geçersizlik
            events.append({"i": t, "yon": "yukarı", "tur": kind, "seviye": last_sh[1], "swing_i": last_sh[0],
                           "kapanis": c[t], "hacim_orani": vol[t] / vol_avg[t] if vol_avg[t] else np.nan,
                           "gecersizlik": prot})
            trend, last_sh = 1, None
        elif last_sl is not None and c[t] < last_sl[1]:
            kind = "CHoCH" if trend == 1 else "BOS"
            prot = float(h[last_sl[0]:t + 1].max())
            events.append({"i": t, "yon": "aşağı", "tur": kind, "seviye": last_sl[1], "swing_i": last_sl[0],
                           "kapanis": c[t], "hacim_orani": vol[t] / vol_avg[t] if vol_avg[t] else np.nan,
                           "gecersizlik": prot})
            trend, last_sl = -1, None

    ev = pd.DataFrame(events)
    if not ev.empty:
        ev["tarih"] = px.index[ev["i"].to_numpy()]
        ev["bar_once"] = len(c) - 1 - ev["i"]
    return {"events": ev, "trend": trend, "sh": sh_idx, "sl": sl_idx, "n": n, "px": px}


def event_study(st: dict, horizon: int, years: int = 10) -> pd.DataFrame:
    """Bu hissede son `years` yılda her olay türünden sonra `horizon` mum içinde ne oldu?
    (Daha eski veri hem farklı bir piyasa rejimine ait hem de Yahoo'da hatalı fiyatlar içerebiliyor.)"""
    ev, px = st["events"], st["px"]
    c = px["Close"].to_numpy()
    start = int(np.searchsorted(px.index, px.index[-1] - pd.DateOffset(years=years)))
    base_ret = pd.Series(c[start:]).pct_change(horizon).shift(-horizon).dropna()
    base_up = float((base_ret > 0).mean()) if len(base_ret) else np.nan
    rows = []
    if ev.empty:
        return pd.DataFrame()
    for (yon, tur), g in ev.groupby(["yon", "tur"]):
        idx = g["i"].to_numpy()
        idx = idx[(idx >= start) & (idx + horizon < len(c))]
        if len(idx) == 0:
            continue
        fwd = np.clip(c[idx + horizon] / c[idx] - 1, -0.9, 2.0)  # veri hatalarına karşı kırp
        win = (fwd > 0) if yon == "yukarı" else (fwd < 0)
        rows.append({"yon": yon, "tur": tur, "olay_sayisi": len(idx), "isabet": float(win.mean()),
                     "ort_getiri": float(fwd.mean()), "medyan_getiri": float(np.median(fwd)),
                     "taban_yukselis": base_up})
    return pd.DataFrame(rows)


def summarize(st: dict, study: pd.DataFrame, recent_bars: int) -> dict:
    """Son olay ve skor bileşeni (-1…+1)."""
    ev = st["events"]
    out = {"trend": st["trend"], "last": None, "score": 0.3 * st["trend"], "hist": None}
    if ev.empty:
        return out
    last = ev.iloc[-1].to_dict()
    out["last"] = last
    if not study.empty:
        m = study[(study["yon"] == last["yon"]) & (study["tur"] == last["tur"])]
        out["hist"] = m.iloc[0].to_dict() if len(m) else None
    if last["bar_once"] <= recent_bars:
        sign = 1 if last["yon"] == "yukarı" else -1
        strength = 1.0 if last["tur"] == "CHoCH" else 0.7
        price = float(st["px"]["Close"].iloc[-1])
        if sign * (price - last["seviye"]) < 0:  # fiyat kırılan seviyenin gerisine döndü: zayıf kırılım
            strength *= 0.4
        if not np.isnan(last.get("hacim_orani", np.nan)) and last["hacim_orani"] >= 1.5:
            strength = min(1.0, strength + 0.15)  # hacimli kırılım daha güvenilir kabul edilir
        # Geçmişte bu hissede bu olay işe yaramadıysa (isabet taban oranın altında) etkisini azalt
        h = out["hist"]
        if h and h["olay_sayisi"] >= 5:
            edge = h["isabet"] - (h["taban_yukselis"] if sign == 1 else 1 - h["taban_yukselis"])
            strength *= float(np.clip(0.6 + edge * 4, 0.2, 1.0))
        out["score"] = sign * strength
    return out
