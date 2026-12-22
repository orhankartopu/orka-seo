import 'dart:async';
import 'dart:convert';
import 'package:http/http.dart' as http;
import '../config.dart';
import 'services.dart' show Cache;

/// Normalize edilmiş API hatası (bağlantı durumu sınıfı ile).
class ApiException implements Exception {
  final String message;
  final ConnStatus kind;
  final int? statusCode;
  ApiException(this.message, {this.kind = ConnStatus.serverError, this.statusCode});
  bool get isUnauthorized => kind == ConnStatus.unauthorized;
  @override
  String toString() => message;
}

/// Merkezi HTTP istemcisi: cihaz token başlığı, zaman aşımı, güvenli GET retry,
/// hata normalizasyonu. Mutasyonlar (POST) idempotency olmadan tekrar edilmez.
class ApiClient {
  final String base;
  final Duration timeout;
  ApiClient(this.base, {this.timeout = const Duration(seconds: 12)});

  /// Sunucunun iptal edilmiş/geçersiz cihaz token'ı için döndürdüğü 401 gövdesi.
  static const _revokedDetail = 'Cihaz doğrulanmadı; önce eşleştirin.';

  Map<String, String> get _headers {
    final h = {'Content-Type': 'application/json'};
    final t = appConfig.deviceToken;
    if (t != null && t.isNotEmpty) h['X-Device-Token'] = t;
    return h;
  }

  /// Cleartext HTTP ve cihaz token'ı yalnız loopback / özel LAN adreslerine gider.
  /// (ATS ve Android ayarları dart:io soketlerine uygulanmaz; kontrol burada.)
  Uri _uri(String path) {
    if (!AppConfig.isAllowedBase(base)) {
      throw ApiException('Yalnız yerel ağ adreslerine bağlanılır.', kind: ConnStatus.unreachable);
    }
    return Uri.parse('$base$path');
  }

  Future<dynamic> get(String path, {int retries = 1}) async {
    for (var attempt = 0; ; attempt++) {
      try {
        final h = _headers;
        final r = await http.get(_uri(path), headers: h).timeout(timeout);
        return _handle(r, h['X-Device-Token']);
      } on TimeoutException {
        if (attempt >= retries) {
          throw ApiException('Zaman aşımı: $base ulaşılamadı.', kind: ConnStatus.timeout);
        }
      } on ApiException {
        rethrow; // HTTP hatası — retry etme (401/4xx)
      } catch (e) {
        if (attempt >= retries) {
          throw ApiException('Erişilemiyor: $base', kind: ConnStatus.unreachable);
        }
      }
      await Future.delayed(Duration(milliseconds: 300 * (attempt + 1)));
    }
  }

  Future<dynamic> post(String path, [Map<String, dynamic>? body]) async {
    try {
      final h = _headers;
      final r = await http
          .post(_uri(path), headers: h, body: jsonEncode(body ?? {}))
          .timeout(const Duration(seconds: 120));
      return _handle(r, h['X-Device-Token']);
    } on TimeoutException {
      throw ApiException('Zaman aşımı.', kind: ConnStatus.timeout);
    } on ApiException {
      rethrow;
    } catch (e) {
      throw ApiException('Erişilemiyor: $base', kind: ConnStatus.unreachable);
    }
  }

  Future<dynamic> put(String path, [Map<String, dynamic>? body]) async {
    try {
      final h = _headers;
      final r = await http
          .put(_uri(path), headers: h, body: jsonEncode(body ?? {}))
          .timeout(const Duration(seconds: 120));
      return _handle(r, h['X-Device-Token']);
    } on TimeoutException {
      throw ApiException('Zaman aşımı.', kind: ConnStatus.timeout);
    } on ApiException {
      rethrow;
    } catch (e) {
      throw ApiException('Erişilemiyor: $base', kind: ConnStatus.unreachable);
    }
  }

  /// Bağlantı testi: gecikme ölçer, durum sınıfı döndürür. İstisna fırlatmaz.
  Future<({ConnStatus status, int? latencyMs})> ping(String path) async {
    final sw = Stopwatch()..start();
    try {
      // ping yalnız herkese açık uçlar (/health) içindir; token gönderilmez.
      final r = await http.get(_uri(path)).timeout(timeout);
      sw.stop();
      if (r.statusCode >= 200 && r.statusCode < 300) {
        return (status: ConnStatus.connected, latencyMs: sw.elapsedMilliseconds);
      }
      if (r.statusCode == 401) return (status: ConnStatus.unauthorized, latencyMs: sw.elapsedMilliseconds);
      if (r.statusCode == 403) return (status: ConnStatus.unauthorized, latencyMs: sw.elapsedMilliseconds);
      return (status: ConnStatus.serverError, latencyMs: sw.elapsedMilliseconds);
    } on TimeoutException {
      return (status: ConnStatus.timeout, latencyMs: null);
    } catch (_) {
      return (status: ConnStatus.unreachable, latencyMs: null);
    }
  }

  dynamic _handle(http.Response r, String? sentToken) {
    if (r.statusCode >= 200 && r.statusCode < 300) {
      if (r.body.isEmpty) return null;
      return jsonDecode(utf8.decode(r.bodyBytes));
    }
    String detail = 'HTTP ${r.statusCode}';
    try {
      final d = jsonDecode(utf8.decode(r.bodyBytes));
      if (d is Map && d['detail'] != null) detail = d['detail'].toString();
    } catch (_) {}
    // Yalnız gönderdiğimiz ve hâlâ güncel olan token reddedildiyse eşleştirmeyi sil.
    // Diğer 401/403/5xx hataları token'a dokunmaz.
    if (r.statusCode == 401 &&
        detail == _revokedDetail &&
        sentToken != null &&
        sentToken == appConfig.deviceToken) {
      Cache.clear();
      unawaited(appConfig.clearPairing());
    }
    // 403 = cihaz eşleşmiş ama işlem yalnız Mac'ten yapılabilir; "eşleştir" durumu değildir.
    final kind = r.statusCode == 401 ? ConnStatus.unauthorized : ConnStatus.serverError;
    throw ApiException(detail, kind: kind, statusCode: r.statusCode);
  }
}
