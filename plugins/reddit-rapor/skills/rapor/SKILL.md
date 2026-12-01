---
description: Bir subreddit icin saglik odakli Turkce topluluk raporu hazirlar (veriyi ceker, Haiku okuyucularla tum gonderi ve yorumlari notlar, notlardan rapor yazar). Kullanici bir subreddit'i raporlamak istediginde kullan.
argument-hint: <subreddit> [gun=365] [top=100] [odak="..."]
---

# Subreddit raporu

Kullanicinin istegi: $ARGUMENTS

Argumanlardan subreddit'i (zorunlu), gun (varsayilan 365), top (varsayilan 100) ve
istege bagli odak konusunu cikar. Subreddit yoksa kullaniciya sor. Asagida ARG,
`subreddit=<ad>, gun=<gun>, top=<top>` demektir; TUM araclarda ayni ARG'i kullan.

Kullaniciya basta tek cumleyle ne yapacagini soyle. Sonraki adimlarda sadece kisa
ilerleme satirlari yaz (orn. "Veri cekiliyor...", "60/100 gonderi notlandi").

## 1. Veri

1. `cekim_durumu(ARG)` cagir.
   - HAZIR / BITTI ise devam et. Veri birkac haftadan eskiyse kullaniciya yenilemek
     isteyip istemedigini sor (`veri_cek(ARG, yenile=True)`).
   - Klasor yoksa veya YARIM KALMIS / HATA ise `veri_cek(ARG)` cagir.
2. Cekim suruyorsa Bash ile `sleep 45` bekle, sonra `cekim_durumu(ARG)` ile tekrar bak;
   BITTI olana kadar tekrarla. HATA olursa log satirlarini kullaniciya goster ve
   `veri_cek(ARG)` ile bir kez daha dene (kaldigi yerden devam eder).
3. `veri_ozeti(ARG)` cagir; gonderi sayisini (N) not et.

## 2. Hepsini okut ve notlat (Haiku okuyucular)

1. `notlari_oku(ARG)` cagir. Cevaptaki "Notlanmamis:" araliklarini al (hepsi notlandiysa 3. adima gec).
2. Notlanmamis gonderileri 10'arli araliklara bol (orn. 0-9, 10-19, ...).
3. Her aralik icin `reddit-rapor:okuyucu` alt ajanini baslat. Ayni anda en fazla 5 okuyucu
   calistir; biri bitince sonrakini baslat. Her okuyucuya su mesaji ver:
   "Veri seti: ARG. Aralik: [A..B]." (odak varsa ekle: "Ozel odak: <odak>; bununla ilgili
   ayrintilari ozellikle notla.")
4. Tum okuyucular bitince `notlari_oku(ARG)` ile kapsami kontrol et. Hala notlanmamis
   gonderi varsa sadece onlar icin okuyucuyu yeniden calistir (en fazla 2 tur).
   Yine eksik kalirsa raporda hangi gonderilerin eksik oldugunu belirt.

Gonderileri kendin OKUMA; okuma okuyuculara ait. Sen sadece notlarla calisirsin.

## 3. Rapor (sadece notlardan)

1. `notlari_oku(ARG)` ile tum notlari al.
2. Sayimlari etiketlerden yap ve her bulgu icin iki sayi ver:
   - kac GONDERIDE gecti (KONU DISI gonderiler haric),
   - kac KISI bahsetti (gonderi sahibi + destekleyen/yeni bilgi veren yorumcular).
   Yuzdeleri konu disi olmayan gonderi sayisina gore ver. Etiket yazimlari az farkliysa
   (orn. `ivermectin` / `ivermectin cream`) birlestir ve bunu belirt.
3. Raporu Turkce, markdown olarak su yapida yaz:
   - **Yonetici ozeti** (5-7 madde)
   - **Veri kapsami ve yontem**: subreddit, donem, kac gonderi, kaci konu disi, yorumlarin
     tamaminin okundugu ve gonderiye gore siniflandirildigi
   - **Semptomlar ve hastalik deneyimi**
   - **Tani sureci ve saglik sistemi deneyimleri**
   - **Tedaviler / urunler tablosu**: ad | gonderi sayisi | kisi sayisi | olumlu | olumsuz |
     karisik | sik bahsedilen yan etkiler
   - **Tetikleyiciler ve yasam tarzi**
   - **Psikolojik ve sosyal etki**
   - **Yorumlarin gonderilerle iliskisi**: yorumlarda guclu bicimde desteklenen iddialar,
     duzeltilen / itiraz goren iddialar, sadece yorumlardan gelen onemli bilgiler
   - **Toplulugun en cok sordugu sorular**
   - **Riskli / kanitsiz oneriler** (uyari olarak, tavsiye olarak DEGIL; topluluk tepkisiyle)
   - (odak varsa) **Ozel odak: <odak>** - ayri ve derin bolum
   - **Ornek gonderiler**: [n] numarali birkac gonderi, kendi cumlelerinle kisa ozet
   - **Sinirliliklar**: oz-bildirim; sadece en populer N gonderi (secilim yanliligi);
     "ise yaradi" anlatimlari anekdottur, klinik kanit degildir; notlar otomatik
     cikarildi, onemli bir iddia icin `gonderi_oku` ile kaynaga bakilabilir
   - Son satir: "Bu rapor bir topluluk analizidir, tibbi tavsiye degildir. Tedavi
     kararlari icin hekime danisin."
   Tum sayilar notlara dayansin; tahmin ettigin yerleri belirt.
4. `rapor_kaydet(icerik=<rapor>, ARG, dosya_adi="rapor.md")` ile kaydet.
5. Kullaniciya raporu goster ve kaydedilen dosya yolunu ver.
