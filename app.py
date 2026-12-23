"""Karar Motoru — Streamlit arayüzü.  Çalıştırma:  streamlit run app.py"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ekstre
import gurus
import seviyeler
import signals
from data import BIST_DEFAULT, US_DEFAULT

st.set_page_config(page_title="Karar Motoru", layout="wide")
PORTFOLIO_FILE = os.path.join(os.path.dirname(__file__), "portfoy.csv")


def _secret(key: str, default=None):
    """Streamlit Cloud'da 'Secrets' ayarından okunur; yerelde .streamlit/secrets.toml yoksa varsayılan döner."""
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


# İnternette yayımlanınca şifre koruması: APP_PASSWORD Streamlit Cloud > Settings > Secrets'ta tanımlanır.
_pw = _secret("APP_PASSWORD")
if _pw and not st.session_state.get("authed"):
    st.title("Karar Motoru")
    entered = st.text_input("Şifre", type="password")
    if entered:
        if entered == _pw:
            st.session_state.authed = True
            st.rerun()
        else:
            st.error("Şifre yanlış.")
    st.stop()
SIGNAL_COLORS = {"AL": "#1a7f37", "SAT": "#cf222e", "BEKLE": "#9a6700", "VERİ YOK": "#6e7781"}


# ---------------- Sabah özeti (telefon için; uzun taramayı beklemeden açılır) ----------------
@st.cache_data(ttl=1800, show_spinner="Güncel fiyatlar alınıyor…")
def sabah_taramasi():
    return seviyeler.tara()


def tl(v: float) -> str:
    return f"{v:,.2f}".translate(str.maketrans(",.", ".,"))


def sabah_ozeti():
    st.subheader("☀️ BIST alış ve stop seviyeleri")
    adaylar, eksik, tarih = sabah_taramasi()
    if tarih is None:
        st.error("Fiyatlar alınamadı. Birkaç dakika sonra **Yenile**'ye basın.")
    else:
        st.caption(f"{tarih:%d.%m.%Y} kapanışına göre · {len(BIST_DEFAULT) - len(eksik)} hisse tarandı")
        if not adaylar:
            st.info("Şu an grafik AL sinyali veren hisse yok.")
    for r in adaylar:
        with st.container(border=True):
            uzak = (r["fiyat"] / r["alis_ust"] - 1) * 100
            durum = "🟢 Alış bölgesinde" if r["bolgede"] else f"🟡 Bölgenin %{uzak:.0f} üstünde, geri çekilme bekle"
            gun = "son kapanışta" if r["gun"] == 0 else f"{r['gun']} işlem günü önce"
            st.markdown(f"#### {r['hisse']} · {tl(r['fiyat'])} TL\n{durum}")
            st.markdown(f"**Alış:** {tl(r['alis_alt'])} – {tl(r['alis_ust'])}  \n"
                        f"**Stop:** :red[**{tl(r['stop'])}**] (risk %{r['risk%']:.0f})")
            st.caption(f"{r['olay'].split()[-1]}, {gun}" + ("" if r["ma200_ustu"] else " · ⚠️ 200 günlük ortalamanın altında"))
    if tarih is not None and eksik:
        st.caption("Verisi alınamayan: " + ", ".join(eksik))
    if st.button("Yenile", use_container_width=True):
        sabah_taramasi.clear()
        st.rerun()
    st.caption("Yatırım tavsiyesi değildir. 8 yıllık testte bu sinyaller, aynı hisselere rastgele günde girmekten "
               "anlamlı biçimde iyi sonuç vermedi. Seviyeleri risk sınırlamak için kullanın.")


# ---------------- Ekstre / fotoğraf ile portföy incelemesi ----------------
@st.cache_data(ttl=3600, show_spinner="E-postanızda Midas ekstresi aranıyor…")
def mail_ekstresi():
    return ekstre.mailden(_secret("GMAIL_ADRES"), _secret("GMAIL_UYGULAMA_SIFRESI"))


@st.cache_data(ttl=3600, show_spinner="Dosya okunuyor…", max_entries=5)
def dosya_ekstresi(b: bytes, pdf: bool):
    return ekstre.pdften(b) if pdf else ekstre.fotodan(b)


@st.cache_data(ttl=1800, show_spinner="Güncel fiyatlarla inceleniyor…", max_entries=10)
def ekstre_incele(poz: pd.DataFrame, nakit: float):
    return ekstre.incele(poz, nakit)


def portfoy_ekrani():
    st.subheader("💼 Portföyüm")
    mail_var = bool(_secret("GMAIL_ADRES") and _secret("GMAIL_UYGULAMA_SIFRESI"))
    # Posta kutusuna yalnızca site gerçek bir şifreyle korunuyorsa erişilir
    korumali = bool(_pw) and _pw not in ("BURAYA-SIFRENIZI-YAZIN", "buraya-kendi-sifreniz")
    kaynak = st.radio("Kaynak", ["📧 E-postam", "📷 Fotoğraf / PDF"], horizontal=True, label_visibility="collapsed",
                      index=0 if mail_var and korumali else 1)
    veri, foto = None, False
    if kaynak.startswith("📧"):
        if not korumali:
            st.warning("E-posta bağlantısı için önce Secrets'ta kendinize ait bir **APP_PASSWORD** belirleyin.")
        elif not mail_var:
            st.info("E-posta henüz bağlı değil. Streamlit'te **Manage app → ⋮ → Settings → Secrets** kutusuna "
                    "`GMAIL_ADRES` ve `GMAIL_UYGULAMA_SIFRESI` satırlarını ekleyin (KURULUM.md).")
        else:
            if st.button("E-postayı yeniden tara", use_container_width=True):
                mail_ekstresi.clear()
            try:
                veri = mail_ekstresi()
            except LookupError as e:
                st.info(str(e))
            except Exception:
                st.error("E-postaya bağlanılamadı. Adresi ve Gmail **uygulama şifresini** kontrol edin.")
    else:
        up = st.file_uploader("Ekstre PDF'i, ekstre fotoğrafı ya da Midas ekran görüntüsü", type=["pdf", "png", "jpg", "jpeg"])
        if up is not None:
            pdf = up.name.lower().endswith(".pdf")
            foto = not pdf
            try:
                veri = dosya_ekstresi(up.getvalue(), pdf)
            except Exception:
                st.error("Dosya okunamadı. Daha net bir fotoğraf ya da ekstrenin PDF halini deneyin.")
    if veri is None:
        return
    if not len(veri["poz"]):
        st.warning("Bu dosyada hisse satırı bulunamadı. Aşağıdaki tabloya elle ekleyebilirsiniz.")
    if veri["tarih"]:
        yas = (pd.Timestamp.now(tz="Europe/Istanbul").date() - veri["tarih"]).days
        st.caption(f"Ekstre tarihi: {veri['tarih']:%d.%m.%Y}")
        if yas > 7:
            st.warning(f"Bu ekstre **{yas} gün önceye** ait; sonraki alım satımlarınız içinde yok. "
                       "Midas uygulamasından yeni ekstre isteyin ya da tabloyu düzeltin.")
    if foto:
        st.warning("Fotoğraftan okunan rakamlar hatalı olabilir. Devam etmeden aşağıdaki tabloyu kontrol edin.")
    with st.expander("Pozisyonları düzelt", expanded=foto or not len(veri["poz"])):
        poz = st.data_editor(veri["poz"], num_rows="dynamic", hide_index=True, use_container_width=True, key="ekstre_poz")
        nakit = st.number_input("Nakit (TL)", value=float(veri["nakit"]), min_value=0.0, step=100.0)
    if not len(poz.dropna(subset=["Sembol"])):
        return
    if veri["toplam"]:
        okunan = float(veri["poz"]["Değer"].sum()) + veri["nakit"]
        if abs(okunan / veri["toplam"] - 1) > 0.01:
            st.info(f"Satırların toplamı ({tl(okunan)} TL) ekstrede yazan toplamla ({tl(veri['toplam'])} TL) tutmuyor. "
                    "Burada satırlar esas alındı; toplamı Midas uygulamasıyla karşılaştırın.")
    z = ekstre_incele(poz, nakit)
    d = z["tablo"]
    st.metric("Tahmini toplam", f"{tl(z['toplam'])} TL")
    dagilim = d.groupby("Tür")["Değer (TL)"].sum()
    if nakit:
        dagilim["Nakit"] = nakit
    st.caption(" · ".join(f"{k} %{v / z['toplam'] * 100:.0f}" for k, v in dagilim.sort_values(ascending=False).items() if z["toplam"]))
    st.markdown("#### Öne çıkanlar")
    for n in z["notlar"]:
        st.markdown("- " + n)
    st.markdown("#### Hisselerim")
    for r in d[d["Tür"].str.endswith("hissesi")].to_dict("records"):
        with st.container(border=True):
            fiyat = f" · {tl(r['Fiyat'])}" if pd.notna(r["Fiyat"]) else ""
            kz = f" · K/Z %{r['K/Z'] * 100:+.0f}" if pd.notna(r["K/Z"]) else ""
            st.markdown(f"**{r['Sembol']}**{fiyat}  \n{r['Durum']}{kz}"
                        + (f" · Pay %{r['Pay'] * 100:.1f}" if pd.notna(r["Pay"]) else ""))
            if pd.notna(r["Stop"]):
                kayip = f" (inerse ≈ {tl(r['Stop kaybı'])} TL kayıp)" if pd.notna(r["Stop kaybı"]) else ""
                st.markdown(f"**Stop:** :red[**{tl(r['Stop'])}**]{kayip}")
    diger = d[~d["Tür"].str.endswith("hissesi")]
    if len(diger):
        st.markdown("#### Fonlar ve diğerleri")
        st.caption("Güncel fiyat kaynağı olmadığı için okunan belgedeki değerler gösterilir; grafik analizi yapılmaz.")
        st.dataframe(diger[["Sembol", "Tür", "Değer (TL)", "Pay", "K/Z"]], hide_index=True, use_container_width=True,
                     column_config={"Değer (TL)": st.column_config.NumberColumn(format="%.0f"),
                                    "Pay": st.column_config.NumberColumn(format="percent"),
                                    "K/Z": st.column_config.NumberColumn(format="percent")})
    st.caption("Bunlar kurallara dayalı otomatik gözlemlerdir, yatırım tavsiyesi değildir.")


gorunum = st.radio("Görünüm", ["☀️ Sabah özeti", "💼 Portföyüm", "Detaylı analiz"], horizontal=True, label_visibility="collapsed")
if gorunum != "Detaylı analiz":
    if gorunum.startswith("💼"):
        portfoy_ekrani()
    else:
        sabah_ozeti()
    st.stop()

st.warning(
    "Bu uygulama bir **karar destek aracıdır**, yatırım tavsiyesi değildir. Olasılıklar geçmiş verinin "
    "istatistiksel özetidir; gelecek geçmişi tekrar etmek zorunda değildir. Emirleri Midas'ta kendiniz verin, "
    "**Model testi** sekmesinde modelin o hissede gerçekten işe yarayıp yaramadığına mutlaka bakın.",
    icon="⚠️",
)

# ---------------- Kenar çubuğu ----------------
with st.sidebar:
    st.header("Ayarlar")
    market = st.radio("Piyasa", ["BIST", "ABD"], horizontal=True)
    default = ", ".join(BIST_DEFAULT if market == "BIST" else US_DEFAULT)
    tickers_txt = st.text_area("Taranacak hisseler (virgülle)", default, height=140, key=f"tick_{market}")
    horizon = st.select_slider("Tahmin ufku (işlem günü)", [5, 10, 20, 60, 120], value=20)
    use_13f = market == "ABD" and st.checkbox(
        "Ünlü fonların 13F portföylerini kullan", value=True,
        help="Berkshire, Pershing Square, Appaloosa vb. fonların SEC'e bildirdiği son portföyler (haftada bir yenilenir).")
    st.markdown("**Grafik yapısı (CHoCH / BOS)**")
    tf = st.radio("Zaman dilimi", ["Günlük", "Haftalık"], horizontal=True)
    swing_n = st.select_slider("Swing büyüklüğü (mum)", [2, 3, 5, 8, 10], value=5 if tf == "Günlük" else 3,
                               help="Bir tepe/dip sayılması için sağında ve solunda kaç mumdan yüksek/alçak olmalı. "
                                    "Küçük değer = daha çok ve daha gürültülü sinyal; büyük değer = daha az ama daha önemli kırılımlar.")
    run = st.button("Taramayı çalıştır", type="primary", use_container_width=True)
    st.caption("Fiyatlar 6 saat, bilançolar 24 saat önbelleklenir. Veri: Yahoo Finance, SEC EDGAR.")

tickers = [t.strip().upper() for t in tickers_txt.replace("\n", ",").split(",") if t.strip()]


@st.cache_data(ttl=3600 * 24 * 7, show_spinner=False)
def load_portfolios() -> dict:
    out = {}
    for fund, cik in gurus.SUPERINVESTORS.items():
        try:
            out[fund] = gurus.latest_13f(cik)
        except Exception as e:  # ağ / SEC hatası
            out[fund] = {"date": None, "holdings": {}, "error": str(e)}
    return out


@st.cache_data(ttl=3600 * 6, show_spinner=False)
def run_one(t: str, mkt: str, h: int, with_13f: bool, tf: str = "Günlük", swing_n: int = 5) -> dict:
    ports = load_portfolios() if with_13f else None
    try:
        return signals.analyze_ticker(t, mkt, h, ports, timeframe=tf, swing_n=swing_n)
    except Exception as e:
        return {"ticker": t, "error": str(e)}


cfg = (market, tuple(tickers), horizon, use_13f, tf, swing_n)
if run or "results" not in st.session_state:
    prog = st.progress(0.0, "Analiz ediliyor…")
    res = {}
    for i, t in enumerate(tickers):
        prog.progress((i + 1) / len(tickers), f"{t} analiz ediliyor ({i + 1}/{len(tickers)})")
        res[t] = run_one(t, market, horizon, use_13f, tf, swing_n)
    prog.empty()
    st.session_state.results = res
    st.session_state.cfg = cfg

results: dict = st.session_state.get("results", {})
if st.session_state.get("cfg") != cfg:
    st.info("Ayarlar değişti — güncellemek için **Taramayı çalıştır**'a basın.")

tab_scan, tab_struct, tab_detail, tab_pf, tab_test, tab_guru, tab_help = st.tabs(
    ["📊 Sinyaller", "📈 Yapı kırılımları", "🔎 Hisse detayı", "💼 Portföyüm", "🧪 Model testi",
     "🧠 Ünlü yatırımcılar", "❓ Nasıl çalışır"])

# ---------------- Yapı kırılımları (CHoCH / BOS) ----------------
with tab_struct:
    ok = {t: r for t, r in results.items() if "error" not in r and "struct" in r}
    if not ok:
        st.info("Önce tarama çalıştırın.")
    else:
        s0 = next(iter(ok.values()))["struct"]
        unit = "hafta" if s0["timeframe"] == "Haftalık" else "gün"
        max_age = st.slider(f"Son kaç {unit} içindeki kırılımlar", 1, 30, signals.RECENT_BARS[s0["timeframe"]])
        st.caption(
            "**CHoCH** (karakter değişimi): düşüş yapısındaki hisse son tepesini kapanışla yukarı kırdı → olası dönüş.  "
            "**BOS** (yapı kırılımı): yükseliş yapısındaki hisse yeni bir tepe kırdı → trend devamı.  "
            f"**Geçmiş isabet**: bu hissede son 10 yılda aynı olaydan sonra {s0['h']} {unit} içinde fiyatın beklenen yöne "
            "gitme oranı; yanındaki **taban oran** ile karşılaştırın — taban orandan yüksek değilse o hissede bu sinyal tek başına işe yaramamış.")
        rows = []
        for t, r in ok.items():
            summ, study = r["struct"]["summary"], r["struct"]["study"]
            last = summ["last"]
            if not last or last["bar_once"] > max_age:
                continue
            h = summ["hist"] or {}
            up = last["yon"] == "yukarı"
            sgn = 1 if up else -1
            if sgn * (r["price"] - last["gecersizlik"]) < 0:
                status = "❌ Geçersiz (yapı bozuldu)"
            elif sgn * (r["price"] - last["seviye"]) < 0:
                status = "⚠️ Seviyenin gerisine döndü"
            else:
                status = "✅ Kırılım geçerli"
            rows.append({
                "Hisse": t, "Yön": "↑ AL" if up else "↓ SAT", "Olay": last["tur"], "Durum": status,
                "Tarih": pd.Timestamp(last["tarih"]).date(), f"Kaç {unit} önce": int(last["bar_once"]),
                "Kırılan seviye": last["seviye"], "Fiyat": r["price"],
                "Seviyeye uzaklık": r["price"] / last["seviye"] - 1,
                "Hacim / 20 ort.": last["hacim_orani"],
                "Geçersizlik": last["gecersizlik"],
                "Geçersizliğe risk": r["price"] / last["gecersizlik"] - 1 if last["gecersizlik"] else np.nan,
                "Geçmiş isabet": h.get("isabet", np.nan),
                "Taban oran": (h.get("taban_yukselis", np.nan) if up else 1 - h.get("taban_yukselis", np.nan)),
                "Geçmiş olay sayısı": h.get("olay_sayisi", 0),
                "Medyan sonraki getiri": h.get("medyan_getiri", np.nan),
                "Genel sinyal": r["signal"],
            })
        cfg_cols = {c: st.column_config.NumberColumn(format="percent") for c in
                    ["Seviyeye uzaklık", "Geçersizliğe risk", "Geçmiş isabet", "Taban oran", "Medyan sonraki getiri"]}
        cfg_cols.update({c: st.column_config.NumberColumn(format="%.2f") for c in ["Kırılan seviye", "Fiyat", "Geçersizlik", "Hacim / 20 ort."]})
        if rows:
            sdf = pd.DataFrame(rows)
            bull = sdf[sdf["Yön"] == "↑ AL"].sort_values(["Olay", f"Kaç {unit} önce"], ascending=[True, True])
            bear = sdf[sdf["Yön"] == "↓ SAT"].sort_values(f"Kaç {unit} önce")
            st.subheader(f"Yukarı kırılım — grafiksel AL sinyali ({len(bull)})")
            st.dataframe(bull, hide_index=True, use_container_width=True, column_config=cfg_cols)
            st.subheader(f"Aşağı kırılım — grafiksel SAT / dikkat ({len(bear)})")
            st.dataframe(bear, hide_index=True, use_container_width=True, column_config=cfg_cols)
        else:
            st.info(f"Son {max_age} {unit} içinde kırılım yapan hisse yok.")

        sel = st.selectbox("Grafikte göster", list(ok), key="struct_sel")
        S = ok[sel]["struct"]
        spx, ev = S["st"]["px"], S["st"]["events"]
        n_show = 260 if S["timeframe"] == "Günlük" else 156
        view = spx.iloc[-n_show:]
        start_i = len(spx) - len(view)
        fig = go.Figure(go.Candlestick(x=view.index, open=view["Open"], high=view["High"], low=view["Low"],
                                       close=view["Close"], name="Fiyat", showlegend=False))
        shi = [i for i in S["st"]["sh"] if i >= start_i]
        sli = [i for i in S["st"]["sl"] if i >= start_i]
        fig.add_scatter(x=spx.index[shi], y=spx["High"].iloc[shi] * 1.01, mode="markers", name="Swing tepe",
                        marker=dict(symbol="triangle-down", size=7, color="#8250df"))
        fig.add_scatter(x=spx.index[sli], y=spx["Low"].iloc[sli] * 0.99, mode="markers", name="Swing dip",
                        marker=dict(symbol="triangle-up", size=7, color="#bf8700"))
        if not ev.empty:
            for _, e in ev[ev["i"] >= start_i].iterrows():
                color = "#1a7f37" if e["yon"] == "yukarı" else "#cf222e"
                x0 = spx.index[int(e["swing_i"])] if int(e["swing_i"]) >= start_i else view.index[0]
                fig.add_shape(type="line", x0=x0, x1=e["tarih"], y0=e["seviye"], y1=e["seviye"],
                              line=dict(color=color, width=1.5, dash="solid" if e["tur"] == "CHoCH" else "dot"))
                fig.add_annotation(x=e["tarih"], y=e["seviye"], text=e["tur"], showarrow=False,
                                   yshift=10 if e["yon"] == "yukarı" else -10, font=dict(size=10, color=color))
        fig.update_layout(height=480, margin=dict(l=0, r=0, t=10, b=0), xaxis_rangeslider_visible=False,
                          legend=dict(orientation="h"))
        if S["timeframe"] == "Günlük":
            fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
        st.plotly_chart(fig, use_container_width=True)
        if not S["study"].empty:
            stdy = S["study"].rename(columns={"yon": "Yön", "tur": "Olay", "olay_sayisi": "Olay sayısı", "isabet": "İsabet",
                                              "ort_getiri": "Ort. getiri", "medyan_getiri": "Medyan getiri",
                                              "taban_yukselis": "Taban yükseliş oranı"})
            st.markdown(f"**{sel}: son 10 yılda yapı olaylarından sonra {S['h']} {unit} içinde ne oldu?**")
            st.dataframe(stdy, hide_index=True, use_container_width=True,
                         column_config={c: st.column_config.NumberColumn(format="percent")
                                        for c in ["İsabet", "Ort. getiri", "Medyan getiri", "Taban yükseliş oranı"]})

# ---------------- Sinyaller ----------------
with tab_scan:
    rows = [signals.summary_row(r) for r in results.values()]
    if rows:
        df = pd.DataFrame(rows).sort_values("Skor", ascending=False, na_position="last")
        c1, c2, c3 = st.columns(3)
        c1.metric("AL", int((df["Sinyal"] == "AL").sum()))
        c2.metric("BEKLE", int((df["Sinyal"] == "BEKLE").sum()))
        c3.metric("SAT", int((df["Sinyal"] == "SAT").sum()))
        st.dataframe(
            df.style.map(lambda v: f"color:{SIGNAL_COLORS.get(v, 'inherit')};font-weight:600", subset=["Sinyal"]),
            use_container_width=True, hide_index=True,
            column_config={
                "Fiyat": st.column_config.NumberColumn(format="%.2f"),
                "Stop": st.column_config.NumberColumn(format="%.2f"),
                "Hedef": st.column_config.NumberColumn(format="%.2f"),
                "Yükseliş olasılığı": st.column_config.NumberColumn(format="percent"),
                "Taban oran": st.column_config.NumberColumn(format="percent", help="Hissenin tüm geçmişinde bu ufukta yükselme oranı"),
                "Medyan beklenen getiri": st.column_config.NumberColumn(format="percent"),
                "Model becerisi": st.column_config.NumberColumn(format="%.3f", help=">0 ise analog model geçmiş testte taban orandan daha iyi tahmin etmiş"),
                "Maks. ağırlık": st.column_config.NumberColumn(format="percent", help="Yarım-Kelly, %10 ile sınırlı"),
                "Skor": st.column_config.ProgressColumn(min_value=-1, max_value=1, format="%.2f"),
            })
        st.download_button("CSV indir", df.to_csv(index=False).encode("utf-8-sig"), "sinyaller.csv", "text/csv")

# ---------------- Hisse detayı ----------------
with tab_detail:
    ok = [t for t, r in results.items() if "error" not in r]
    if not ok:
        st.info("Önce tarama çalıştırın.")
    else:
        sel = st.selectbox("Hisse", ok)
        r = results[sel]
        p, m = r["pred"], r["metrics"]
        c = st.columns(5)
        c[0].metric("Sinyal", r["signal"], f"skor {r['score']:+.2f}", delta_color="off")
        c[1].metric("Fiyat", f"{r['price']:.2f}")
        if p:
            c[2].metric(f"{r['horizon']} günde yükseliş olasılığı", f"{p['p_up']:.0%}",
                        f"{p['p_up'] - p['base_rate']:+.0%} taban orana göre")
            c[3].metric("Benzer senaryolarda medyan getiri", f"{p['median_ret']:+.1%}",
                        f"%10–%90 aralık: {p['q10']:+.1%} / {p['q90']:+.1%}", delta_color="off")
        if r["risk"]:
            c[4].metric("Stop", f"{r['risk']['stop']:.2f}",
                        f"hedef {r['risk']['target']:.2f} · maks. pay {r['risk']['max_weight']:.0%}", delta_color="off")

        st.subheader("Skorun bileşenleri")
        comp = pd.DataFrame({"Bileşen": list(r["parts"]), "Değer (-1…+1)": list(r["parts"].values()),
                             "Ağırlık": [r["weights"][k] for k in r["parts"]]})
        st.dataframe(comp, hide_index=True, use_container_width=True,
                     column_config={"Değer (-1…+1)": st.column_config.ProgressColumn(min_value=-1, max_value=1, format="%.2f")})

        px = r["px"].iloc[-750:]
        fig = go.Figure()
        fig.add_scatter(x=px.index, y=px["Close"], name="Fiyat", line=dict(width=2))
        fig.add_scatter(x=px.index, y=px["Close"].rolling(50).mean(), name="50G ort.", line=dict(width=1, dash="dot"))
        fig.add_scatter(x=px.index, y=r["px"]["Close"].rolling(200).mean().iloc[-750:], name="200G ort.", line=dict(width=1, dash="dash"))
        if r["risk"]:
            fig.add_hline(y=r["risk"]["stop"], line_color="#cf222e", annotation_text="stop")
            fig.add_hline(y=r["risk"]["target"], line_color="#1a7f37", annotation_text="hedef")
        fig.update_layout(height=380, margin=dict(l=0, r=0, t=30, b=0), title="Son 3 yıl", legend=dict(orientation="h"))
        st.plotly_chart(fig, use_container_width=True)

        if p:
            st.subheader("Geçmişteki en benzer senaryolar ve sonrasında olanlar")
            close = r["px"]["Close"]
            fan = go.Figure()
            h = r["horizon"]
            for d in p["analogs"]["tarih"]:
                i = close.index.get_loc(d)
                path = close.iloc[i:i + h + 1].to_numpy() / close.iloc[i] - 1
                fan.add_scatter(y=path, mode="lines", line=dict(width=1, color="#1a7f37" if path[-1] > 0 else "#cf222e"),
                                opacity=0.45, showlegend=False, hovertext=str(d.date()))
            fan.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="gün", yaxis_tickformat=".0%")
            st.plotly_chart(fan, use_container_width=True)
            a = p["analogs"].copy()
            a["tarih"] = a["tarih"].dt.date
            st.dataframe(a.head(15), hide_index=True, use_container_width=True,
                         column_config={"sonraki_getiri": st.column_config.NumberColumn(format="percent")})

        st.subheader("Bilanço ve nakit akışı")
        k = st.columns(6)
        fmt = lambda v, f: "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f.format(v)
        k[0].metric("F/K", fmt(m["pe"], "{:.1f}"))
        k[1].metric("PD/DD", fmt(m["pb"], "{:.2f}"))
        k[2].metric("ROE", fmt(m["roe"], "{:.1%}"))
        k[3].metric("FCF verimi", fmt(m["fcf_yield"], "{:.1%}"))
        k[4].metric("Borç/Özkaynak", fmt(m["debt_to_equity"], "{:.2f}"))
        k[5].metric("Altman Z", fmt(m["altman_z"], "{:.2f}"))
        cc1, cc2 = st.columns(2)
        with cc1:
            st.markdown(f"**Piotroski F-skoru: {fmt(m['piotroski'], '{:.0f}')} / {m['piotroski_n']}**")
            for t, v in m["piotroski_tests"].items():
                st.write(("✅" if v else "❌") if v is not None else "➖", t)
        with cc2:
            st.markdown("**Temel skor bileşenleri (0–1)**")
            st.dataframe(pd.DataFrame({"Bileşen": list(r["fcomp"]), "Puan": list(r["fcomp"].values())}),
                         hide_index=True, use_container_width=True)
            if m["is_financial"]:
                st.caption("Finans şirketi: Altman Z, borç ve cari oran ölçütleri anlamsız olduğundan dışarıda bırakıldı.")

        st.subheader("Ünlü yatırımcıların kriterleri")
        for ch in r["checks"]:
            icon = "➖" if ch["verdict"] is None else ("✅" if ch["verdict"] else "❌")
            with st.expander(f"{icon} {ch['guru']} — {ch['passed']}/{ch['known']} kriter"):
                for crit, v in ch["criteria"].items():
                    st.write(("✅" if v else "❌") if v is not None else "➖ (veri yok)", crit)
        if r["holders"]:
            st.success("Son 13F bildirimlerinde bu hisseyi tutan fonlar: " +
                       ", ".join(f"{f} (portföyün %{w * 100:.1f}'i)" for f, w in r["holders"]))

# ---------------- Portföy ----------------
with tab_pf:
    st.caption("Midas'taki pozisyonlarınızı buraya girin (Midas'ın herkese açık bir API'si olmadığı için "
               "otomatik bağlantı yok).")
    up = st.file_uploader("Portföy dosyası yükle (CSV: Hisse, Adet, Maliyet)", type="csv")
    pf = None
    if up is not None:
        try:
            pf = pd.read_csv(up)
        except Exception:
            st.error("Dosya okunamadı.")
    if pf is None and os.path.exists(PORTFOLIO_FILE):
        pf = pd.read_csv(PORTFOLIO_FILE)
    if pf is None and _secret("PORTFOY"):  # web sürümü: kalıcı portföy Secrets'ta saklanır
        import io
        lines = [ln.strip() for ln in str(_secret("PORTFOY")).strip().splitlines() if ln.strip()]
        pf = pd.read_csv(io.StringIO("\n".join(lines)))
    if pf is None:
        pf = pd.DataFrame({"Hisse": pd.Series(dtype=str), "Adet": pd.Series(dtype=float), "Maliyet": pd.Series(dtype=float)})
    pf = st.data_editor(pf, num_rows="dynamic", use_container_width=True, key="pf_editor")
    b1, b2 = st.columns(2)
    if b1.button("Portföyü kaydet"):
        pf.to_csv(PORTFOLIO_FILE, index=False)
        st.success("Kaydedildi. Web sürümünde bu kayıt sunucu yeniden başlayınca silinir; kalıcı olması için "
                   "dosyayı indirip içeriğini Secrets'taki PORTFOY alanına yapıştırın (KURULUM.md).")
    b2.download_button("Portföyü indir (CSV)", pf.to_csv(index=False).encode("utf-8"), "portfoy.csv", "text/csv")
    out = []
    for _, row in pf.dropna(subset=["Hisse"]).iterrows():
        t = str(row["Hisse"]).upper().strip()
        r = results.get(t) or run_one(t, market, horizon, use_13f, tf, swing_n)
        if "error" in r:
            out.append({"Hisse": t, "Öneri": "Veri yok"})
            continue
        val = r["price"] * row["Adet"]
        pnl = (r["price"] / row["Maliyet"] - 1) if row["Maliyet"] else np.nan
        below_stop = r["risk"] and r["price"] < r["risk"]["stop"]
        action = {"AL": "Tut / ekleme düşünülebilir", "BEKLE": "Tut", "SAT": "Satış / azaltma düşünülebilir"}[r["signal"]]
        out.append({"Hisse": t, "Sinyal": r["signal"], "Skor": round(r["score"], 2), "Değer": round(val, 2),
                    "K/Z": pnl, "Stop": round(r["risk"].get("stop", np.nan), 2) if r["risk"] else np.nan, "Öneri": action})
    if out:
        o = pd.DataFrame(out)
        if "Değer" in o:
            o["Pay"] = o["Değer"] / o["Değer"].sum()
        st.dataframe(o, hide_index=True, use_container_width=True,
                     column_config={"K/Z": st.column_config.NumberColumn(format="percent"),
                                    "Pay": st.column_config.NumberColumn(format="percent")})
        held = set(o["Hisse"])
        cands = [summary_row for summary_row in (signals.summary_row(r) for r in results.values())
                 if summary_row.get("Sinyal") == "AL" and summary_row["Hisse"] not in held]
        if cands:
            st.markdown("**Portföyünüzde olmayan AL adayları**")
            st.dataframe(pd.DataFrame(cands)[["Hisse", "Şirket", "Fiyat", "Skor", "Stop", "Hedef", "Maks. ağırlık"]],
                         hide_index=True, use_container_width=True,
                         column_config={"Maks. ağırlık": st.column_config.NumberColumn(format="percent")})

# ---------------- Model testi ----------------
with tab_test:
    st.markdown("Analog model son 5 yılda, her 10 günde bir **yalnızca o güne kadar bilinen veriyle** tahmin yaptı; "
                "tahminler gerçekleşenle karşılaştırıldı. **Beceri > 0** ise model, “hep taban oranı söyle” "
                "tahmininden daha iyidir. Beceri ≈ 0 ise o hissede analog sinyale güvenmeyin (motor bu durumda ağırlığını zaten düşürür).")
    rows = []
    for t, r in results.items():
        wf = r.get("wf") or {}
        if not wf:
            continue
        rows.append({"Hisse": t, "Test sayısı": wf["n"], "Beceri": wf["skill"], "Genel yükseliş oranı": wf["hit_all"],
                     "AL sinyali isabeti": wf["hit_long"], "AL sayısı": wf["n_long"],
                     "AL sonrası ort. getiri": wf["avg_ret_long"], "Ort. getiri (hepsi)": wf["avg_ret_all"],
                     "SAT sinyali isabeti": wf["hit_short"], "SAT sayısı": wf["n_short"]})
    if rows:
        pct = {c: st.column_config.NumberColumn(format="percent") for c in
               ["Genel yükseliş oranı", "AL sinyali isabeti", "AL sonrası ort. getiri", "Ort. getiri (hepsi)", "SAT sinyali isabeti"]}
        st.dataframe(pd.DataFrame(rows).sort_values("Beceri", ascending=False), hide_index=True,
                     use_container_width=True, column_config={**pct, "Beceri": st.column_config.NumberColumn(format="%.3f")})
        sel = st.selectbox("Kalibrasyon grafiği", [r["Hisse"] for r in rows], key="cal")
        d = results[sel]["wf"]["detail"].copy()
        d["bin"] = pd.cut(d["p_up"], [0, .4, .5, .55, .6, .65, .7, 1])
        cal = d.groupby("bin", observed=True).agg(tahmin=("p_up", "mean"), gercek=("fwd", lambda x: (x > 0).mean()), n=("fwd", "size"))
        fig = go.Figure()
        fig.add_scatter(x=[0.3, 0.8], y=[0.3, 0.8], mode="lines", line=dict(dash="dash", color="gray"), name="mükemmel kalibrasyon")
        fig.add_scatter(x=cal["tahmin"], y=cal["gercek"], mode="markers+lines", marker=dict(size=8 + cal["n"] / 3), name="model", text=cal["n"])
        fig.update_layout(height=360, xaxis_title="Tahmin edilen olasılık", yaxis_title="Gerçekleşen oran",
                          xaxis_tickformat=".0%", yaxis_tickformat=".0%", margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Not: Temel analiz ve guru skorları geçmişe dönük test edilmedi — ücretsiz kaynaklarda o tarihte "
                   "bilinen bilanço verisi (point-in-time) bulunmadığı için böyle bir test yanıltıcı olurdu.")

# ---------------- Ünlü yatırımcılar ----------------
with tab_guru:
    if market != "ABD":
        st.info("13F bildirimleri yalnızca ABD hisseleri için var. BIST'te yatırımcı kriterleri (Graham, Buffett, Lynch, "
                "Greenblatt, Piotroski, O'Neil) Hisse detayı sekmesinde uygulanıyor.")
    else:
        ports = load_portfolios()
        fund = st.selectbox("Fon", list(ports))
        p = ports[fund]
        if p.get("error"):
            st.error(p["error"])
        else:
            st.caption(f"Son 13F dönemi: {p['date']} (bildirimler çeyrek sonundan ~45 gün sonra yayımlanır)")
            h = pd.DataFrame(list(p["holdings"].items()), columns=["Şirket", "Portföy payı"]).head(25)
            st.dataframe(h, hide_index=True, use_container_width=True,
                         column_config={"Portföy payı": st.column_config.NumberColumn(format="percent")})

# ---------------- Yardım ----------------
with tab_help:
    st.markdown(open(os.path.join(os.path.dirname(__file__), "README.md"), encoding="utf-8").read())
