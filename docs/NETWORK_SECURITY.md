# Ağ güvenliği

- Varsayılan: `./run.sh` yalnız `127.0.0.1` dinler.
- `./start-oracle.sh` ve launchd de yalnız yerel başlatır.
- LAN açık tercihtir: `ORACLE_MODE=tls` ([TLS.md](TLS.md)) ya da şifresiz `ORACLE_MODE=lan`.
- Modemde 8000, 8100 ve 11434 portlarını **asla yönlendirmeyin**. Servisleri internete açmayın.
- macOS güvenlik duvarını açık tutun.
- Ollama yalnız `127.0.0.1` dinlemeli (`OLLAMA_HOST` ayarlamayın). `OLLAMA_URL` uzak bir adres olursa
  SEO verisi makineden çıkar.
- Servisleri yönetici (root) olmayan kullanıcıyla çalıştırın.

## Ayarlar
| Değişken | Amaç |
|---|---|
| `ORACLE_ALLOWED_HOSTS` | Tünel/özel alan adıyla erişim için izinli Host adları |
| `ORACLE_CORS_ORIGINS` | Ek CORS origin'leri |
| `ORACLE_MAX_BODY_BYTES` | İstek gövdesi sınırı (varsayılan 10 MB) |
| `SEO_ALLOW_PRIVATE_FETCH` | Tarayıcının özel ağa erişmesine izin (metadata yine engelli) |
