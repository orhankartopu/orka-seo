# Güvenlik

ORKA SEO tek kullanıcılı, yerel çalışan bir sistemdir. İnternete açılmak için tasarlanmamıştır.

## Açık bildirimi
Güvenlik açığını herkese açık issue yerine GitHub'ın özel "Report a vulnerability" bölümünden bildirin
(Settings → Security → Private vulnerability reporting açık olmalı).

## Tehdit modeli
| Tehdit | Önlem |
|---|---|
| Aynı ağdaki yetkisiz cihaz | LAN modu varsayılan kapalı; açıkken özel ağ + cihaz token'ı |
| Kötü niyetli web sayfası (CSRF, DNS rebinding) | Host, Origin, Referer, Sec-Fetch-Site denetimi; CORS açık liste |
| Eşleştirme kodu tahmini | 5 dk, tek kullanım, 5 hatada kod yanar ve IP 15 dk engellenir |
| Tarayıcının iç ağa yönlendirilmesi (SSRF) | DNS sonrası IP doğrulama ve sabitleme, her yönlendirmede tekrar |
| Güvenilmeyen içerikle ajan kandırma | Veri sınırlayıcıları, araç izin seviyeleri, acil durdurma |
| Gizli anahtarın depoya girmesi | .gitignore, gitleaks (CI ve pre-push) |

## Güvenlik sınırları
- Mac'ten gelen istekler de yerel anahtar ister ([ayrıntı](docs/LOCAL_AUTH.md)). Aynı kullanıcıyla çalışan
  bir program anahtar dosyasını okuyabilir.
- LAN trafiği düz HTTP'dir. Güvenmediğiniz ağlarda LAN modunu açmayın.

## Belgeler
- [Ağ güvenliği](docs/NETWORK_SECURITY.md)
- [Yerel yetkilendirme](docs/LOCAL_AUTH.md)
- [Şifreleme](docs/ENCRYPTION.md)
- [TLS](docs/TLS.md)
- [Mobil release](docs/MOBILE_RELEASE.md)
- [İşletim](docs/SECURITY_OPERATIONS.md)
- [Anahtar yenileme](docs/SECRET_ROTATION.md)
- [Olay müdahalesi](docs/INCIDENT_RESPONSE.md)
- [Denetim raporu ve bilinen sınırlamalar](docs/SECURITY_AUDIT.md)
- [Endpoint envanteri](docs/ENDPOINTS.md)
