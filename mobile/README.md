# AI Command Center (Flutter)

İki servisi (Local AI Control Center + AI SEO Analyzer) tek mobil uygulamadan yöneten Flutter uygulaması. `shared/API_CONTRACTS.md`'deki ortak JSON/token sözleşmesini kullanır.

## Durum (dürüst)

- **Statik analiz:** `flutter analyze` → **No issues found**.
- **Cihazda derleme/çalıştırma:** bu oturumda **yapılmadı** (fiziksel cihaz/simülatör ve `flutter build` gerektirir). Kod modüler ve analiz-temizdir; gerçek cihazda çalıştırma kullanıcı tarafından yapılmalıdır.

## Mimari

```
lib/
├── config.dart          # API adresleri (LAN IP ile yapılandırılabilir) + ortak token
├── api/
│   ├── api_client.dart  # HTTP + zaman aşımı/hata/bağlantı yönetimi
│   └── services.dart    # LaccApi + SeoApi (uç nokta sözleşmeleri)
├── screens/
│   ├── home_screen.dart     # genel sistem durumu (iki servis + operasyon KPI)
│   ├── lacc_screen.dart     # Local AI sohbet
│   ├── seo_screen.dart      # SEO dashboard + görev onaylama/reddetme
│   └── settings_screen.dart # API adresleri + token
└── main.dart            # dark tema, alt navigasyon, AsyncView (yükleme/hata)
```

## Çalıştırma (kullanıcı)

```bash
cd mobile
flutter pub get
flutter run        # bir cihaz/simülatör bağlıyken
```

Mobil cihazdan erişim için **Ayarlar**'da MacBook'un LAN IP'sini girin (ör. `http://192.168.1.20:8000`), çünkü `127.0.0.1` yalnızca masaüstünde çalışır. Servisler LAN'da erişilebilir olmalı (SECURITY_PLAN: token ile).

## Kapsanan ekranlar

- Genel durum, Local AI sohbet, SEO dashboard, SEO görev onayı, Ayarlar.
- Sonraki: ajan yönetimi, model durumu, RAG doküman, Keyword/Content, Crawl durumu, Deney sonuçları, SEO Operations (API'ler hazır; ekranlar eklenecek).

## Güvenlik

Tüm AI işlemleri yerel Ollama ile. Dış AI API yok. Kullanıcı onayı gerektiren işlemler (görev onayı) açıkça gösterilir ve otomatik uygulanmaz.
