"""Midas ekstresini (PDF, e-posta eki ya da fotoğraf) okuyup portföyü kural tabanlı inceler.

- E-posta: Gmail'e IMAP ile SALT OKUNUR bağlanır, yalnızca Midas'ın "Ekstren hazır" postalarını arar.
- Fotoğraf: metin tanıma uygulamanın çalıştığı makinede yapılır, görsel başka bir servise gönderilmez.
- Hiçbir şey diske yazılmaz.
"""
from __future__ import annotations

import datetime as dt
import email
import email.utils
import imaplib
import io
import re

import numpy as np
import pandas as pd

import seviyeler
import structure
from data import BIST_DEFAULT, guncel_fiyat, yf_symbol

MIDAS_GONDEREN = "noreply@info.getmidas.com"
KOLONLAR = ["Sembol", "Ad", "Adet", "Maliyet", "Değer", "Para"]
_SAYI = r"-?\d[\d.,]*"
_SATIR = re.compile(rf"^(\S+)\s*-\s*(.+?)\s+({_SAYI})\s+({_SAYI})\s*(TRY|USD|EUR)\s+({_SAYI})\s*(?:TRY|USD|EUR)\s+({_SAYI})\s*(TRY|USD|EUR)$")


def sayi(s: str, binlik_nokta: bool = False) -> float:
    """'64269,91', '30338.29', '1.234,56', '1,234.56' → float. binlik_nokta: '1.234' = bin iki yüz otuz dört."""
    s = s.strip().rstrip(".,")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if s.count(",") == 1 else s.replace(",", "")
    elif s.count(".") > 1 or (binlik_nokta and re.fullmatch(r"-?\d{1,3}\.\d{3}", s)):
        s = s.replace(".", "")
    return float(s)


def metinden(metin: str) -> dict:
    """Ekstre metninden portföy özeti. Okunan satırların toplamı ekstredeki toplamla karşılaştırılır."""
    poz = []
    for ln in metin.splitlines():
        m = _SATIR.match(ln.strip())
        if m:
            poz.append({"Sembol": m[1].upper(), "Ad": m[2], "Adet": sayi(m[3]), "Maliyet": sayi(m[4]),
                        "Değer": sayi(m[7]), "Para": m[8]})

    def bul(kalip):
        m = re.search(kalip, metin)
        return sayi(m[1]) if m else None

    t = re.search(r"\d{2}/\d{2}/\d{2}\s*-\s*(\d{2}/\d{2}/\d{2})\s*HESAP", metin)
    return {"poz": pd.DataFrame(poz, columns=KOLONLAR),
            "nakit": bul(rf"Nakit Bakiye\s*:\s*({_SAYI})") or 0.0,
            "toplam": bul(rf"Toplam Portf\S* De\S*eri\s*:\s*({_SAYI})"),
            "tarih": dt.datetime.strptime(t[1], "%d/%m/%y").date() if t else None}


def pdften(b: bytes) -> dict:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(b)) as d:
        return metinden("\n".join(p.extract_text() or "" for p in d.pages))


def mailden(adres: str, uygulama_sifresi: str) -> dict:
    """Gmail'deki en yeni Midas ekstresi. Posta kutusunu değiştirmez (okundu işareti bile koymaz)."""
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=30) as im:
        im.login(adres, uygulama_sifresi.replace(" ", ""))
        im.select("INBOX", readonly=True)
        _, r = im.search(None, "FROM", f'"{MIDAS_GONDEREN}"', "SUBJECT", '"Ekstren"')
        for uid in reversed(r[0].split()[-10:]):
            _, raw = im.fetch(uid, "(BODY.PEEK[])")
            msg = email.message_from_bytes(raw[0][1])
            if email.utils.parseaddr(msg.get("From", ""))[1].lower() != MIDAS_GONDEREN:
                continue
            for part in msg.walk():
                if re.match(r"Midas[-_].*\.pdf$", part.get_filename() or "", re.I):
                    out = pdften(part.get_payload(decode=True))
                    if len(out["poz"]):
                        return out
    raise LookupError("Gelen kutusunda okunabilir bir Midas ekstresi bulunamadı.")


def _ocr_satirlari(b: bytes) -> list[str]:
    from PIL import Image, ImageOps
    from rapidocr_onnxruntime import RapidOCR
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert("RGB")
    if max(img.size) > 3000:
        img.thumbnail((3000, 3000))
    res, _ = RapidOCR()(np.array(img)[:, :, ::-1])
    kutular = sorted(((min(p[1] for p in k), max(p[1] for p in k), min(p[0] for p in k), t) for k, t, _ in res or []),
                     key=lambda x: (x[0] + x[1]) / 2)
    satirlar, orta = [], None
    for y0, y1, x, t in kutular:  # dikey ortası yakın kutular aynı satırdadır
        m = (y0 + y1) / 2
        if orta is not None and abs(m - orta) < (y1 - y0) * 0.5:
            satirlar[-1].append((x, t))
        else:
            satirlar.append([(x, t)])
            orta = m
    return [" ".join(t for _, t in sorted(s)) for s in satirlar]


_DEGIL = {"TRY", "USD", "EUR", "BIST", "NASDAQ", "NYSE", "MIDAS", "TL", "ADET", "LOT", "TOPLAM", "HESAP", "NAKIT",
          "FON", "ETF", "ABD", "LTE", "TCKN", "PORTF", "HISSE", "KAR", "ZARAR", "TUTAR"}


def _sembol_duzelt(s: str) -> str:
    """Metin tanıma I/L/1 ve O/0 harflerini karıştırır; bilinen bir BIST koduna denk geliyorsa düzelt."""
    sade = lambda x: x.translate(str.maketrans("L10", "IIO"))
    return s if s in BIST_DEFAULT else next((k for k in BIST_DEFAULT if sade(k) == sade(s)), s)


def fotodan(b: bytes) -> dict:
    """Ekstre fotoğrafı ya da uygulama ekran görüntüsü. Sonuç tahminidir; kullanıcı tabloda düzeltmelidir."""
    satirlar = _ocr_satirlari(b)
    out = metinden("\n".join(satirlar))
    if len(out["poz"]):
        out["poz"]["Sembol"] = out["poz"]["Sembol"].map(_sembol_duzelt)
        return out
    poz = []
    for ln in satirlar:
        m = re.match(r"([A-Z][A-Z0-9]{2,5}(?:\.S1)?)\b", ln)
        if m and m[1] not in _DEGIL and m[1] not in {p["Sembol"] for p in poz}:
            poz.append({"Sembol": m[1], "Ad": "", "Adet": np.nan, "Maliyet": np.nan, "Değer": np.nan, "Para": "TRY"})
            ln = ln[m.end():]
        if not poz:
            continue
        p = poz[-1]
        a = re.search(rf"({_SAYI})\s*(?:adet|lot|pay)\b", ln, re.I)
        if a and np.isnan(p["Adet"]):
            p["Adet"] = sayi(a[1], binlik_nokta=True)
        # Metin tanıma ₺ işaretini çoğu zaman t, b, € gibi okur
        d = re.search(rf"(?<![\w%])[₺$€£tTbB]\s?({_SAYI})|({_SAYI})\s*(?:₺|TL\b|TRY\b|USD\b|\$)", ln)
        if d and np.isnan(p["Değer"]):
            p["Değer"] = sayi(d[1] or d[2], binlik_nokta=True)
            if "$" in ln or "USD" in ln:
                p["Para"] = "USD"
    out["poz"] = pd.DataFrame(poz, columns=KOLONLAR)
    out["poz"]["Sembol"] = out["poz"]["Sembol"].map(_sembol_duzelt)
    return out


def tur(sembol: str, ad: str = "", para: str = "TRY") -> str:
    if sembol.startswith("ALTIN"):
        return "Altın"
    if para == "USD":
        return "ABD hissesi"
    if len(sembol) == 3 or re.search(r"portf", ad or "", re.I):
        return "Fon"
    return "BIST hissesi"


def _stop(px: pd.DataFrame, sl: np.ndarray) -> float:
    """Fiyatın altındaki en son kesinleşmiş swing dip - 0,25 ATR (en çok 4 ATR uzakta); yoksa fiyat - 2 ATR."""
    p, atr = float(px.Close.iloc[-1]), float(seviyeler.atr_series(px).iloc[-1])
    alt = [float(px.Low.iloc[i]) for i in sl if px.Low.iloc[i] < p and px.Low.iloc[i:].min() >= px.Low.iloc[i]]
    return max(alt[-1] - seviyeler.BUF * atr, p - 4 * atr) if alt else p - 2 * atr


def incele(poz: pd.DataFrame, nakit: float = 0.0, fiyat=None) -> dict:
    """Pozisyonları güncel fiyatla değerler, her hissenin grafik durumunu ve stop seviyesini çıkarır."""
    fiyat = fiyat or guncel_fiyat
    kur, rows, hata = None, [], 0
    for r in poz.to_dict("records"):
        s = str(r.get("Sembol") or "").strip().upper()
        if not s or s in ("NAN", "NONE"):
            continue
        num = lambda k: float(r[k]) if pd.notna(r.get(k)) else np.nan
        adet, mal, deger, para = num("Adet"), num("Maliyet"), num("Değer"), r.get("Para") or "TRY"
        t = tur(s, str(r.get("Ad") or ""), para)
        o = {"Sembol": s, "Tür": t, "Fiyat": np.nan, "Durum": "—", "Stop": np.nan, "Stop kaybı": np.nan, "güncel": False}
        if t.endswith("hissesi") and hata < 3:  # üst üste 3 hatada Yahoo'ya ulaşılamıyor say
            try:
                px = seviyeler.kapanmis_mumlar(fiyat(yf_symbol(s, "BIST" if t.startswith("BIST") else "ABD")))
            except Exception:
                px = pd.DataFrame()
            hata = 0 if len(px) else hata + 1
            if len(px):
                p = o["Fiyat"] = float(px.Close.iloc[-1])
                o["güncel"] = True
                if pd.notna(adet):
                    deger = adet * p
                if len(px) >= 60:
                    y = structure.analyze(px, 5)
                    ev = y["events"]
                    if len(ev):
                        e = ev.iloc[-1]
                        yukari = e.yon == "yukarı"
                        o["Durum"] = ("🟢 Yukarı" if p > e.seviye else "🟡 Kırılım zayıfladı") if yukari else "🔴 Aşağı"
                    o["Stop"] = _stop(px, y["sl"])
        if para == "USD" and pd.notna(deger):
            if kur is None:
                try:
                    kur = float(fiyat("TRY=X").Close.iloc[-1])
                except Exception:
                    kur = np.nan
            deger *= kur
        o["Değer (TL)"] = deger
        if pd.notna(mal) and mal > 0 and pd.notna(adet) and adet > 0:
            birim = o["Fiyat"] if pd.notna(o["Fiyat"]) else (num("Değer") / adet)
            o["K/Z"] = birim / mal - 1
        else:
            o["K/Z"] = np.nan
        if pd.notna(o["Stop"]) and pd.notna(deger):
            o["Stop kaybı"] = deger * (1 - o["Stop"] / o["Fiyat"])
        rows.append(o)
    d = pd.DataFrame(rows, columns=["Sembol", "Tür", "Fiyat", "Durum", "Stop", "Stop kaybı", "güncel", "Değer (TL)", "K/Z"])
    toplam = float(d["Değer (TL)"].sum()) + nakit
    d["Pay"] = d["Değer (TL)"] / toplam if toplam else np.nan
    return {"tablo": d.sort_values("Değer (TL)", ascending=False, na_position="last").reset_index(drop=True),
            "toplam": toplam, "nakit": nakit, "notlar": _notlar(d, toplam, nakit)}


def _notlar(d: pd.DataFrame, toplam: float, nakit: float) -> list[str]:
    """Rakamlardan çıkan gözlemler. Alım satım talimatı değil, bakılacak noktalar."""
    if not toplam or d.empty:
        return []
    ad = lambda x: ", ".join(x["Sembol"])
    yuzde = lambda v: f"%{v * 100:.0f}"
    his = d[d["Tür"].str.endswith("hissesi")]
    n = []
    for _, r in his[his["Pay"] > 0.15].iterrows():
        n.append(f"⚠️ **{r.Sembol}** tek başına portföyün {yuzde(r.Pay)} kadarı. Tek hissede %15 üstü yoğunlaşma yüksek sayılır.")
    asagi = his[his["Durum"].str.startswith("🔴")]
    if len(asagi):
        n.append(f"🔴 Grafiği aşağı yönlü: **{ad(asagi)}** (hisse toplamınızın {yuzde(asagi['Değer (TL)'].sum() / his['Değer (TL)'].sum())} kadarı). "
                 "Ekleme yapmadan önce yeni bir yukarı kırılım beklenebilir. Bu tek başına satış nedeni değildir: "
                 "8 yıllık testte SAT sinyalleri işe yaramadı.")
    yuk = his[his["Durum"].str.startswith("🟢")]
    if len(yuk):
        n.append(f"🟢 Grafiği yukarı yönlü: **{ad(yuk)}**.")
    risk = his["Stop kaybı"].sum()
    if risk > 0:
        n.append(f"🛑 Hisselerin hepsi stop seviyesine inerse kayıp yaklaşık **{risk:,.0f} TL**".replace(",", ".")
                 + f" (portföyün %{risk / toplam * 100:.1f}".replace(".", ",") + " kadarı).")
    sup = d[d["K/Z"] < -0.8]
    if len(sup):
        n.append(f"❓ **{ad(sup)}** maliyetin %80'den fazla altında görünüyor. Bedelsiz ya da bölünme sonrası maliyet veya adet "
                 "güncellenmemiş olabilir; Midas'tan kontrol edin.")
    kucuk = d[d["Pay"] < 0.005]
    if len(kucuk):
        n.append(f"🔹 Portföyün %0,5'inden küçük: **{ad(kucuk)}**. Sonuca etkisi çok az.")
    if nakit / toplam < 0.02:
        n.append("💵 Nakit payı %2'nin altında; yeni alım için bir şey satmanız ya da para eklemeniz gerekir.")
    eksik = his[~his["güncel"]]
    if len(eksik):
        n.append(f"Güncel fiyatı alınamadı, ekstredeki değer kullanıldı: {ad(eksik)}")
    return n
