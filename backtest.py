"""Geçmişe dönük (point-in-time) test.

Her test tarihinde motor, YALNIZCA o güne kadar bilinen fiyat verisiyle çalıştırılır; verdiği sinyal
sonraki `horizon` işlem günündeki gerçek getiriyle karşılaştırılır. Test tarihleri birbirinden `horizon`
gün aralıklı olduğundan getiri pencereleri çakışmaz.

Kapsam: fiyata dayalı bileşenler (tarihsel benzer senaryolar, CHoCH/BOS yapısı, trend).
Bilanço ve ünlü yatırımcı skorları test EDİLMEZ: ücretsiz kaynaklarda o tarihte bilinen bilanço
(point-in-time) verisi yok; bugünkü bilançoyla geçmişi test etmek sonucu şişirir.

    python backtest.py --market BIST --years 8
"""
from __future__ import annotations

import argparse
import os
import time

import numpy as np
import pandas as pd

import analogs
import structure
from data import BENCHMARK, BIST_DEFAULT, US_DEFAULT, get_prices, yf_symbol

W = {"analog": 0.30, "yapı": 0.15, "trend": 0.10}
BUY_TH, SELL_TH = 0.25, -0.25


def run_stock(ticker: str, market: str, horizon: int, years: int, warmup_years: int = 2, swing_n: int = 5) -> pd.DataFrame:
    px = get_prices(yf_symbol(ticker, market))
    bench = get_prices(BENCHMARK[market])
    if px.empty or len(px) < 1500:
        return pd.DataFrame()
    feat = analogs.build_features(px, bench, horizon)
    close = px["Close"]
    ma200 = close.rolling(200).mean()
    end = len(px) - 1 - horizon                       # sonucu bilinen son tarih
    start_date = px.index[end] - pd.DateOffset(years=years + warmup_years)
    start = max(int(np.searchsorted(px.index, start_date)), 600)
    rows = []
    for pos in range(start, end + 1, horizon):
        d = px.index[pos]
        pred = analogs.predict(feat, d, horizon)
        if pred is None:
            continue
        st = structure.analyze(px.iloc[: pos + 1], swing_n)           # o güne kadarki veri
        summ = structure.summarize(st, structure.event_study(st, horizon), 10)
        above = close.iloc[pos] > ma200.iloc[pos]
        r120 = close.iloc[pos] / close.iloc[pos - 120] - 1
        trend = 1.0 if above and r120 > 0 else (-1.0 if not above and r120 < 0 else 0.0)
        rows.append({"hisse": ticker, "tarih": d, "p_up": pred["p_up"], "base": pred["base_rate"],
                     "yapi": summ["score"], "trend": trend,
                     "son_olay": (summ["last"]["yon"] + " " + summ["last"]["tur"]) if summ["last"] and summ["last"]["bar_once"] <= 10 else "",
                     "fwd": close.iloc[pos + horizon] / close.iloc[pos] - 1})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # Analog modelin becerisi: yalnızca sonucu o tarihte BİLİNEN önceki tahminlerden (son 36 tanesi)
    y = (df["fwd"] > 0).astype(float)
    b_model = (df["p_up"] - y) ** 2
    b_base = (df["base"] - y) ** 2
    skill = 1 - b_model.shift(1).rolling(36, min_periods=12).mean() / b_base.shift(1).rolling(36, min_periods=12).mean()
    df["skill"] = skill.fillna(0)
    df["analog"] = np.clip((df["p_up"] - df["base"]) / 0.15, -1, 1)
    wa = W["analog"] * np.clip(0.25 + df["skill"] * 15, 0.1, 1.0)
    df["skor"] = (df["analog"] * wa + df["yapi"] * W["yapı"] + df["trend"] * W["trend"]) / (wa + W["yapı"] + W["trend"])
    df["sinyal"] = np.where(df["skor"] >= BUY_TH, "AL", np.where(df["skor"] <= SELL_TH, "SAT", "BEKLE"))
    cutoff = px.index[end] - pd.DateOffset(years=years)
    return df[df["tarih"] >= cutoff]                                   # ısınma dönemini at


def strategies(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Her strateji için 'AL' maskesi."""
    return {
        "Birleşik motor (AL)": df["sinyal"] == "AL",
        "Birleşik motor (SAT)": df["sinyal"] == "SAT",
        "Sadece benzer senaryolar (p ≥ taban+5)": df["p_up"] >= df["base"] + 0.05,
        "Sadece yukarı CHoCH (son 10 gün)": df["son_olay"] == "yukarı CHoCH",
        "Sadece yukarı BOS (son 10 gün)": df["son_olay"] == "yukarı BOS",
        "Sadece aşağı kırılım (son 10 gün)": df["son_olay"].str.startswith("aşağı"),
        "Sadece trend (200G üstü + 6A pozitif)": df["trend"] == 1,
    }


def signal_table(df: pd.DataFrame) -> pd.DataFrame:
    rows = [{"Strateji": "Tüm gözlemler (karşılaştırma)", "Gözlem": len(df), "Yükselme oranı": (df["fwd"] > 0).mean(),
             "Ort. getiri": df["fwd"].mean(), "Medyan getiri": df["fwd"].median(), "Fark (ort.)": 0.0}]
    for name, m in strategies(df).items():
        s = df.loc[m, "fwd"]
        if len(s) == 0:
            continue
        # Fark: aynı tarihlerdeki tüm hisselerin ortalamasına göre (piyasa etkisini ayıklar)
        same_day = df.groupby("tarih")["fwd"].transform("mean")[m]
        rows.append({"Strateji": name, "Gözlem": len(s), "Yükselme oranı": (s > 0).mean(), "Ort. getiri": s.mean(),
                     "Medyan getiri": s.median(), "Fark (ort.)": (s - same_day).mean()})
    return pd.DataFrame(rows)


def portfolio(df: pd.DataFrame, mask: pd.Series, horizon: int, cost: float) -> dict:
    """Her dönem AL sinyali veren hisselere eşit ağırlık; sinyal yoksa nakit (getiri 0 kabul edildi).
    Karşılaştırma: aynı hisselere her dönem eşit ağırlıkla yatırım."""
    d = df.assign(m=mask)
    # Hisseler farklı günlerde işlem görebildiği için dönemleri haftaya yuvarla
    d["donem"] = d["tarih"].dt.to_period("W")
    g = d.groupby("donem")
    strat = g.apply(lambda x: x.loc[x["m"], "fwd"].mean() - cost if x["m"].any() else 0.0, include_groups=False)
    bench = g["fwd"].mean()
    out = {}
    per_year = 252 / horizon
    for name, r in (("Strateji", strat), ("Eşit ağırlık hepsi", bench)):
        eq = (1 + r).cumprod()
        yrs = len(r) / per_year
        out[name] = {"Toplam getiri": eq.iloc[-1] - 1, "Yıllık (CAGR)": eq.iloc[-1] ** (1 / yrs) - 1,
                     "Maks. düşüş": (eq / eq.cummax() - 1).min(), "Dönem": len(r)}
    ex = strat - bench
    out["fark"] = {"Kazanan dönem oranı": (ex > 0).mean(), "Ort. dönem farkı": ex.mean(),
                   "t-istatistiği": ex.mean() / (ex.std() / np.sqrt(len(ex))) if ex.std() > 0 else np.nan,
                   "Yatırımda olunan dönem": float((g["m"].any()).mean())}
    out["egriler"] = pd.DataFrame({"Strateji": (1 + strat).cumprod(), "Eşit ağırlık hepsi": (1 + bench).cumprod()})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", choices=["BIST", "ABD"], default="BIST")
    ap.add_argument("--years", type=int, default=8)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--cost", type=float, default=0.002, help="dönem başına işlem maliyeti (alış+satış)")
    a = ap.parse_args()
    universe = BIST_DEFAULT if a.market == "BIST" else US_DEFAULT
    t0 = time.time()
    parts = []
    for t in universe:
        r = run_stock(t, a.market, a.horizon, a.years)
        print(f"  {t:7s} {len(r):4d} test tarihi")
        parts.append(r)
    df = pd.concat(parts, ignore_index=True)
    outdir = os.path.join(os.path.dirname(__file__), "backtest_sonuclari")
    os.makedirs(outdir, exist_ok=True)
    df.to_csv(os.path.join(outdir, f"{a.market}_gozlemler.csv"), index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 220)
    pd.set_option("display.float_format", lambda v: f"{v:,.3f}")
    print(f"\n{a.market}: {df['hisse'].nunique()} hisse, {len(df)} gözlem, "
          f"{df['tarih'].min().date()} – {df['tarih'].max().date()}, ufuk {a.horizon} gün ({time.time() - t0:.0f} sn)\n")
    tab = signal_table(df)
    print(tab.to_string(index=False))
    tab.to_csv(os.path.join(outdir, f"{a.market}_sinyal_tablosu.csv"), index=False, encoding="utf-8-sig")
    print("\nPortföy simülasyonu (işlem maliyeti dönem başına %.2f%%):" % (a.cost * 100))
    for name in ["Birleşik motor (AL)", "Sadece yukarı CHoCH (son 10 gün)", "Sadece benzer senaryolar (p ≥ taban+5)", "Sadece trend (200G üstü + 6A pozitif)"]:
        p = portfolio(df, strategies(df)[name], a.horizon, a.cost)
        print(f"\n  {name}")
        for k in ("Strateji", "Eşit ağırlık hepsi"):
            v = p[k]
            print(f"    {k:20s} toplam {v['Toplam getiri']:+9.1%}  yıllık {v['Yıllık (CAGR)']:+7.1%}  maks. düşüş {v['Maks. düşüş']:+7.1%}")
        f = p["fark"]
        print(f"    Stratejinin kazandığı dönem: {f['Kazanan dönem oranı']:.0%}  ort. fark/dönem {f['Ort. dönem farkı']:+.2%}  "
              f"t={f['t-istatistiği']:.2f}  yatırımda: {f['Yatırımda olunan dönem']:.0%}")
        p["egriler"].to_csv(os.path.join(outdir, f"{a.market}_egri_{name.split(' (')[0].replace(' ', '_')}.csv"), encoding="utf-8-sig")


if __name__ == "__main__":
    main()
