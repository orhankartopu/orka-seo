# Yerel yetkilendirme

Mac'ten gelen istekler de kimlik gösterir. Anahtar: `shared/.local_token` (0600, ilk kullanımda üretilir)
ya da `ORACLE_LOCAL_TOKEN` (en az 32 karakter).

- Web paneli: `./scripts/local-token.sh` anahtarı panoya kopyalar; `/ui` giriş ekranına yapıştırın.
  Çerez HttpOnly ve SameSite=Strict'tir; aynı giriş iki panelde de geçer.
- Komut satırı: `curl -H "X-Local-Token: $(cat shared/.local_token)" http://127.0.0.1:8100/net/devices`
- Kimliksiz açık kalanlar: `/`, `/health` (yalnız "ok"), `/net/status`, `/net/pair`, `/static`.
- Anahtarı yenilemek: servisleri durdurun, dosyayı silin, başlatın.

## Sınırlar
- Sizin kullanıcınızla çalışan bir program anahtar dosyasını okuyabilir. Bu önlem tarayıcı sayfalarına,
  diğer kullanıcılara ve dosyaya erişemeyen süreçlere karşıdır.
- Çerez porta bağlı değildir: 127.0.0.1 üzerinde başka porttaki bir sunucu, tarayıcı onu ziyaret ederse
  çerezi görebilir. O porttaki sayfa çerezle değişiklik yapamaz ama güvenmediğiniz yerel sunucu çalıştırmayın.
