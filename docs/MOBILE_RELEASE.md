# Mobil release

## Android imzası
Depoya girmeyen `mobile/android/key.properties` gerekir; yoksa release derlemesi durur.

```
keytool -genkeypair -v -keystore ~/orka-release.jks -keyalg RSA -keysize 4096 -validity 10000 -alias orka
```

`key.properties` alanları: `storeFile` (tam yol), `storePassword`, `keyAlias`, `keyPassword`.
Anahtar deposunu ayrıca yedekleyin; kaybolursa uygulama güncellenemez.

## Yayından önce
`flutter analyze`, `flutter test`, `flutter build appbundle --release`, cihazda eşleştirme ve iptal denemesi.
Bu adımlar henüz çalıştırılmadı (Flutter kurulu ortam yoktu).
