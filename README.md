# Karar Motoru

BIST ve ABD hisseleri için AL / SAT / BEKLE sinyali üreten bir karar destek aracı.
Emir göndermez: sinyalleri değerlendirip emri Midas'ta **siz** verirsiniz.

## Çalıştırma

```powershell
pip install -r requirements.txt
streamlit run app.py
```

Günlük tarama (Görev Zamanlayıcı'ya eklenebilir): `python scan.py --market BIST`

13F (ünlü fon portföyleri) verisi SEC EDGAR'dan haftada bir çekilir. SEC isteklerde bir kimlik ister;
varsayılan olarak genel bir kimlik kullanılır. SEC erişimi engellerse
`$env:SEC_USER_AGENT = "Ad Soyad eposta@ornek.com"` ayarlayıp uygulamayı yeniden başlatın.

## Karar nasıl veriliyor?

Her hisse için dört bileşen −1…+1 arasında puanlanır ve ağırlıklı ortalamaları **skor** olur.
Skor ≥ +0.25 ise **AL**, ≤ −0.25 ise **SAT**, arada kalırsa **BEKLE**.

| Bileşen | Ağırlık | Ne ölçer |
|---|---|---|
| **Tarihsel benzer senaryolar** | %30 × model becerisi | Bugünkü durum (1 hafta / 1 ay / 3 ay / 6 ay getiri, volatilite, RSI, 50 ve 200 günlük ortalamaya uzaklık, zirveden düşüş, hacim, endeksin durumu) geçmişteki tüm günlerle karşılaştırılır. En benzer 40 olaydan sonra fiyatın kaç kez yükseldiği sayılır. Sonuç, hissenin genel yükselme oranıyla (taban oran) kıyaslanır. |
| **Bilanço ve nakit akışı** | %25 | Piotroski F-skoru, serbest nakit akışı verimi, ROE, gelir büyümesi, borç/özkaynak, Altman Z, kâr kalitesi (faaliyet nakit akışı / net kâr) |
| **Ünlü yatırımcı kriterleri** | %20 | Graham, Buffett, Lynch, Greenblatt, Piotroski, O'Neil kurallarının nicel hâlleri. ABD'de ayrıca Berkshire, Pershing Square, Scion, Appaloosa, Himalaya, Baupost ve Duquesne'in son 13F portföyleri |
| **Grafik yapısı (CHoCH / BOS)** | %15 | Son swing tepe/dibin kapanışla kırılması. Düşüş yapısında yukarı kırılım = **CHoCH** (olası dönüş, en güçlü sinyal), yükseliş yapısında yeni tepe = **BOS** (trend devamı). Yakın zamanda (günlükte 10, haftalıkta 3 mum) olmuş kırılımlar sayılır; hacimli kırılım biraz daha güçlü kabul edilir. O hissede son 10 yılda bu olay işe yaramadıysa etkisi otomatik azaltılır. |
| **Trend** | %10 | 200 günlük ortalamanın üstünde/altında olması ve 6 aylık getirinin yönü |

**Yapı kırılımları** sekmesi, kırılım yapan hisseleri AL (yukarı) ve SAT/dikkat (aşağı) olarak ayrı listeler;
kırılan seviyeyi, geçersizlik seviyesini (bunun altına kapanış yapıyı bozar) ve o hissede bu olayın geçmiş isabetini gösterir.
Swing tepe/dipler ancak sağındaki mumlar kapandıktan sonra kesinleştiği için sinyaller geriye dönük "boyanmaz".

**Model becerisi:** Analog model son 5 yılda yalnızca o güne kadar bilinen veriyle test edilir.
Taban orandan daha iyi tahmin etmiyorsa ağırlığı otomatik olarak düşürülür.

**Risk:** Stop seviyesi, 2×ATR ile benzer senaryoların en kötü %10'luk getirisinden hangisi daha yakınsa odur.
Hedef, benzer senaryoların %90'lık getirisidir. Maksimum portföy payı yarım-Kelly ile hesaplanır ve %10'u geçmez.

## Sınırlar (önemli)

- Benzer senaryolar sadece **olasılık** verir; 2008, 2018 kur şoku veya 2020 pandemi gibi daha önce görülmemiş olaylar her modeli bozar.
- Çoğu hissede analog modelin becerisi sıfıra yakın çıkar. Bu normaldir: fiyatlar büyük ölçüde rastgele hareket eder. Model testi sekmesi bunu gizlemeden gösterir.
- Bilanço verisi Yahoo Finance'ten gelir; BIST'te eksik veya gecikmeli olabilir. Bankalarda bazı oranlar hesaplanmaz.
- Temel analiz ve guru skorları geçmişe dönük test edilmedi (ücretsiz, o tarihte bilinen bilanço verisi yok).
- 13F verisi ~45 gün gecikmelidir ve yalnızca ABD'deki uzun pozisyonları kapsar.
- Bu araç yatırım tavsiyesi değildir.
