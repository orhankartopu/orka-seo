# Anahtar yenileme ve iptal

## Köprü anahtarı
Öncelik: `BRIDGE_TOKEN` ortam değişkeni, yoksa `shared/.bridge_token`; ikisi de yoksa otomatik üretilir (0600).
Daha önce yayımlanan anahtar kodda özet ile reddedilir.

Yenileme: iki servisi durdur, `shared/.bridge_token` dosyasını sil (değişken kullanıyorsan değiştir), başlat.

## Cihaz token'ları
Tek cihaz: Mac'te `POST /net/devices/{id}/revoke`. Etkisi iki serviste anında.

Tüm cihazlar (sızıntı sonrası): servisleri durdur, `shared/.devices.json` dosyasını yedekleyip sil,
başlat, telefonu yeniden eşleştir.

## Google (GSC / GA4)
`ai-seo-analyzer` içinde: `uv run python -m app.gsc_auth --disconnect` ve
`uv run python -m app.ga4_auth --disconnect`. Ardından Google hesabı izinlerinden uygulamayı kaldır.

## Depoya sır girdiyse
Önce anahtarı iptal et; geçmiş temizliği bunun yerine geçmez.
