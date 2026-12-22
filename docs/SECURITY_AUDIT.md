# Güvenlik denetimi — Aralık 2026

Kod incelemesi ve otomatik testler. **Canlı sızma testi yapılmadı.**

## Bulunan ve düzeltilenler
| Önem | Bulgu |
|---|---|
| Critical | Köprü anahtarı, cihaz kayıtları ve eşleştirme verisi herkese açık depodaydı (geçmiş temizliği bekliyor) |
| High | Eşleşmiş cihaz başka cihazı iptal edebiliyor, yıkıcı işlemleri çalıştırabiliyordu |
| High | Host/Origin denetimi yoktu (DNS rebinding, CSRF) |
| High | Yönlendirme ve sitemap üzerinden SSRF; DNS rebinding TOCTOU |
| High | Geri yükleme WAL verisini kaybedebiliyor, boş yedek canlı veritabanını ezebiliyordu |
| High | Hesap makinesi aracı servisi kilitleyebiliyor; araç izin seviyesi ve tam acil durdurma yoktu |
| High (mobil) | Telefon token'ı herhangi bir adrese düz HTTP ile gönderebiliyordu |
| Medium | Eşleştirme yarışları, kilitsiz cihaz dosyası, sınırsız dosya/CSV boyutu, loglarda sır ve satır enjeksiyonu, gevşek dosya izinleri, OAuth sağlamlaştırmaları |

## Bilinen sınırlamalar
- TLS yalnız tasarım ve örnek; düz LAN modu şifresiz.
- Yerel anahtar aynı kullanıcının süreçlerine karşı korumaz.
- Cihaz yetkisi iki düzeyli; cihaz başına rol yok.
- Kritik işlemlerde ayrı "onay" adımı yalnız bazı akışlarda var; geri yükleme `confirm` istemiyor.
- Eski yedekler ve canlı veritabanları şifresiz; anahtar döndürme aracı yok.
- İstem sınırlayıcıları prompt injection'ı azaltır, engellemeyi garanti etmez; canlı modelle sınanmadı.
- Tam CSP yok (yalnız çerçeve, nesne, base-uri).
- `sitecrawl` toplu taraması robots.txt uygulamıyor (önceden beri).
- Mobil değişiklikler derlenmedi; uygulama arka plan ekran koruması yok.
- Android release imza ayarı ve izin düzeltildi ama derlenmedi.
- Bandit B608 (dinamik SQL) uyarıları CI'da atlanır; hepsi tek tek doğrulanmadı.
- Gerçek Google ile OAuth ve dış sitelerle tarama denenmedi.
