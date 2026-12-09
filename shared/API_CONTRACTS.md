# Ortak API Sözleşmeleri ve Kimlik Doğrulama

İki backend (Local AI Control Center :8000, AI SEO Analyzer :8100) ve ileride tek Flutter uygulaması aynı kuralları paylaşır. Mobil uygulama henüz başlatılmadı; burası yalnızca tutarlılık için sabit.

## Genel kurallar

- Taşıma: HTTP + JSON. Gövde ve yanıt `application/json`.
- Yalnızca `127.0.0.1` (LAN erişimi ileride, SECURITY_PLAN'a göre).
- Hata biçimi: FastAPI varsayılanı `{"detail": "..."}`, uygun HTTP kodu (400/404/503).
- Zaman alanları ISO-8601 UTC.
- Liste uçları dizi, tekil uçlar nesne döner.

## Kimlik doğrulama (planlanan, ortak)

- Yerel token: `.env` içindeki `API_TOKEN` (boşsa ilk çalışmada üretilir).
- İstemci (web/mobil) `Authorization: Bearer <token>` gönderir.
- Token cihazda güvenli saklanır (mobilde Keychain).
- İlk sürümde servisler yerel olduğundan zorunlu değil; LAN erişimi açılırken etkinleştirilecek. İki servis de aynı token şemasını kullanacak.

## Uç nokta aileleri

| Alan | LACC (:8000) | SEO (:8100) |
|------|--------------|-------------|
| Sağlık | `GET /health` | `GET /health` |
| Sohbet | `POST /chat` | — |
| Ajan | `POST /agent` | — |
| Konuşmalar | `/conversations*` | — |
| Araçlar | `/tools*` | — |
| Modeller | `/models*` | (ortak Ollama) |
| Görevler | `/tasks*` | — |
| İçe aktarma | — | `/import/*` |
| Dashboard | `/ (dashboard UI)` | `/dashboard` |
| İçgörü | `/agent` | `/insights` |

## Flutter'ın kullanacağı akışlar (ileride)

Ajan yönetimi, model değiştirme, görev başlatma, konuşma görüntüleme → LACC.
SEO raporları, strateji, deney sonuçları → SEO Analyzer.
Her ikisi de aynı token ve JSON sözleşmesini kullanır; mobil tek uygulamadan iki backend'e bağlanır.
