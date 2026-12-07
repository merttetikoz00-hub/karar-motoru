"""Tarihsel benzer senaryo (analog) modeli.

Bugünkü piyasa durumunu (momentum, volatilite, RSI, ortalamalara uzaklık, düşüş,
hacim, endeks rejimi) sayısal bir vektöre çevirir; geçmişte bu vektöre en çok
benzeyen günleri bulur ve o günlerden sonra fiyatın ne yaptığını sayar.
Walk-forward test ile modelin gerçekten işe yarayıp yaramadığı ölçülür.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES = ["r5", "r20", "r60", "r120", "vol20", "rsi14", "ma50", "ma200", "dd252", "volu", "mkt_r60", "mkt_ma200"]


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def build_features(px: pd.DataFrame, bench: pd.DataFrame | None, horizon: int) -> pd.DataFrame:
    c, v = px["Close"], px["Volume"].where(px["Volume"] > 0)
    f = pd.DataFrame(index=px.index)
    for n in (5, 20, 60, 120):
        f[f"r{n}"] = c.pct_change(n)
    f["vol20"] = np.log(c).diff().rolling(20).std() * np.sqrt(252)
    f["rsi14"] = _rsi(c)
    f["ma50"] = c / c.rolling(50).mean() - 1
    f["ma200"] = c / c.rolling(200).mean() - 1
    f["dd252"] = c / c.rolling(252, min_periods=60).max() - 1
    f["volu"] = np.log(v.rolling(20, min_periods=10).mean() / v.rolling(120, min_periods=60).mean())
    if bench is not None and not bench.empty:
        bc = bench["Close"].reindex(px.index).ffill()
        f["mkt_r60"] = bc.pct_change(60)
        f["mkt_ma200"] = bc / bc.rolling(200).mean() - 1
    else:
        f["mkt_r60"] = 0.0
        f["mkt_ma200"] = 0.0
    f["fwd"] = c.shift(-horizon) / c - 1
    # Veri hatalarına karşı uç değerleri SABİT sınırlarla kırp (tüm örnekten hesaplanan yüzdelikler
    # geleceğe ait bilgiyi geçmişe sızdırırdı)
    feats = f[FEATURES].replace([np.inf, -np.inf], np.nan)
    lo = {"r5": -0.5, "r20": -0.7, "r60": -0.8, "r120": -0.9, "vol20": 0, "rsi14": 0, "ma50": -0.6, "ma200": -0.8,
          "dd252": -1, "volu": -3, "mkt_r60": -0.8, "mkt_ma200": -0.8}
    hi = {"r5": 0.6, "r20": 1.5, "r60": 3, "r120": 5, "vol20": 3, "rsi14": 100, "ma50": 1.5, "ma200": 3,
          "dd252": 0, "volu": 3, "mkt_r60": 3, "mkt_ma200": 3}
    f[FEATURES] = feats.clip(pd.Series(lo), pd.Series(hi), axis=1)
    return f


def _select_neighbors(dist: np.ndarray, idx_pos: np.ndarray, k: int, spacing: int) -> np.ndarray:
    """En yakın k komşuyu seçer; birbirine `spacing` günden yakın olanları atlar
    (ardışık günler neredeyse aynı olduğundan aksi halde aynı olayı 20 kez sayardık)."""
    order = np.argsort(dist)
    chosen: list[int] = []
    taken = np.zeros(idx_pos.max() + 1 if len(idx_pos) else 1, dtype=bool)
    for o in order:
        p = idx_pos[o]
        lo, hi = max(0, p - spacing), p + spacing + 1
        if taken[lo:hi].any():
            continue
        chosen.append(o)
        taken[p] = True
        if len(chosen) >= k:
            break
    return np.array(chosen, dtype=int)


def predict(feat: pd.DataFrame, asof: pd.Timestamp, horizon: int, k: int = 40, spacing: int | None = None) -> dict | None:
    """`asof` tarihindeki durum için, yalnızca o tarihte bilinen geçmişi kullanarak tahmin üretir."""
    spacing = spacing or max(5, horizon // 2)
    pos_asof = feat.index.get_loc(asof)
    q = feat.iloc[pos_asof][FEATURES]
    if q.isna().sum() > 2:  # 1-2 eksik özellik ortalamayla doldurulur (aşağıda), fazlası güvenilmez
        return None
    # Sızıntı yok: ileri getirisi asof itibarıyla gerçekleşmiş günler (asof - horizon öncesi)
    sub = feat.iloc[: max(0, pos_asof - horizon)]
    mask = sub[FEATURES + ["fwd"]].notna().all(axis=1).to_numpy()
    positions = np.flatnonzero(mask)
    hist = sub[mask]
    if len(hist) < 250:
        return None
    mu, sd = hist[FEATURES].mean(), hist[FEATURES].std().replace(0, 1)
    X = ((hist[FEATURES] - mu) / sd).to_numpy()
    xq = ((q.fillna(mu) - mu) / sd).to_numpy()
    dist = np.sqrt(((X - xq) ** 2).sum(axis=1))
    nb = _select_neighbors(dist, positions, k, spacing)
    fwd = hist["fwd"].to_numpy()[nb]
    base = float((hist["fwd"] > 0).mean())
    prior_n = 10.0
    wins = float((fwd > 0).sum())
    p_up = (wins + base * prior_n) / (len(fwd) + prior_n)  # taban orana doğru küçültülmüş (shrinkage)
    return {
        "p_up": p_up,
        "base_rate": base,
        "mean_ret": float(np.mean(fwd)),
        "median_ret": float(np.median(fwd)),
        "q10": float(np.quantile(fwd, 0.10)),
        "q90": float(np.quantile(fwd, 0.90)),
        "n": int(len(fwd)),
        "analogs": pd.DataFrame({
            "tarih": hist.index[nb],
            "benzerlik_mesafesi": dist[nb],
            "sonraki_getiri": fwd,
        }).sort_values("benzerlik_mesafesi").reset_index(drop=True),
    }


def walk_forward(feat: pd.DataFrame, horizon: int, years: int = 5, step: int = 10, k: int = 40) -> dict:
    """Son `years` yıl boyunca her `step` günde bir, sadece geçmiş veriyle tahmin yapar ve
    sonucu gerçekleşenle karşılaştırır. Modelin gerçek kenarı (edge) olup olmadığını gösterir."""
    valid = feat.dropna(subset=FEATURES + ["fwd"])
    if valid.empty:
        return {}
    start = valid.index[-1] - pd.DateOffset(years=years)
    dates = valid.index[valid.index >= start][::step]
    rows = []
    for d in dates:
        r = predict(feat, d, horizon, k)
        if r is None:
            continue
        rows.append({"tarih": d, "p_up": r["p_up"], "base": r["base_rate"], "fwd": feat.at[d, "fwd"]})
    df = pd.DataFrame(rows)
    if len(df) < 20:
        return {}
    y = (df["fwd"] > 0).astype(float)
    brier = float(((df["p_up"] - y) ** 2).mean())
    brier_base = float(((df["base"] - y) ** 2).mean())
    # Sinyal: model, o hissenin tarihsel "yükselme taban oranından" belirgin farklı diyorsa
    long_mask = df["p_up"] >= df["base"] + 0.05
    short_mask = df["p_up"] <= df["base"] - 0.05
    return {
        "n": len(df),
        "brier": brier,
        "brier_base": brier_base,
        "skill": 1 - brier / brier_base if brier_base > 0 else 0.0,  # >0 ise taban orandan iyi
        "hit_long": float(y[long_mask].mean()) if long_mask.any() else np.nan,
        "n_long": int(long_mask.sum()),
        "avg_ret_long": float(df.loc[long_mask, "fwd"].mean()) if long_mask.any() else np.nan,
        "hit_short": float(1 - y[short_mask].mean()) if short_mask.any() else np.nan,
        "n_short": int(short_mask.sum()),
        "avg_ret_short": float(df.loc[short_mask, "fwd"].mean()) if short_mask.any() else np.nan,
        "avg_ret_all": float(df["fwd"].mean()),
        "hit_all": float(y.mean()),
        "detail": df,
    }
