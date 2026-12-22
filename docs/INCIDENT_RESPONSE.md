# Güvenlik olayı müdahalesi

1. **Kes:** LAN modunu kapat, `./stop-oracle.sh`.
2. **Koru:** `shared/.net_audit.log`, `data/` ve servis loglarının kopyasını al.
3. **İptal et:** köprü anahtarı, cihaz token'ları, Google bağlantısı ([SECRET_ROTATION.md](SECRET_ROTATION.md)).
4. **İncele:** `auth_failed`, `pair_*`, `blocked_*`, `forbidden_for_device` kayıtları.
5. **Onar ve doğrula:** testler, `gitleaks git --config .gitleaks.toml`.
6. **Kaydet:** ne oldu, hangi veri etkilendi. Kişisel veri etkilendiyse KVKK bildirim yükümlülüğünü
   değerlendirin.
