"""Karar Motoru birim ve doğruluk testleri.   Çalıştırma:  python -m pytest tests -v"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analogs  # noqa: E402
import fundamentals  # noqa: E402
import gurus  # noqa: E402
import signals  # noqa: E402
import structure  # noqa: E402
from data import BENCHMARK, get_prices  # noqa: E402


# ---------------------------------------------------------------- yardımcılar
def zigzag(points, bars_per_leg=10, start="2020-01-01"):
    """Verilen dönüm noktalarından doğrusal zikzak fiyat serisi üretir."""
    closes = []
    for a, b in zip(points[:-1], points[1:]):
        closes.extend(np.linspace(a, b, bars_per_leg, endpoint=False))
    closes.append(points[-1])
    c = pd.Series(closes, index=pd.bdate_range(start, periods=len(closes)))
    return pd.DataFrame({"Open": c, "High": c * 1.002, "Low": c * 0.998, "Close": c, "Volume": 1000.0})


@pytest.fixture(scope="module")
def thyao():
    return get_prices("THYAO.IS")


@pytest.fixture(scope="module")
def xu100():
    return get_prices(BENCHMARK["BIST"])


# ---------------------------------------------------------------- yapı (CHoCH / BOS)
def test_structure_detects_choch_then_bos():
    # Düşen tepeler/dipler (düşüş yapısı) → son düşük tepenin kırılması (CHoCH) → yeni tepe (BOS)
    px = zigzag([110, 100, 105, 95, 100, 90, 95, 85, 98, 90, 104, 96, 110])
    ev = structure.analyze(px, n=3)["events"]
    seq = list(zip(ev["yon"], ev["tur"]))
    assert ("aşağı", "BOS") in seq or ("aşağı", "CHoCH") in seq, seq
    first_up = next(i for i, s in enumerate(seq) if s[0] == "yukarı")
    assert seq[first_up] == ("yukarı", "CHoCH"), seq           # düşüşten sonra ilk yukarı kırılım CHoCH
    assert ("yukarı", "BOS") in seq[first_up + 1:], seq          # ardından trend devamı BOS


def test_structure_broken_level_and_invalidation():
    px = zigzag([110, 100, 105, 95, 100, 90, 95, 85, 98, 90, 104, 96, 110])
    ev = structure.analyze(px, n=3)["events"]
    ch = ev[(ev["yon"] == "yukarı") & (ev["tur"] == "CHoCH")].iloc[0]
    assert ch["kapanis"] > ch["seviye"]                          # kapanışla kırıldı
    assert ch["gecersizlik"] < ch["seviye"]                      # geçersizlik kırılan seviyenin altında
    assert abs(ch["gecersizlik"] - 85 * 0.998) < 0.5             # kırılımdan önceki dip (85)


def test_structure_no_lookahead(thyao):
    """Geçmişteki bir günde çalıştırılan analiz, bugün çalıştırılanın o güne kadarki kısmıyla birebir aynı olmalı."""
    full = structure.analyze(thyao, 5)["events"]
    for k in (len(thyao) - 500, len(thyao) - 120, len(thyao) - 7):
        part = structure.analyze(thyao.iloc[:k], 5)["events"]
        ref = full[full["i"] < k].reset_index(drop=True)
        cols = ["i", "yon", "tur", "seviye", "gecersizlik"]
        pd.testing.assert_frame_equal(part[cols].reset_index(drop=True), ref[cols])


def test_event_study_excludes_unfinished_events(thyao):
    st = structure.analyze(thyao, 5)
    study = structure.event_study(st, 20)
    assert (study["isabet"].between(0, 1)).all()
    assert (study["medyan_getiri"].abs() < 2).all()


# ---------------------------------------------------------------- analog model
def test_analog_no_leakage(thyao, xu100):
    """Bir tarihteki tahmin, o tarihten sonraki veriler hiç yokmuş gibi yapılanla aynı olmalı."""
    feat_full = analogs.build_features(thyao, xu100, 20)
    for back in (400, 60):
        d = thyao.index[-back]
        feat_cut0 = analogs.build_features(thyao.loc[:d], xu100.loc[:d], 20)
        # Özellik değerleri de birebir aynı olmalı (gelecekten bilgi sızmıyor)
        pd.testing.assert_frame_equal(feat_full.loc[:d, analogs.FEATURES], feat_cut0[analogs.FEATURES])
        p_full = analogs.predict(feat_full, d, 20)
        feat_cut = analogs.build_features(thyao.loc[:d], xu100.loc[:d], 20)
        p_cut = analogs.predict(feat_cut, d, 20)
        assert p_full["p_up"] == pytest.approx(p_cut["p_up"], abs=1e-9)
        assert p_full["median_ret"] == pytest.approx(p_cut["median_ret"], abs=1e-9)


def test_analog_neighbors_are_spaced_and_in_past(thyao, xu100):
    feat = analogs.build_features(thyao, xu100, 20)
    d = feat.index[-1]
    p = analogs.predict(feat, d, 20)
    dates = p["analogs"]["tarih"].sort_values()
    pos = [feat.index.get_loc(x) for x in dates]
    assert np.diff(pos).min() > 10                               # aynı olayı tekrar tekrar sayma
    assert max(pos) <= feat.index.get_loc(d) - 20                # sonucu bilinmeyen gün kullanılmadı
    assert 0 < p["p_up"] < 1 and p["n"] == 40


def test_walk_forward_skill_is_finite(thyao, xu100):
    wf = analogs.walk_forward(analogs.build_features(thyao, xu100, 20), 20, years=2)
    assert wf["n"] > 30 and np.isfinite(wf["skill"])


# ---------------------------------------------------------------- temel analiz
def _fin_tables():
    cols = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31")]
    bs = pd.DataFrame({cols[0]: {"Total Assets": 1000, "Current Assets": 500, "Current Liabilities": 200,
                                 "Long Term Debt": 100, "Total Debt": 150, "Stockholders Equity": 600,
                                 "Ordinary Shares Number": 100, "Retained Earnings": 300,
                                 "Total Liabilities Net Minority Interest": 400},
                       cols[1]: {"Total Assets": 900, "Current Assets": 400, "Current Liabilities": 200,
                                 "Long Term Debt": 120, "Total Debt": 170, "Stockholders Equity": 500,
                                 "Ordinary Shares Number": 100, "Retained Earnings": 250,
                                 "Total Liabilities Net Minority Interest": 400}})
    inc = pd.DataFrame({cols[0]: {"Total Revenue": 800, "Gross Profit": 400, "Net Income": 100, "EBIT": 150},
                        cols[1]: {"Total Revenue": 700, "Gross Profit": 330, "Net Income": 70, "EBIT": 110}})
    cf = pd.DataFrame({cols[0]: {"Operating Cash Flow": 140, "Free Cash Flow": 90},
                       cols[1]: {"Operating Cash Flow": 100, "Free Cash Flow": 60}})
    info = {"marketCap": 1500, "trailingPE": 15, "priceToBook": 2.5, "enterpriseValue": 1600, "sector": "Industrials"}
    return {"bs": bs, "is": inc, "cf": cf, "info": info}


def test_piotroski_perfect_company():
    m = fundamentals.analyze(_fin_tables())
    # Hepsi iyileşiyor: ROA+, CFO+, ΔROA+, CFO>NI, borç↓, cari oran↑, sulandırma yok, marj↑, devir hızı↑
    assert m["piotroski"] == 9 and m["piotroski_n"] == 9
    assert m["roe"] == pytest.approx(100 / 600)
    assert m["fcf_yield"] == pytest.approx(90 / 1500)
    assert m["current_ratio"] == pytest.approx(2.5)
    z = 1.2 * 300 / 1000 + 1.4 * 300 / 1000 + 3.3 * 150 / 1000 + 0.6 * 1500 / 400 + 800 / 1000
    assert m["altman_z"] == pytest.approx(z)


def test_piotroski_detects_deterioration():
    f = _fin_tables()
    f["bs"].loc["Ordinary Shares Number", f["bs"].columns[0]] = 130      # hisse sulandırması
    f["cf"].loc["Operating Cash Flow", f["cf"].columns[0]] = 50          # nakit akışı < net kâr
    m = fundamentals.analyze(f)
    assert m["piotroski_tests"]["Hisse sulandırması yok"] is False or not m["piotroski_tests"]["Hisse sulandırması yok"]
    assert not m["piotroski_tests"]["Nakit akışı > net kâr (kâr kalitesi)"]
    assert m["piotroski"] == 7


def test_fundamental_score_handles_missing_data():
    empty = {"bs": pd.DataFrame(), "is": pd.DataFrame(), "cf": pd.DataFrame(), "info": {}}
    score, comp = fundamentals.fundamental_score(fundamentals.analyze(empty))
    assert score == 0.5                                          # veri yoksa nötr


def test_bank_excludes_meaningless_ratios():
    f = _fin_tables()
    f["info"]["sector"] = "Financial Services"
    _, comp = fundamentals.fundamental_score(fundamentals.analyze(f))
    assert comp["FCF verimi"] is None and comp["Altman Z"] is None and comp["Borç/Özkaynak"] is None


# ---------------------------------------------------------------- ünlü yatırımcılar
def test_guru_checks_on_good_company():
    m = fundamentals.analyze(_fin_tables())
    checks = {c["guru"]: c for c in gurus.guru_checks(m, {"above_ma200": True, "ret_252": 0.2, "dd_52w": -0.05})}
    assert checks["Piotroski (değer + iyileşme)"]["passed"] == 2
    assert 0 <= gurus.guru_score(list(checks.values())) <= 1


@pytest.mark.parametrize("company,issuer,expected", [
    ("Bank of America Corporation", "BANK OF AMER CORP", True),
    ("Ally Financial Inc.", "ALLY FINL INC", True),
    ("Occidental Petroleum Corporation", "OCCIDENTAL PETE CORP", True),
    ("Amazon.com, Inc.", "AMAZON COM INC", True),
    ("PDD Holdings Inc.", "PDD HOLDINGS INC", True),
    ("Bank of America Corporation", "BANK NEW YORK MELLON CORP", False),
    ("Apple Inc.", "APPLE HOSPITALITY REIT INC", False),
    ("Capital One Financial Corporation", "CAPITAL SOUTHWEST CORP", False),
    ("Meta Platforms, Inc.", "METAL SKY STAR ACQUISITION", False),
])
def test_13f_name_matching(company, issuer, expected):
    assert gurus._names_match(gurus._norm(company), gurus._norm(issuer)) is expected


# ---------------------------------------------------------------- uçtan uca sinyal
@pytest.mark.parametrize("ticker,market", [("THYAO", "BIST"), ("AKBNK", "BIST"), ("AAPL", "ABD")])
def test_signal_end_to_end(ticker, market):
    r = signals.analyze_ticker(ticker, market, 20)
    assert r["signal"] in {"AL", "SAT", "BEKLE"}
    assert -1 <= r["score"] <= 1
    assert all(-1 <= v <= 1 for v in r["parts"].values())
    rk = r["risk"]
    assert rk["stop"] < r["price"] < rk["target"]
    assert 0 <= rk["max_weight"] <= 0.10
    row = signals.summary_row(r)
    assert row["Sinyal"] == r["signal"] and row["Yapı"] != ""


def test_unknown_ticker_does_not_crash():
    r = signals.analyze_ticker("BOYLEBIRHISSEYOK", "BIST", 20)
    assert "error" in r


def test_sabah_ozeti_acik_seans_mumunu_atar():
    import seviyeler
    px = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.to_datetime(["2026-12-22", "2026-12-23"]))
    tz = "Europe/Istanbul"
    assert len(seviyeler.kapanmis_mumlar(px, pd.Timestamp("2026-12-23 11:00", tz=tz))) == 1
    assert len(seviyeler.kapanmis_mumlar(px, pd.Timestamp("2026-12-23 19:00", tz=tz))) == 2
    assert len(seviyeler.kapanmis_mumlar(px, pd.Timestamp("2026-12-24 08:00", tz=tz))) == 2


def test_seviye_stop_alis_bolgesinin_altinda():
    import seviyeler
    rng = np.random.default_rng(3)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, 900)))
    px = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6},
                      index=pd.bdate_range("2022-01-03", periods=900))
    adaylar = [r for n in range(300, 900, 10) if (r := seviyeler.seviye("X", px.iloc[:n])) and r["aday"]]
    assert adaylar
    for r in adaylar:
        assert r["stop"] < r["alis_alt"] < r["alis_ust"] and r["fiyat"] > r["alis_alt"] and r["risk%"] > 0


# Uydurma ekstre (gerçek hesap verisi değildir)
_EKSTRE = """01/02/26 - 05/02/26 HESAP EKSTRESİ
Nakit Bakiye : 1000.50 TRY
Toplam Portföy Değeri : 7000.500000 TRY
THYAO - Türk Hava Yolları 10 280,00 TRY 200,00 TRY 3000,00 TRY
XYZ - Örnek Portföy Para Pi... 1500 2,00 TRY 0,00 TRY 3000,00 TRY
01/02/26 11:01:17 Limit Emri ASELS Satış Gerçekleşti TRY 25 - 25 345,50 0,00 8637,50"""


def test_ekstre_metni_okunur():
    import datetime
    import ekstre
    r = ekstre.metinden(_EKSTRE)
    assert list(r["poz"]["Sembol"]) == ["THYAO", "XYZ"]
    assert r["nakit"] == 1000.5 and r["toplam"] == 7000.5 and r["tarih"] == datetime.date(2026, 2, 5)
    assert r["poz"]["Değer"].sum() + r["nakit"] == r["toplam"]


def test_ekstre_sayi_bicimleri():
    from ekstre import sayi
    assert [sayi(x) for x in ("64269,91", "30338.29", "1.234,56", "1,234.56", "-1195,00")] == [64269.91, 30338.29, 1234.56, 1234.56, -1195.0]
    assert sayi("1.234", binlik_nokta=True) == 1234 and sayi("1.234") == 1.234


def test_ekstre_inceleme_ve_yogunlasma():
    import ekstre
    c = np.r_[np.linspace(100, 150, 200), np.linspace(150, 120, 60), np.linspace(120, 300, 100)]
    px = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6},
                      index=pd.bdate_range("2024-01-01", periods=len(c)))
    r = ekstre.metinden(_EKSTRE)
    z = ekstre.incele(r["poz"], r["nakit"], fiyat=lambda s: px)
    t = z["tablo"].set_index("Sembol")
    assert t.loc["XYZ", "Tür"] == "Fon" and t.loc["XYZ", "Değer (TL)"] == 3000
    assert abs(t.loc["THYAO", "Değer (TL)"] - 3000) < 1e-6 and 0 < t.loc["THYAO", "Stop"] < 300
    assert abs(z["toplam"] - 7000.5) < 1e-6
    assert any("THYAO" in n and "yoğunlaşma" in n for n in z["notlar"])
    # fiyat alınamazsa ekstredeki değer korunur
    z = ekstre.incele(r["poz"], r["nakit"], fiyat=lambda s: pd.DataFrame())
    assert abs(z["toplam"] - 7000.5) < 1e-6 and any("alınamadı" in n for n in z["notlar"])


def test_ekstre_uygulama_ekran_goruntusu(monkeypatch):
    import ekstre
    monkeypatch.setattr(ekstre, "_ocr_satirlari", lambda b: [
        "Portföyüm", "THYAO ₺3.000,00", "10 adet %7,14", "ENKAL t7.795,00", "1.250 adet -%12"])
    p = ekstre.fotodan(b"")["poz"].set_index("Sembol")
    assert list(p.index) == ["THYAO", "ENKAI"]
    assert p.loc["THYAO", "Adet"] == 10 and p.loc["ENKAI", "Adet"] == 1250 and p.loc["ENKAI", "Değer"] == 7795


def test_bos_donen_son_gun_tamamlanir():
    from data import son_gunu_ekle
    df = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.to_datetime(["2026-12-21", "2026-12-22"]))
    son = pd.DataFrame({"Close": [3.0]}, index=pd.to_datetime(["2026-12-23"]))
    assert list(son_gunu_ekle(df, son)["Close"]) == [1.0, 2.0, 3.0]
    assert len(son_gunu_ekle(df, df.iloc[-1:])) == 2 and len(son_gunu_ekle(df, pd.DataFrame())) == 2
