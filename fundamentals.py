"""Bilanço / gelir tablosu / nakit akışı analizi: Piotroski F, Altman Z, FCF verimi vb."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def _row(df: pd.DataFrame, names: list[str], col: int = 0) -> float:
    if df is None or df.empty or col >= df.shape[1]:
        return np.nan
    for n in names:
        if n in df.index:
            v = df.loc[n].iloc[col]
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if not math.isnan(v):
                return v
    return np.nan


def _div(a, b):
    if b is None or a is None or np.isnan(a) or np.isnan(b) or b == 0:
        return np.nan
    return a / b


TA = ["Total Assets"]
CA = ["Current Assets"]
CL = ["Current Liabilities"]
TL = ["Total Liabilities Net Minority Interest", "Total Liabilities"]
LTD = ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"]
TD = ["Total Debt"]
EQ = ["Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"]
RE = ["Retained Earnings"]
SH = ["Ordinary Shares Number", "Share Issued"]
CASH = ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"]
REV = ["Total Revenue", "Operating Revenue"]
GP = ["Gross Profit"]
NI = ["Net Income", "Net Income Common Stockholders"]
EBIT = ["EBIT", "Operating Income"]
CFO = ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]
FCF = ["Free Cash Flow"]
CAPEX = ["Capital Expenditure"]


def analyze(f: dict) -> dict:
    """Ham tablolardan metrik sözlüğü üretir. Eksik veri NaN olarak kalır."""
    bs, inc, cf, info = f["bs"], f["is"], f["cf"], f["info"]
    m: dict = {}

    ta0, ta1 = _row(bs, TA, 0), _row(bs, TA, 1)
    ni0, ni1 = _row(inc, NI, 0), _row(inc, NI, 1)
    cfo0 = _row(cf, CFO, 0)
    rev0, rev1 = _row(inc, REV, 0), _row(inc, REV, 1)
    gp0, gp1 = _row(inc, GP, 0), _row(inc, GP, 1)
    eq0 = _row(bs, EQ, 0)
    fcf0 = _row(cf, FCF, 0)
    if np.isnan(fcf0):
        fcf0 = cfo0 + _row(cf, CAPEX, 0)
    mcap = float(info.get("marketCap") or np.nan)

    m["roa"] = _div(ni0, ta0)
    m["roe"] = _div(ni0, eq0)
    m["net_margin"] = _div(ni0, rev0)
    m["gross_margin"] = _div(gp0, rev0)
    m["rev_growth"] = _div(rev0 - rev1, abs(rev1)) if not np.isnan(rev1) else np.nan
    m["fcf"] = fcf0
    m["fcf_yield"] = _div(fcf0, mcap)
    m["cfo_to_ni"] = _div(cfo0, ni0) if ni0 and ni0 > 0 else np.nan
    m["debt_to_equity"] = _div(_row(bs, TD, 0), eq0)
    m["current_ratio"] = _div(_row(bs, CA, 0), _row(bs, CL, 0))
    m["pe"] = float(info.get("trailingPE") or np.nan)
    m["pb"] = float(info.get("priceToBook") or np.nan)
    m["peg"] = float(info.get("trailingPegRatio") or info.get("pegRatio") or np.nan)
    m["div_yield"] = float(info.get("dividendYield") or np.nan)
    m["mcap"] = mcap
    m["ev"] = float(info.get("enterpriseValue") or np.nan)
    m["earnings_yield"] = _div(_row(inc, EBIT, 0), m["ev"])
    # Greenblatt "return on capital" yaklaşık: EBIT / (net işletme sermayesi + duran varlık ~ TA - CA + (CA-CL))
    m["roc"] = _div(_row(inc, EBIT, 0), ta0 - _row(bs, CL, 0))
    # 3 yıllık ROE istikrarı (Buffett tipi)
    roes = [_div(_row(inc, NI, i), _row(bs, EQ, i)) for i in range(4)]
    m["roe_hist"] = [r for r in roes if not np.isnan(r)]

    # --- Piotroski F-skoru (0-9) ---
    tests = {}
    roa1 = _div(ni1, ta1)
    tests["ROA > 0"] = m["roa"] > 0 if not np.isnan(m["roa"]) else None
    tests["Faaliyet nakit akışı > 0"] = cfo0 > 0 if not np.isnan(cfo0) else None
    tests["ROA artıyor"] = m["roa"] > roa1 if not (np.isnan(m["roa"]) or np.isnan(roa1)) else None
    tests["Nakit akışı > net kâr (kâr kalitesi)"] = cfo0 > ni0 if not (np.isnan(cfo0) or np.isnan(ni0)) else None
    lev0, lev1 = _div(_row(bs, LTD, 0), ta0), _div(_row(bs, LTD, 1), ta1)
    tests["Uzun vadeli borç/aktif azalıyor"] = lev0 <= lev1 if not (np.isnan(lev0) or np.isnan(lev1)) else None
    cr1 = _div(_row(bs, CA, 1), _row(bs, CL, 1))
    tests["Cari oran artıyor"] = m["current_ratio"] > cr1 if not (np.isnan(m["current_ratio"]) or np.isnan(cr1)) else None
    sh0, sh1 = _row(bs, SH, 0), _row(bs, SH, 1)
    tests["Hisse sulandırması yok"] = sh0 <= sh1 * 1.001 if not (np.isnan(sh0) or np.isnan(sh1)) else None
    gm1 = _div(gp1, rev1)
    tests["Brüt marj artıyor"] = m["gross_margin"] > gm1 if not (np.isnan(m["gross_margin"]) or np.isnan(gm1)) else None
    at0, at1 = _div(rev0, ta0), _div(rev1, ta1)
    tests["Aktif devir hızı artıyor"] = at0 > at1 if not (np.isnan(at0) or np.isnan(at1)) else None
    known = [v for v in tests.values() if v is not None]
    m["piotroski_tests"] = tests
    m["piotroski"] = sum(known) if known else np.nan
    m["piotroski_n"] = len(known)

    # --- Altman Z (imalat formülü; banka/finans için anlamsız) ---
    tl0 = _row(bs, TL, 0)
    wc = _row(bs, CA, 0) - _row(bs, CL, 0)
    parts = [
        1.2 * _div(wc, ta0), 1.4 * _div(_row(bs, RE, 0), ta0), 3.3 * _div(_row(inc, EBIT, 0), ta0),
        0.6 * _div(mcap, tl0), 1.0 * _div(rev0, ta0),
    ]
    m["altman_z"] = float(np.sum(parts)) if not any(np.isnan(parts)) else np.nan
    m["sector"] = info.get("sector", "")
    m["name"] = info.get("longName") or info.get("shortName") or ""
    m["is_financial"] = (info.get("sector") or "").lower().startswith("financial")
    return m


def _bucket(x, good, bad):
    """x'i [0,1] aralığına doğrusal eşler: bad→0, good→1 (good<bad da olabilir)."""
    if x is None or np.isnan(x):
        return None
    return float(np.clip((x - bad) / (good - bad), 0, 1))


def fundamental_score(m: dict) -> tuple[float, dict]:
    """0-1 arası temel analiz skoru ve bileşenleri. Veri yoksa 0.5 (nötr)."""
    comp = {
        "Piotroski F": _bucket(m["piotroski"] / max(m["piotroski_n"], 1) * 9 if m["piotroski_n"] >= 5 else np.nan, 8, 3),
        # Bankalarda faaliyet nakit akışı mevduat hareketleriyle oynar; FCF anlamlı değil
        "FCF verimi": None if m["is_financial"] else _bucket(m["fcf_yield"], 0.08, -0.02),
        "ROE": _bucket(m["roe"], 0.20, 0.0),
        "Gelir büyümesi": _bucket(m["rev_growth"], 0.20, -0.10),
        "Borç/Özkaynak": None if m["is_financial"] else _bucket(m["debt_to_equity"], 0.3, 2.5),
        "Altman Z": None if m["is_financial"] else _bucket(m["altman_z"], 3.0, 1.8),
        "Kâr kalitesi (CFO/NI)": None if m["is_financial"] else _bucket(m["cfo_to_ni"], 1.2, 0.5),
    }
    vals = [v for v in comp.values() if v is not None]
    return (float(np.mean(vals)) if vals else 0.5), comp
