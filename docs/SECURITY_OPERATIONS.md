# Güvenlik işletimi

## Kurulum
- `brew install gitleaks && git config core.hooksPath .githooks`
- GitHub'da Secret scanning ve Push protection açın.

## Güvenli güncelleme
1. Servisleri durdur (`./stop-oracle.sh`).
2. `data/` klasörlerini ve `shared/` dosyalarını yedekle.
3. Güncellemeyi al, `uv sync`, testleri çalıştır, başlat.
4. launchd kullanıyorsan `ops/launchd/install-launchd.sh` ile plist'leri yeniden kur.

## Acil durdurma
- SEO: otonomi ekranındaki acil durdurma.
- LACC: `LACC_AGENT_STOP=1` ya da veritabanı klasörüne `AGENT_STOP` dosyası.
İki servisin anahtarı ayrıdır.

## Veri saklama
| Veri | Süre |
|---|---|
| Güvenlik logu `shared/.net_audit.log` | 2 MB + 1 eski kopya (IP içerir) |
| Denetim kaydındaki ağ IP'leri | Süresiz; `ORACLE_IP_RETENTION_DAYS=90` verilirse eskiler maskelenir |
| Cihaz kaydı | Ad, /24 alt ağ, zamanlar; iptal edilse de dosyada kalır |
| Yedekler | Otomatik silinmez; disk kullanımını izleyin |

## Yedekleme
Yeni yedekler şifrelenir ([ENCRYPTION.md](ENCRYPTION.md)); anahtarı ayrıca yedekleyin. Geri yükleme yalnız Mac'ten yapılır, öncesinde otomatik
kopya alınır. Geri yükleme eski izin ve denetim kayıtlarını da geri getirir; sonrasında servisi yeniden başlatın.
