"""Tanınmış yatırımcıların yayımlanmış kriterlerine dayalı taramalar + SEC 13F portföyleri.

Not: Kriterler bu yatırımcıların kitap/mektuplarında anlattığı kuralların
basitleştirilmiş, nicel yorumlarıdır; onların gerçek kararlarının birebir kopyası değildir.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

import numpy as np

from data import disk_cache


def _ok(x, cond):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else bool(cond(x))


def guru_checks(m: dict, tech: dict) -> list[dict]:
    """m: fundamentals.analyze çıktısı, tech: teknik özet (ret_252, above_ma200, dd_52w)."""
    roe_hist = m.get("roe_hist", [])
    rules = {
        "Benjamin Graham (defansif değer)": {
            "F/K < 15": _ok(m["pe"], lambda x: 0 < x < 15),
            "F/K × PD/DD < 22.5": _ok(m["pe"] * m["pb"] if not np.isnan(m["pe"]) and not np.isnan(m["pb"]) else np.nan, lambda x: 0 < x < 22.5),
            "Cari oran > 2": None if m["is_financial"] else _ok(m["current_ratio"], lambda x: x > 2),
            "Kârlı (ROA > 0)": _ok(m["roa"], lambda x: x > 0),
            "Temettü ödüyor": _ok(m["div_yield"], lambda x: x > 0),
        },
        "Warren Buffett (kaliteli işletme)": {
            "ROE > %15": _ok(m["roe"], lambda x: x > 0.15),
            "Son yıllarda ROE istikrarlı > %12": (all(r > 0.12 for r in roe_hist) if len(roe_hist) >= 3 else None),
            "Düşük borç (B/Ö < 0.5)": None if m["is_financial"] else _ok(m["debt_to_equity"], lambda x: x < 0.5),
            "Pozitif serbest nakit akışı": None if m["is_financial"] else _ok(m["fcf"], lambda x: x > 0),
            "Yüksek net marj (> %10)": _ok(m["net_margin"], lambda x: x > 0.10),
        },
        "Peter Lynch (makul fiyata büyüme)": {
            "PEG < 1": _ok(m["peg"], lambda x: 0 < x < 1),
            "Gelir büyümesi > %10": _ok(m["rev_growth"], lambda x: x > 0.10),
            "B/Ö < 0.8": None if m["is_financial"] else _ok(m["debt_to_equity"], lambda x: x < 0.8),
            "F/K < 25": _ok(m["pe"], lambda x: 0 < x < 25),
        },
        "Joel Greenblatt (sihirli formül)": {
            "Kazanç verimi (EBIT/EV) > %8": None if m["is_financial"] else _ok(m["earnings_yield"], lambda x: x > 0.08),
            "Sermaye getirisi > %20": None if m["is_financial"] else _ok(m["roc"], lambda x: x > 0.20),
        },
        "Piotroski (değer + iyileşme)": {
            "F-skoru ≥ 7": _ok(m["piotroski"] if m["piotroski_n"] >= 7 else np.nan, lambda x: x >= 7),
            "PD/DD < 3": _ok(m["pb"], lambda x: 0 < x < 3),
        },
        "William O'Neil / trend takipçileri": {
            "Fiyat 200 günlük ortalamanın üstünde": tech.get("above_ma200"),
            "12 aylık getiri > %10": _ok(tech.get("ret_252", np.nan), lambda x: x > 0.10),
            "52 haftalık zirveye %15'ten yakın": _ok(tech.get("dd_52w", np.nan), lambda x: x > -0.15),
            "Gelir büyümesi > %15": _ok(m["rev_growth"], lambda x: x > 0.15),
        },
    }
    out = []
    for guru, crit in rules.items():
        known = {k: v for k, v in crit.items() if v is not None}
        n = len(known)
        passed = sum(known.values())
        out.append({
            "guru": guru,
            "criteria": crit,
            "passed": passed,
            "known": n,
            "ratio": passed / n if n else np.nan,
            "verdict": (None if n < max(2, len(crit) // 2) else passed / n >= 0.75),
        })
    return out


def guru_score(checks: list[dict]) -> float:
    vals = [c["ratio"] for c in checks if c["known"] >= 2 and not np.isnan(c["ratio"])]
    return float(np.mean(vals)) if vals else 0.5


# ---------------- SEC 13F: ünlü fonların gerçek portföyleri (ABD hisseleri) ----------------
SUPERINVESTORS = {
    "Berkshire Hathaway (Warren Buffett)": "0001067983",
    "Pershing Square (Bill Ackman)": "0001336528",
    "Scion (Michael Burry)": "0001649339",
    "Appaloosa (David Tepper)": "0001656456",
    "Himalaya Capital (Li Lu)": "0001709323",
    "Baupost (Seth Klarman)": "0001061768",
    "Duquesne (Stanley Druckenmiller)": "0001536411",
}


def _sec_get(url: str) -> bytes:
    # SEC bir User-Agent ister; istenirse SEC_USER_AGENT ile kendi iletişim bilginizi verebilirsiniz.
    ua = os.environ.get("SEC_USER_AGENT") or "KararMotoru/1.0 personal-research"
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


@disk_cache(ttl_hours=24 * 7)
def latest_13f(cik: str) -> dict:
    sub = json.loads(_sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json"))
    rec = sub["filings"]["recent"]
    for form, acc, date in zip(rec["form"], rec["accessionNumber"], rec["reportDate"]):
        if form == "13F-HR":
            break
    else:
        return {"date": None, "holdings": {}}
    acc_nd = acc.replace("-", "")
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_nd}/"
    idx = json.loads(_sec_get(base + "index.json"))
    xmls = [i["name"] for i in idx["directory"]["item"] if i["name"].lower().endswith(".xml") and "primary_doc" not in i["name"].lower()]
    holdings: dict[str, float] = {}
    for name in xmls:
        root = ET.fromstring(_sec_get(base + name))
        for it in root.iter():
            if it.tag.split("}")[-1] != "infoTable":
                continue
            fields = {c.tag.split("}")[-1]: (c.text or "") for c in it}
            issuer = fields.get("nameOfIssuer", "").strip()
            val = float(fields.get("value", "0") or 0)
            holdings[issuer] = holdings.get(issuer, 0) + val
    total = sum(holdings.values()) or 1
    return {"date": date, "holdings": {k: v / total for k, v in sorted(holdings.items(), key=lambda kv: -kv[1])}}


def _norm(s: str) -> str:
    s = re.sub(r"[^A-Z0-9 ]", " ", s.upper())
    s = re.sub(r"\b(INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LIMITED|PLC|HOLDINGS?|HLDNGS|GROUP|"
               r"CLASS|CL|COM|NEW|DEL|THE|FORMERLY|SPONSORED|ADR|ADS|SHS|CAP|STK|ORD|[A-Z])\b", " ", s)
    return " ".join(s.split())


def _tok_match(a: str, b: str) -> bool:
    """13F adları kısaltılır (AMER→AMERICA, FINL→FINANCIAL, PETE→PETROLEUM): kısa kelime aynı harfle
    başlıyor ve harfleri uzun kelimede sırayla geçiyorsa eşit say."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) < 3 or short[0] != long_[0]:
        return False
    it = iter(long_)
    return all(ch in it for ch in short)


def _names_match(target: str, issuer: str) -> bool:
    t, i = target.split(), issuer.split()
    if not t or not i:
        return False
    if len(t) == 1 or len(i) == 1:  # tek kelimelik ad: diğeri de tek kelime ve birebir aynı olmalı
        return t == i and len(t[0]) >= 3      # (APPLE ≠ APPLE HOSPITALITY REIT)
    return _tok_match(t[0], i[0]) and _tok_match(t[1], i[1])


def superinvestor_holders(company_name: str, portfolios: dict) -> list[tuple[str, float]]:
    """Şirket adını 13F ihraççı adlarıyla eşleştirir; [(fon, portföy ağırlığı)] döner."""
    target = _norm(company_name)
    if not target:
        return []
    hits = []
    for fund, p in portfolios.items():
        for issuer, w in p.get("holdings", {}).items():
            if _names_match(target, _norm(issuer)):
                hits.append((fund, w))
                break
    return hits
