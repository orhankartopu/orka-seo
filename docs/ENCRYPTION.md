# Veri şifreleme

| Veri | Durum |
|---|---|
| Google OAuth access/refresh token | Şifreli. Eski düz dosya ilk okumada dönüştürülür |
| Yeni yedekler | Şifreli (Fernet: AES-128-CBC + HMAC-SHA256). Ad `.db` kalır |
| Eski yedekler | **Düz kalır**; silinmez, geri yüklenebilir |
| Canlı veritabanları, OAuth client dosyası | Şifresiz; FileVault açık olmalı |

## Anahtar
`~/.config/orka-seo/data.key` (0600), ilk kullanımda üretilir. `ORACLE_KEY_FILE` ile yer,
`ORACLE_DATA_KEY` ile değer verilebilir. Projede, veritabanında ve yedeklerde durmaz.

## Kurtarma
- **Anahtarı parola yöneticisine ya da ayrı bir diske yedekleyin.** Kaybolursa şifreli yedekler açılamaz.
- OAuth token'ları için anahtar kaybında veri kaybı olmaz: yeniden yetkilendirin.
- Yeni makine: önce anahtar dosyasını aynı yola koyun (0600), sonra geri yükleyin.
- Yedek şifrelemeyi kapatmak: `ORACLE_BACKUP_ENCRYPT=0`.
- Anahtar döndürme aracı yoktur.
