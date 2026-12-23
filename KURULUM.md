# Karar Motoru'nu web sitesi yapma (ücretsiz, ~15 dakika)

Sonunda `https://<seçtiğiniz-ad>.streamlit.app` gibi bir adresiniz olacak. Telefonda, işte, her yerde açılır;
bilgisayarınızın açık olması gerekmez.

## 1. GitHub'a yükleyin

1. https://github.com/signup adresinden ücretsiz hesap açın (varsa giriş yapın).
2. Sağ üstte **+ → New repository**.
   - Repository name: `karar-motoru`
   - **Private** seçin (kodunuzu başkaları görmesin).
   - **Create repository**.
3. Açılan sayfada **"uploading an existing file"** bağlantısına tıklayın.
4. `web_yukleme` klasörünün **içindeki her şeyi** (klasörün kendisini değil) tarayıcıya sürükleyip bırakın.
   `tests` klasörü de dahil.
5. Alttaki **Commit changes** düğmesine basın.

## 2. Streamlit Cloud'da yayına alın

1. https://share.streamlit.io adresine gidin, **Continue with GitHub** ile giriş yapın ve erişim izni verin
   (özel depoyu görebilmesi için izin isteyecek).
2. **Create app → Deploy a public app from GitHub** (uygulama herkese açık listelenmez; aşağıda şifre koyacağız).
   - Repository: `<kullanıcı-adınız>/karar-motoru`
   - Branch: `main`
   - Main file path: `app.py`
   - App URL: istediğiniz adı yazın (ör. `benim-karar-motorum`)
3. **Advanced settings**:
   - Python version: **3.12**
   - **Secrets** kutusuna aşağıdakini yapıştırın ve şifreyi değiştirin:

     ```toml
     APP_PASSWORD = "buraya-kendi-sifreniz"

     # İsteğe bağlı: kalıcı portföy (CSV satırları)
     PORTFOY = """
     Hisse,Adet,Maliyet
     THYAO,10,280
     """
     ```
4. **Deploy**. İlk kurulum 2–5 dakika sürer. Sonra adres açılır ve şifre sorar.

## 3. Telefona uygulama gibi ekleyin

- iPhone (Safari): Paylaş → **Ana Ekrana Ekle**
- Android (Chrome): ⋮ → **Ana ekrana ekle**

## Bilmeniz gerekenler

- **Portföy:** Web sürümünde "Portföyü kaydet" yalnızca sunucu yeniden başlayana kadar kalır. Kalıcı olması için
  Portföyüm sekmesinde **Portföyü indir**'e basın, dosyanın içeriğini Streamlit'te **⋮ → Settings → Secrets**
  içindeki `PORTFOY` alanına yapıştırın.
- **Uyku:** Birkaç gün kimse açmazsa uygulama uykuya geçer; açtığınızda "wake up" düğmesine basın, ~1 dakikada uyanır.
- **İlk tarama** her sunucu başlangıcında ~3 dakika sürer (veriler indiriliyor), sonra önbellekten hızlı gelir.
- **Yahoo Finance** bulut sunucularını zaman zaman sınırlayabiliyor; tablo boş gelirse birkaç dakika sonra
  **Taramayı çalıştır**'a tekrar basın.
- **Güncelleme:** Kodda değişiklik olursa GitHub'daki dosyayı aynı yolla yeniden yükleyin; site kendiliğinden yenilenir.

## E-postadaki Midas ekstresini bağlama (isteğe bağlı)

1. Google hesabınızda **2 Adımlı Doğrulama** açık olmalı.
2. https://myaccount.google.com/apppasswords adresinde "Karar Motoru" adıyla bir **uygulama şifresi** oluşturun.
3. Streamlit'te **Manage app → ⋮ → Settings → Secrets** kutusuna ekleyip kaydedin (GitHub'a yazmayın):

   ```toml
   GMAIL_ADRES = "adresiniz@gmail.com"
   GMAIL_UYGULAMA_SIFRESI = "16 harfli şifre"
   ```

Uygulama yalnızca Midas'tan gelen "Ekstren hazır" postalarını arar ve posta kutusunu salt okunur açar. Ancak uygulama
şifresi teknik olarak bütün posta kutusuna erişim verir; istediğinizde aynı Google sayfasından silebilirsiniz.
Bağlamak istemezseniz **Portföyüm → Fotoğraf / PDF** ile aynı incelemeyi yapabilirsiniz.
