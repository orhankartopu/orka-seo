import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Bağlantı durumu (Phase 9).
enum ConnStatus { unknown, connecting, connected, unreachable, unauthorized, timeout, serverError, offline }

/// Genel bağlantı durum makinesi (Phase 10 self-healing).
enum ConnState { disconnected, connecting, connected, degraded, reconnecting, authRequired, offline }

String connStateLabel(ConnState s) {
  switch (s) {
    case ConnState.connected: return 'Bağlı';
    case ConnState.connecting: return 'Bağlanıyor';
    case ConnState.reconnecting: return 'Yeniden bağlanıyor';
    case ConnState.degraded: return 'Kısmi (bir servis kapalı)';
    case ConnState.authRequired: return 'Eşleştirme gerekli';
    case ConnState.offline: return 'Çevrimdışı';
    case ConnState.disconnected: return 'Bağlı değil';
  }
}

String connLabel(ConnStatus s) {
  switch (s) {
    case ConnStatus.connected:
      return 'Bağlı';
    case ConnStatus.connecting:
      return 'Bağlanıyor';
    case ConnStatus.unreachable:
      return 'Erişilemiyor';
    case ConnStatus.unauthorized:
      return 'Yetkisiz (eşleştir)';
    case ConnStatus.timeout:
      return 'Zaman aşımı';
    case ConnStatus.serverError:
      return 'Sunucu hatası';
    case ConnStatus.offline:
      return 'Çevrimdışı';
    case ConnStatus.unknown:
      return 'Bilinmiyor';
  }
}

/// Merkezi bağlantı + güvenlik yapılandırması. Tüm IP/URL/token tek yerde.
/// Cihaz token'ı iOS Keychain'de (flutter_secure_storage) saklanır; düz metin değil.
class AppConfig extends ChangeNotifier {
  // iOS: Keychain (varsayılan). Token düz metin olarak saklanmaz.
  static const _storage = FlutterSecureStorage();

  String laccBase;
  String seoBase;
  String? deviceToken; // cihaz eşleştirme token'ı (Keychain)
  String? deviceId;
  String? deviceName;

  ConnStatus seoStatus = ConnStatus.unknown;
  ConnStatus laccStatus = ConnStatus.unknown;
  int? seoLatencyMs;
  int? laccLatencyMs;
  DateTime? lastConnected;
  String? lastError;

  AppConfig({
    this.laccBase = 'http://127.0.0.1:8000',
    this.seoBase = 'http://127.0.0.1:8100',
    this.deviceToken,
  });

  bool get paired => deviceToken != null && deviceToken!.isNotEmpty;
  bool reconnecting = false; // eşzamanlı reconnect döngüsünü önler

  void touch() => notifyListeners();

  /// Loopback, RFC1918 özel IPv4 veya mDNS (.local) adı mı?
  static bool isAllowedHost(String host) {
    final h = host.toLowerCase();
    if (h == 'localhost' || h == '::1') return true;
    if (RegExp(r'^[a-z0-9-]+(\.[a-z0-9-]+)*\.local$').hasMatch(h)) return true;
    final parts = h.split('.');
    if (parts.length != 4) return false;
    final o = <int>[];
    for (final p in parts) {
      if (!RegExp(r'^(0|[1-9][0-9]{0,2})$').hasMatch(p)) return false;
      final n = int.parse(p);
      if (n > 255) return false;
      o.add(n);
    }
    return o[0] == 127 ||
        o[0] == 10 ||
        (o[0] == 172 && o[1] >= 16 && o[1] <= 31) ||
        (o[0] == 192 && o[1] == 168);
  }

  static bool isAllowedBase(String url) {
    final u = Uri.tryParse(url);
    return u != null && (u.scheme == 'http' || u.scheme == 'https') && isAllowedHost(u.host);
  }

  /// Deterministik genel durum makinesi (seo/lacc durumlarından türetilir).
  ConnState get overallState {
    if (reconnecting) return ConnState.reconnecting;
    if (seoStatus == ConnStatus.unauthorized || laccStatus == ConnStatus.unauthorized) return ConnState.authRequired;
    if (seoStatus == ConnStatus.connecting || laccStatus == ConnStatus.connecting) return ConnState.connecting;
    final seoOk = seoStatus == ConnStatus.connected;
    final laccOk = laccStatus == ConnStatus.connected;
    if (seoOk && laccOk) return ConnState.connected;
    if (seoOk || laccOk) return ConnState.degraded;
    if (seoStatus == ConnStatus.unknown && laccStatus == ConnStatus.unknown) return ConnState.disconnected;
    return ConnState.offline;
  }

  /// Kalıcı ayarları yükle (uygulama açılışında).
  Future<void> load() async {
    try {
      laccBase = await _storage.read(key: 'laccBase') ?? laccBase;
      seoBase = await _storage.read(key: 'seoBase') ?? seoBase;
      deviceToken = await _storage.read(key: 'deviceToken');
      deviceId = await _storage.read(key: 'deviceId');
      deviceName = await _storage.read(key: 'deviceName');
      final lc = await _storage.read(key: 'lastConnected');
      if (lc != null) lastConnected = DateTime.tryParse(lc);
    } catch (_) {
      // Keychain erişilemezse varsayılanlarla devam (uygulama yine çalışır).
    }
    notifyListeners();
  }

  Future<void> _persist() async {
    try {
      await _storage.write(key: 'laccBase', value: laccBase);
      await _storage.write(key: 'seoBase', value: seoBase);
      // Silme yalnız clearPairing() içinde: load() okuyamadıysa token yanlışlıkla silinmesin.
      if (deviceToken != null) {
        await _storage.write(key: 'deviceToken', value: deviceToken);
      }
      await _storage.write(key: 'deviceId', value: deviceId ?? '');
      await _storage.write(key: 'deviceName', value: deviceName ?? '');
      if (lastConnected != null) {
        await _storage.write(key: 'lastConnected', value: lastConnected!.toIso8601String());
      }
    } catch (_) {}
  }

  /// Mac IP'sinden her iki URL'yi türet (tek noktadan yapılandırma).
  /// Adres yerel ağ adresi değilse hiçbir şeyi değiştirmez ve false döner.
  /// "https://..." yazilirsa TLS vekilinin portlari (8443/8444) kullanilir; sertifika
  /// dogrulamasi platform varsayilanidir, devre disi birakilmaz. Bkz. docs/TLS.md.
  Future<bool> setHost(String ip, {int? seoPort, int? laccPort}) async {
    final tls = ip.trim().toLowerCase().startsWith('https://');
    final scheme = tls ? 'https' : 'http';
    final clean = ip.trim().replaceAll(RegExp(r'^https?://'), '').split('/').first.split(':').first;
    if (!isAllowedHost(clean)) return false;
    seoBase = '$scheme://$clean:${seoPort ?? (tls ? 8443 : 8100)}';
    laccBase = '$scheme://$clean:${laccPort ?? (tls ? 8444 : 8000)}';
    await _persist();
    notifyListeners();
    return true;
  }

  Future<void> update({String? lacc, String? seo, String? token}) async {
    if (lacc != null) laccBase = lacc;
    if (seo != null) seoBase = seo;
    if (token != null) deviceToken = token;
    await _persist();
    notifyListeners();
  }

  Future<void> setPairing(String token, String id, String name) async {
    deviceToken = token;
    deviceId = id;
    deviceName = name;
    await _persist();
    notifyListeners();
  }

  Future<void> clearPairing() async {
    deviceToken = null;
    deviceId = null;
    deviceName = null;
    try {
      await _storage.delete(key: 'deviceToken');
    } catch (_) {}
    await _persist();
    notifyListeners();
  }

  Future<void> _persistLastConnected() async {
    try {
      await _storage.write(key: 'lastConnected', value: lastConnected!.toIso8601String());
    } catch (_) {}
  }

  void setStatus({ConnStatus? seo, ConnStatus? lacc, int? seoMs, int? laccMs, String? error, bool connectedNow = false}) {
    if (seo != null) seoStatus = seo;
    if (lacc != null) laccStatus = lacc;
    if (seoMs != null) seoLatencyMs = seoMs;
    if (laccMs != null) laccLatencyMs = laccMs;
    lastError = error;
    if (connectedNow) {
      lastConnected = DateTime.now();
      _persistLastConnected();
    }
    notifyListeners();
  }
}

/// Uygulama genelinde paylaşılan tek yapılandırma.
final appConfig = AppConfig();
