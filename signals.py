"""Tüm faktörleri birleştirip AL / SAT / BEKLE sinyali üreten karar motoru."""
from __future__ import annotations

import numpy as np
import pandas as pd

import analogs
import fundamentals
import gurus
import structure
from data import BENCHMARK, get_fundamentals, get_prices, yf_symbol

WEIGHTS = {"analog": 0.30, "temel": 0.25, "guru": 0.20, "yapı": 0.15, "trend": 0.10}
# Yapı analizinde "yakın zamanda" sayılan mum sayısı
RECENT_BARS = {"Günlük": 10, "Haftalık": 3}
BUY_TH, SELL_TH = 0.25, -0.25


def _atr(px: pd.DataFrame, n: int = 14) -> float:
    h, l, c = px["High"], px["Low"], px["Close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.rolling(n).mean().iloc[-1])


def analyze_structure(px: pd.DataFrame, horizon: int, timeframe: str = "Günlük", swing_n: int = 5) -> dict:
    spx = structure.to_weekly(px) if timeframe == "Haftalık" else px
    h = max(1, horizon // 5) if timeframe == "Haftalık" else horizon
    st = structure.analyze(spx, swing_n)
    study = structure.event_study(st, h)
    summ = structure.summarize(st, study, RECENT_BARS[timeframe])
    return {"st": st, "study": study, "summary": summ, "timeframe": timeframe, "h": h}


def analyze_ticker(ticker: str, market: str, horizon: int = 20, portfolios: dict | None = None,
                   run_backtest: bool = True, timeframe: str = "Günlük", swing_n: int = 5) -> dict:
    sym = yf_symbol(ticker, market)
    px = get_prices(sym)
    if px.empty or len(px) < 400:
        return {"ticker": ticker, "error": "Yeterli fiyat geçmişi yok"}
    bench = get_prices(BENCHMARK[market])
    feat = analogs.build_features(px, bench, horizon)

    # 1) Tarihsel benzer senaryolar
    pred = analogs.predict(feat, feat.index[-1], horizon)
    wf = analogs.walk_forward(feat, horizon) if run_backtest else {}
    skill = wf.get("skill", 0.0) if wf else 0.0

    # 2) Bilanço / nakit akışı
    f = get_fundamentals(sym)
    m = fundamentals.analyze(f)
    fscore, fcomp = fundamentals.fundamental_score(m)

    # 3) Ünlü yatırımcı kriterleri + 13F
    c = px["Close"]
    tech = {
        "ret_252": float(c.iloc[-1] / c.iloc[-253] - 1) if len(c) > 253 else np.nan,
        "above_ma200": bool(c.iloc[-1] > c.rolling(200).mean().iloc[-1]),
        "dd_52w": float(c.iloc[-1] / c.iloc[-252:].max() - 1),
        "ret_120": float(c.iloc[-1] / c.iloc[-121] - 1),
    }
    checks = gurus.guru_checks(m, tech)
    gscore = gurus.guru_score(checks)
    holders = gurus.superinvestor_holders(m["name"], portfolios) if (portfolios and market == "ABD") else []
    if holders:  # gerçek portföylerde yer almak küçük bir artı
        gscore = min(1.0, gscore + 0.05 * len(holders))

    # 4) Trend
    trend = 1.0 if tech["above_ma200"] and tech["ret_120"] > 0 else (-1.0 if not tech["above_ma200"] and tech["ret_120"] < 0 else 0.0)

    # --- Birleştirme ---
    parts, w = {}, dict(WEIGHTS)
    if pred:
        parts["analog"] = float(np.clip((pred["p_up"] - pred["base_rate"]) / 0.15, -1, 1))
        # Walk-forward testinde taban orandan iyi değilse analog modelin ağırlığını düşür
        w["analog"] *= float(np.clip(0.25 + skill * 15, 0.1, 1.0))
    else:
        w["analog"] = 0
        parts["analog"] = 0.0
    parts["temel"] = (fscore - 0.5) * 2
    parts["guru"] = (gscore - 0.5) * 2
    parts["trend"] = trend
    # 5) Piyasa yapısı (CHoCH / BOS)
    struct = analyze_structure(px, horizon, timeframe, swing_n)
    parts["yapı"] = struct["summary"]["score"]
    tot_w = sum(w.values())
    score = sum(parts[k] * w[k] for k in parts) / tot_w

    signal = "AL" if score >= BUY_TH else ("SAT" if score <= SELL_TH else "BEKLE")
    price = float(c.iloc[-1])
    atr = _atr(px)
    risk = {}
    if pred:
        stop = max(price - 2 * atr, price * (1 + pred["q10"]))
        target = price * (1 + max(pred["q90"], 0.0))
        b = (target - price) / max(price - stop, 1e-9)
        p = pred["p_up"]
        kelly = p - (1 - p) / b if b > 0 else 0
        risk = {"stop": stop, "target": target, "rr": b,
                "max_weight": float(np.clip(kelly / 2, 0, 0.10))}

    return {
        "ticker": ticker, "symbol": sym, "name": m["name"], "sector": m["sector"], "price": price,
        "signal": signal, "score": score, "parts": parts, "weights": w,
        "pred": pred, "wf": wf, "metrics": m, "fscore": fscore, "fcomp": fcomp,
        "checks": checks, "gscore": gscore, "holders": holders, "tech": tech, "risk": risk,
        "px": px, "feat": feat, "horizon": horizon, "struct": struct,
    }


def structure_label(r: dict) -> str:
    last = r.get("struct", {}).get("summary", {}).get("last")
    if not last:
        return "—"
    arrow = "↑" if last["yon"] == "yukarı" else "↓"
    unit = "hf" if r["struct"]["timeframe"] == "Haftalık" else "g"
    return f"{arrow} {last['tur']} ({int(last['bar_once'])}{unit} önce)"


def summary_row(r: dict) -> dict:
    if "error" in r:
        return {"Hisse": r["ticker"], "Sinyal": "VERİ YOK"}
    p = r["pred"] or {}
    return {
        "Hisse": r["ticker"],
        "Şirket": r["name"][:28],
        "Fiyat": round(r["price"], 2),
        "Sinyal": r["signal"],
        "Skor": round(r["score"], 2),
        "Yapı": structure_label(r),
        "Yükseliş olasılığı": p.get("p_up", np.nan),
        "Taban oran": p.get("base_rate", np.nan),
        "Medyan beklenen getiri": p.get("median_ret", np.nan),
        "Model becerisi": r["wf"].get("skill", np.nan) if r["wf"] else np.nan,
        "Temel skor": round(r["fscore"], 2),
        "Guru skoru": round(r["gscore"], 2),
        "Piotroski": r["metrics"]["piotroski"],
        "Stop": round(r["risk"].get("stop", np.nan), 2) if r["risk"] else np.nan,
        "Hedef": round(r["risk"].get("target", np.nan), 2) if r["risk"] else np.nan,
        "Maks. ağırlık": r["risk"].get("max_weight", np.nan) if r["risk"] else np.nan,
    }
