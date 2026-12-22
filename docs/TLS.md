# TLS tasarımı

**Durum: tasarım ve örnek yapılandırma. Caddy ve telefonla denenmedi.**

| Kullanım | Komut | Trafik |
|---|---|---|
| Yerel (varsayılan) | `./start-oracle.sh` | Makineden çıkmaz |
| Güvenilir LAN, TLS | `ORACLE_MODE=tls ./start-oracle.sh` + Caddy | Şifreli |
| Güvenilir LAN, düz HTTP | `ORACLE_MODE=lan ./start-oracle.sh` | **Şifresiz**; token aynı ağdan dinlenebilir |

## Neden vekil
Servisler 127.0.0.1'de kalır; web paneli, köprü ve sağlık kontrolleri değişmez. Vekil telefonun IP'sini
`X-Forwarded-For` ile iletir, uvicorn bunu yalnız 127.0.0.1'den kabul eder; LAN kuralları ve cihaz token'ı
aynen uygulanır.

## Kurulum
1. `brew install caddy`
2. `ops/tls/Caddyfile.example` → `ops/tls/Caddyfile`, IP'yi Mac'in adresiyle değiştir.
3. Caddy kök sertifikasını (`~/Library/Application Support/Caddy/pki/authorities/local/root.crt`)
   telefona kur ve güvenilir olarak işaretle.
4. Uygulamada adresi `https://192.168.1.10` biçiminde yaz.

## Sertifika doğrulaması
Uygulama doğrulamayı hiçbir durumda kapatmaz. **Android'de Dart, kullanıcının kurduğu kök sertifikaya
güvenmez**; bu durumda bağlantı reddedilir. Çözüm: kök sertifikayı uygulamaya gömüp
`SecurityContext.setTrustedCertificatesBytes` ile eklemek (henüz yapılmadı). iOS davranışı denenmeli.
