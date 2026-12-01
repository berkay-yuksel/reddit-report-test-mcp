# 🩺 reddit-rapor

**Bir subreddit'teki gerçek hasta deneyimlerini Claude ile okuyup Türkçe rapora dönüştür.**

`r/Rosacea` gibi bir sağlık topluluğunun en çok etkileşim alan gönderilerini **bütün yorumlarıyla birlikte** okur. Her yorumu ait olduğu gönderiye göre değerlendirir: destekliyor mu, düzeltiyor mu, yeni bilgi mi veriyor? Sonra hepsini tek bir raporda toplar:

- Hangi tedaviler, ürünler ve yöntemler konuşuluyor, kaç kişi işe yaradığını, kaç kişi yaramadığını söylüyor
- Sık bahsedilen yan etkiler ve tetikleyiciler
- Tanı süreci ve doktor deneyimleri
- Psikolojik ve sosyal etkiler
- Toplulukta yayılan riskli ya da kanıtsız öneriler ve topluluğun bunlara tepkisi
- Toplulukta en çok sorulan sorular

Reddit hesabı, API anahtarı ya da kurulum gerekmez. Sadece Claude hesabın yeterli.

---

## 🔌 Bağlan

claude.ai'nin web, masaüstü ve mobil sürümlerinde çalışır. **Free plan dahil.**

1. claude.ai'de **Ayarlar → Connectors** sayfasını aç.
2. **Özel connector ekle** (Add custom connector) butonuna bas.
3. Bilgileri gir:
   - **Ad:** `reddit-rapor`
   - **URL:** `https://reddit-rapor.onrender.com/mcp/raporx0x6x5x3`
4. **Ekle**'ye bas.

Bağlandığını kontrol etmek için bir sohbette mesaj kutusunun altındaki araçlar menüsüne bak. `reddit-rapor` orada açık görünmeli.

> Free planda en fazla bir özel connector eklenebilir.

---

## 🚀 Kullan

Rapor iki adımda çıkar. Okumayı hızlı ve ucuz model yapar, analizi güçlü model.

### 1. adım: Notla (Haiku)

Yeni bir sohbet aç, model olarak **Haiku**'yu seç ve şunu yaz:

```
r/Rosacea notla
```

Claude veriyi çeker, gönderileri 10'ar 10'ar bütün yorumlarıyla okur ve her gönderi için not çıkarır. Notlar sunucuda saklanır. Bitince sana bir **link** verir.

### 2. adım: Raporla (Opus veya Sonnet)

Linke tıkla. Yeni bir sohbet, mesaj önceden yazılmış halde açılır. Model olarak **Opus**'u seç (Free plandaysan **Sonnet**'i) ve gönder'e bas.

Rapor yalnızca notlardan yazılır, yani bu adım hızlıdır.

> Link açılmazsa yeni bir sohbet açıp `r/Rosacea raporla` yazman yeterli.

---

## ⌨️ Komutlar

Subreddit adını kendi seçtiğinle değiştir. `r/` yazıp yazmaman fark etmez.

### Notlama (Haiku ile)

| Ne yapmak istiyorsun | Yaz |
|---|---|
| Varsayılan: son 1 yıl, en iyi 100 gönderi | `r/Rosacea notla` |
| Hızlı bir deneme | `r/Rosacea notla (gun=30, top=10)` |
| Süreyi ve gönderi sayısını sen seç | `r/Rosacea notla (gun=180, top=50)` |
| Bir konuya ağırlık ver | `r/Rosacea notla (top=50, odak="lazer tedavileri")` |
| Yarıda kaldı, devam et | `r/Rosacea notlamaya devam et (gun=180, top=50)` |

### Rapor (Opus veya Sonnet ile)

| Ne yapmak istiyorsun | Yaz |
|---|---|
| Rapor | `r/Rosacea raporla (gun=180, top=50)` |
| Belli bir konuya odaklı rapor | `r/Rosacea raporla (gun=180, top=50, odak="yan etkiler")` |

### Diğer

| Ne yapmak istiyorsun | Yaz |
|---|---|
| Hazır veri setlerini gör | `reddit-rapor'da hangi veri setleri var?` |
| Verinin genel özeti | `r/Rosacea verisinin özetini göster (gun=180, top=50)` |
| Belli bir konuyu ara | `r/Rosacea verisinde "ivermectin" geçen gönderileri göster` |
| Verileri güncelle | `r/Rosacea verisini yenile ve baştan notla` |

---

## ⚙️ Parametreler

| Parametre | Ne işe yarar | Varsayılan | Örnek |
|---|---|---|---|
| `gun` | Kaç gün geriye gidilsin | `365` | `gun=90` |
| `top` | Puana göre en iyi kaç gönderi okunsun. Bu gönderilerin bütün yorumları da okunur. | `100` | `top=30` |
| `odak` | Notlarda ve raporda ayrıca derinleşilecek konu | yok | `odak="demodex"` |

> ⚠️ **Notlarken ve raporlarken aynı `gun` ve `top` değerlerini kullan.** Her `gun` ve `top` kombinasyonu ayrı bir veri setidir. `top=50` ile notlayıp `top=100` ile rapor istersen notlar bulunamaz.

**Hangi `top` değerini seçmeliyim?**

| `top` | Kabaca | Ne için |
|---|---|---|
| 10 | Birkaç yüz yorum, birkaç dakika | Denemek için |
| 30–50 | 2–3 bin yorum | Dengeli bir rapor |
| 100 | 5 bin üzeri yorum, birkaç Haiku sohbeti sürebilir | Kapsamlı rapor |

Yorum sayısı subreddit'e göre çok değişir. Bunlar yaklaşık değerlerdir.

---

## 📄 Raporda neler var?

- **Yönetici özeti**
- **Veri kapsamı ve yöntem**
- **Semptomlar ve hastalık deneyimi**
- **Tanı süreci ve sağlık sistemi deneyimleri**
- **Tedaviler ve ürünler tablosu:** her biri için kaç gönderide geçtiği, kaç kişinin bahsettiği, olumlu, olumsuz ve karışık deneyim sayıları ve yan etkiler
- **Tetikleyiciler ve yaşam tarzı**
- **Psikolojik ve sosyal etki**
- **Yorumların gönderilerle ilişkisi:** hangi iddialar desteklendi, hangileri düzeltildi
- **Toplulukta en çok sorulan sorular**
- **Riskli ve kanıtsız öneriler**
- **Örnek gönderiler** (linkleriyle)
- **Sınırlılıklar**

---

## ❓ Sık sorulanlar

**İlk mesajda hata aldım ya da çok yavaştı.**
Sunucu bir süre kullanılmayınca uyku moduna geçiyor. İlk istekte uyanması bir dakika kadar sürebilir. Biraz bekleyip tekrar dene.

**Notlama yarıda kaldı.**
Sorun değil, notlar sunucuda saklanıyor. Yeni bir Haiku sohbeti aç ve aynı parametrelerle `r/Rosacea notlamaya devam et (gun=..., top=...)` yaz. Kaldığı yerden devam eder.

**"Notlar bulunamadı" diyor.**
Büyük ihtimalle notlarken ve raporlarken farklı `gun` veya `top` değerleri kullandın. `reddit-rapor'da hangi veri setleri var?` yazıp hazır olanlara bak.

**Neden iki ayrı sohbet açılıyor?**
Okuma çok fazla metin demek, bunu ucuz ve hızlı bir modele yaptırıyoruz. Raporu yazan güçlü model ise sadece notları görüyor. Aynı sohbette model değiştirseydik güçlü model bütün okuma geçmişini de devralırdı ve bu çok daha pahalı olurdu.

**Haiku'dan başka bir modelle notlayabilir miyim?**
Evet, her model çalışır. Haiku hem hızlı hem kullanım limitinden en az yiyen model olduğu için öneriliyor.

**Free planda limit doldu.**
Notlar kaybolmuyor. Limit yenilendiğinde "devam et" ile kaldığın yerden sürdürebilirsin. İlk denemelerde `top=10–30` kullanmanı öneririm.

**Başka biri aynı subreddit'i notladıysa ne olur?**
Aynı `gun` ve `top` değerleriyle hazır notlar varsa doğrudan rapor adımına geçebilirsin.

**Veriler ne kadar güncel?**
Veri çekildiği anın verisidir. Güncellemek için `r/Rosacea verisini yenile ve baştan notla` yaz. Sunucu yeniden başlatılırsa eski veriler silinir ve otomatik olarak yeniden çekilir.

---

## 🔒 Veri ve gizlilik

- Veriler [Arctic Shift](https://arctic-shift.photon-reddit.com) adlı herkese açık Reddit arşivinden çekilir. Sadece herkese açık gönderi ve yorumlar kullanılır.
- Kullanıcı adları rapora yazılmaz. Gönderilere numara ve linkle atıf yapılır.
- Çekilen veri ve notlar sunucuda geçici olarak durur ve aynı sunucuyu kullanan herkesle ortaktır.
- Puanlar arşive alındığı anın puanlarıdır. Reddit'teki güncel sıralama biraz farklı olabilir.

---

## ⚠️ Sorumluluk reddi

Bu araç bir **topluluk analizi** üretir, **tıbbi tavsiye değildir.** Raporlarda geçen "işe yaradı" anlatımları kişisel deneyimlerdir, klinik kanıt yerine geçmez. Tedavi kararları için mutlaka hekimine danış.

---

## 🛠️ Claude Code kullanıcıları için

Claude Code'da her şeyi tek komutla yapan bir eklenti de var: okuma paralel Haiku ajanlarıyla otomatik yapılıyor, rapor tek seferde çıkıyor.

```
claude plugin marketplace add berkay-yuksel/reddit-report-test-mcp
claude plugin install reddit-rapor@reddit-rapor-pazari
```

Kullanım:

```
/reddit-rapor:rapor Rosacea
/reddit-rapor:rapor Rosacea gun=180 top=50 odak="lazer tedavileri"
```

Gereksinim: [uv](https://docs.astral.sh/uv/getting-started/installation/). Ayrıntılar için [KURULUM.md](KURULUM.md) dosyasına bak.

---

## 🖥️ Kendi sunucunu kurmak

Kendi sunucunu Render'da ücretsiz kurmak için [KURULUM.md](KURULUM.md) dosyasındaki adımları izle.
