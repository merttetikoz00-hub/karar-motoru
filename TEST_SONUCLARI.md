# Test sonuçları — 23 Kasım 2026

## 1. Birim ve doğruluk testleri: 25 / 25 geçti

`python -m pytest tests -v`

| Alan | Test edilen | Sonuç |
|---|---|---|
| CHoCH / BOS | Yapay grafikte düşüş → CHoCH → BOS sırası doğru bulunuyor | ✅ |
| CHoCH / BOS | Kırılan seviye ve geçersizlik seviyesi doğru | ✅ |
| CHoCH / BOS | **Geleceğe bakış yok**: geçmiş bir günde çalıştırılan analiz bugünkünün o güne kadarki kısmıyla birebir aynı | ✅ |
| Benzer senaryolar | **Veri sızıntısı yok**: tahmin, sonraki veriler silinmiş hâliyle birebir aynı | ✅ (düzeltme sonrası) |
| Benzer senaryolar | Komşular sonucu bilinen günlerden seçiliyor ve aynı olay tekrar sayılmıyor | ✅ |
| Bilanço | Piotroski F, ROE, FCF verimi, cari oran, Altman Z elle hesaplananla aynı | ✅ |
| Bilanço | Sulandırma ve zayıf nakit akışı Piotroski'yi düşürüyor; eksik veri nötr (0,5) | ✅ |
| Bilanço | Bankalarda FCF / Altman Z / borç oranları dışarıda | ✅ |
| 13F eşleştirme | 9 doğru/yanlış eşleşme örneği + gerçek veride 20 / 20 | ✅ (düzeltme sonrası) |
| Uçtan uca | THYAO, AKBNK, AAPL: sinyal, skor −1…+1, stop < fiyat < hedef, pay ≤ %10 | ✅ |
| Hata durumu | Olmayan hisse kodu çökmeye yol açmıyor | ✅ |

**Testlerle bulunup düzeltilen hatalar**
- 13F: "Apple Inc." yanlışlıkla "Apple Hospitality REIT" ile eşleşiyordu → tek kelimelik adlarda birebir eşleşme şartı.
- Benzer senaryolar: uç değer kırpma tüm geçmişten hesaplanıyordu (teorik olarak gelecekten bilgi sızdırabilirdi) → sabit sınırlar.

## 2. Geçmişe dönük test (2018-11 – 2026-10, 8 yıl)

`python backtest.py --market BIST` / `--market ABD`

Her 20 işlem gününde bir, motor **yalnızca o güne kadarki fiyat verisiyle** çalıştırıldı ve sinyali
sonraki 20 günün gerçek getirisiyle karşılaştırıldı (BIST 23 hisse × 100 tarih, ABD 16 hisse × 100 tarih).
**Fark** sütunu: aynı tarihte tüm hisselerin ortalamasına göre fazla getiri — piyasanın genel yönünü ayıklar.

### BIST (2.300 gözlem)

| Strateji | Gözlem | Yükselme oranı | Ort. getiri (20g) | Fark |
|---|---|---|---|---|
| Tüm gözlemler | 2300 | %57,7 | %3,6 | — |
| Birleşik motor AL | 1101 | %57,0 | %3,8 | +0,2 |
| Birleşik motor SAT | 416 | %60,1 | %3,9 | +0,1 |
| Benzer senaryolar | 430 | %52,8 | %2,6 | +0,4 |
| Yukarı CHoCH | 249 | **%65,5** | **%5,8** | +0,2 |
| Yukarı BOS | 343 | %57,4 | %4,0 | +1,1 |
| Aşağı kırılım | 581 | %58,9 | %4,0 | +0,2 |
| Trend | 1534 | %56,6 | %3,5 | 0,0 |

Portföy (AL verenlere eşit ağırlık, dönem başı %0,2 maliyet): **yıllık %49,3** vs hepsine eşit ağırlık **%47,2**;
dönemlerin %48'inde kazandı, t = 0,51 → **istatistiksel olarak anlamlı değil**.

### ABD (1.600 gözlem)

| Strateji | Gözlem | Yükselme oranı | Ort. getiri (20g) | Fark |
|---|---|---|---|---|
| Tüm gözlemler | 1600 | %60,6 | %1,7 | — |
| Birleşik motor AL | 817 | %59,7 | %1,5 | −0,1 |
| Birleşik motor SAT | 249 | %67,1 | %3,1 | +0,8 |
| Yukarı CHoCH | 220 | %56,4 | %1,6 | 0,0 |
| Trend | 1062 | %60,4 | %1,4 | −0,1 |

Portföy: **yıllık %18,5** vs hepsine eşit ağırlık **%22,5** → motor geride kaldı (t = −0,96).
Yalnız CHoCH stratejisi yıllık %8,5'te kaldı (t = −1,78).

## 3. Sonuç

1. Kod doğru çalışıyor: geleceğe bakış ve veri sızıntısı yok, hesaplamalar elle hesaplananla tutuyor.
2. **Fiyata dayalı sinyallerin (benzer senaryolar, CHoCH/BOS, trend) 8 yıllık testte anlamlı bir üstünlüğü yok.**
   BIST'te piyasaya göre +0,2 puan (gürültü düzeyinde), ABD'de piyasanın gerisinde.
3. BIST'te yukarı CHoCH sonrası %65,5 yükselme oranı etkileyici görünse de, aynı günlerde **bütün hisseler de yükseliyordu**;
   piyasaya göre fark yalnızca +0,2 puan. Yani CHoCH, "bu hisse diğerlerini geçecek" değil, büyük ölçüde "piyasa yükseliyor" bilgisini taşıyor.
4. **SAT sinyalleri iki piyasada da ters çalıştı**: SAT verilen hisseler sonraki 20 günde ortalamadan daha çok yükseldi
   (kısa vadeli dipten dönüş etkisi).
5. Bilanço ve ünlü yatırımcı skorları test edilemedi (o tarihte bilinen bilanço verisi yok). Bu skorlar canlı sistemde
   ağırlığın %45'ini oluşturuyor; etkileri bilinmiyor.

**Sınırlar:** Hisse listesi bugünün büyük şirketleri (hayatta kalma yanlılığı; batan/endeksten çıkan şirketler yok).
BIST getirileri nominal TL'dir. Nakitte geçen dönemlere faiz eklenmedi. Maliyet varsayımı dönem başına %0,2'dir.
