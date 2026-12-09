import 'package:flutter/material.dart';

/// PROJECT ORACLE — Premium Dark / Neon-Lime tasarım token'ları (Mobile Visual Redesign).
/// Tek kaynak: renkler widget'larda sabit kodlanmaz, buradan gelir. Token İSİMLERİ korundu
/// (eski ekranlar `purple`/`accent` alias'larıyla otomatik yeni lime paletini alır); yalnız DEĞERLER
/// güncellendi. `purple` artık lime'dır (imza vurgu); `violet` = muted lime (V2 shadow ayrımı).
class OracleColors {
  OracleColors._();

  // Arka planlar (siyah / antrasit, lime'a hafif kayan koyu)
  static const bg = Color(0xFF090A09);        // birincil
  static const bg2 = Color(0xFF101110);       // yükseltilmiş
  static const surface = Color(0xFF171917);   // kart (birincil)
  static const card2 = Color(0xFF1D201D);     // kart ikincil
  static const card3 = Color(0xFF242724);     // kart üçüncül
  static const glass = Color(0x14FFFFFF);
  static const border = Color(0xFF292D28);    // ince kenar

  // İmza vurgu — Neon lime (token adı `purple` KORUNDU → uygulama geneli otomatik)
  static const purple = Color(0xFFC1F52B);    // = lime (imza)
  static const lime = Color(0xFFC1F52B);
  static const limeSecondary = Color(0xFFA8DF1E);
  static const limeMuted = Color(0xFF718F30);
  static const violet = Color(0xFF718F30);    // V2 shadow etiketi → muted lime (lime'dan ayrık)
  static const lavender = Color(0xFFA8DF1E);
  static const purpleDeep = Color(0xFFA4DB18);

  // İkincil veri vurgusu (ölçülü; ikincil seriler gri)
  static const cyan = Color(0xFF8FD17A);
  static const teal = Color(0xFF78C77B);
  static const green = Color(0xFF78C77B);   // doğrulanmış başarı
  static const orange = Color(0xFFE5B94B);  // uyarı / SEO riski
  static const red = Color(0xFFE66B6B);     // hata

  // Metin
  static const text = Color(0xFFF5F6F3);
  static const textDim = Color(0xFFA5AAA1);
  static const textMuted = Color(0xFF72776F);

  // Gradyanlar (ölçülü)
  static const purpleGradient = LinearGradient(
    colors: [lime, purpleDeep], begin: Alignment.topLeft, end: Alignment.bottomRight);
  static const limeGradient = LinearGradient(
    colors: [Color(0xFFC1F52B), Color(0xFFA4DB18)], begin: Alignment.topLeft, end: Alignment.bottomRight);
  static const cardGradient = LinearGradient(
    colors: [Color(0xFF202320), Color(0xFF111311)], begin: Alignment.topLeft, end: Alignment.bottomRight);
  static const glassGradient = LinearGradient(
    colors: [Color(0x14FFFFFF), Color(0x0AFFFFFF)], begin: Alignment.topLeft, end: Alignment.bottomRight);

  /// Lime üstünde okunacak koyu metin (kontrast).
  static const onLime = Color(0xFF0B0F08);

  /// Durum → renk (yeşil=doğrulanmış başarı, turuncu=uyarı, kırmızı=hata). Renk TEK BAŞINA kullanılmaz.
  static Color status(String? s) {
    switch ((s ?? '').toLowerCase()) {
      case 'ok': case 'up': case 'connected': case 'completed': case 'verified':
      case 'success': case 'done': case 'validated': case 'allow':
        return green;
      case 'warning': case 'waiting': case 'pending': case 'paused':
      case 'reviewing': case 'require_approval': case 'new':
        return orange;
      case 'critical': case 'error': case 'failed': case 'down': case 'deny':
      case 'invalidated': case 'contradictory':
        return red;
      case 'info': case 'active': case 'running':
        return lime;
      default:
        return textDim;
    }
  }
}

/// Hareket (motion) token'ları — anlamlı, ölçülü animasyon (150–340 ms).
class OracleMotion {
  OracleMotion._();
  static const fast = Duration(milliseconds: 180);
  static const normal = Duration(milliseconds: 260);
  static const slow = Duration(milliseconds: 340);
  static const counter = Duration(milliseconds: 650);
  static const curve = Curves.easeOutCubic;
  static const curveIn = Curves.easeInOut;
}

/// Boşluk ve köşe yarıçapı ölçeği (premium: büyük radius).
class OracleSpace {
  OracleSpace._();
  static const xs = 4.0, sm = 8.0, md = 12.0, lg = 16.0, xl = 20.0, xxl = 28.0;
  static const screenPad = 18.0;
  static const radius = 22.0, radiusSm = 14.0, radiusLg = 26.0, radiusPill = 999.0;
}
