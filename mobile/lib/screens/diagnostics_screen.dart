import 'package:flutter/material.dart';
import '../api/api_client.dart';
import '../config.dart';
import '../widgets/components.dart';

/// Connection Center 2.0 — istemci-taraflı önce teşhis (eşleştirme GEREKMEDEN çalışır),
/// sonra erişilebilir+eşleşmişse Mac'in tam diagnostics motorunu ekler. Jenerik
/// "erişim hatası" yerine gerçek durumu (yanlış IP, LAN kapalı, eşleştirme gerekli,
/// ulaşılamıyor) söyler.
class DiagnosticsScreen extends StatefulWidget {
  const DiagnosticsScreen({super.key});
  @override
  State<DiagnosticsScreen> createState() => _DiagnosticsScreenState();
}

class _Check {
  final String label, result, explanation, action, status;
  _Check(this.label, this.status, this.result, this.explanation, [this.action = '']);
}

class _DiagnosticsScreenState extends State<DiagnosticsScreen> {
  bool _loading = true;
  List<_Check> _checks = [];
  String _severity = 'warning';
  String _summary = '';
  String _action = '';
  List<dynamic> _backendChecks = [];

  @override
  void initState() {
    super.initState();
    _run();
  }

  Future<void> _run() async {
    setState(() => _loading = true);
    final checks = <_Check>[];
    final seoHost = Uri.tryParse(appConfig.seoBase)?.host ?? '';

    // 1) Yapılandırma: telefonda 127.0.0.1 Mac değildir
    final isLocalhost = seoHost == '127.0.0.1' || seoHost == 'localhost';
    checks.add(_Check(
      'Yapılandırma (Mac IP)',
      isLocalhost ? 'fail' : 'pass',
      isLocalhost ? 'Adres $seoHost' : 'Adres $seoHost',
      isLocalhost
          ? 'Telefonda 127.0.0.1 = telefonun kendisidir, Mac değil. Mac\'in LAN IP\'sini girmelisiniz.'
          : 'Mac IP adresi yapılandırılmış.',
      isLocalhost ? 'More › Bağlantı & Güvenlik → Mac IP adresini (örn. 192.168.1.176) girin.' : '',
    ));

    // 2) SEO ulaşılabilirlik (public /health — eşleştirme gerekmez)
    final seo = await ApiClient(appConfig.seoBase, timeout: const Duration(seconds: 5)).ping('/health');
    checks.add(_reach('SEO Analyzer (:8100)', seo.status, seo.latencyMs, seoHost));
    // 3) LACC ulaşılabilirlik
    final lacc = await ApiClient(appConfig.laccBase, timeout: const Duration(seconds: 5)).ping('/health');
    checks.add(_reach('Control Center (:8000)', lacc.status, lacc.latencyMs, seoHost));

    appConfig.setStatus(seo: seo.status, lacc: lacc.status, seoMs: seo.latencyMs, laccMs: lacc.latencyMs,
        connectedNow: seo.status == ConnStatus.connected || lacc.status == ConnStatus.connected);

    // 4) LAN modu + eşleştirme (public /net/status)
    bool reachable = seo.status == ConnStatus.connected;
    bool lanOn = false;
    int paired = 0;
    if (reachable) {
      try {
        final ns = await ApiClient(appConfig.seoBase, timeout: const Duration(seconds: 5)).get('/net/status', retries: 0);
        lanOn = ns['lan_mode'] == true;
        paired = (ns['paired_devices'] ?? 0) as int;
        checks.add(_Check('LAN modu', lanOn ? 'pass' : 'fail', lanOn ? 'açık' : 'kapalı',
            lanOn ? 'Servisler LAN\'a açık.' : 'Servisler yalnız 127.0.0.1\'de; telefon erişemez.',
            lanOn ? '' : 'Mac\'te ./run-lan.sh ile servisleri başlatın.'));
        checks.add(_Check('Cihaz eşleştirme', appConfig.paired ? 'pass' : 'warning',
            appConfig.paired ? 'bu cihaz eşleşmiş' : '$paired cihaz kayıtlı, bu cihaz eşleşmemiş',
            appConfig.paired ? 'Token mevcut.' : 'Korumalı veriler (dashboard) için eşleştirme gerekli.',
            appConfig.paired ? '' : 'Bağlantı & Güvenlik → Mac\'te kod üretip girin.'));
      } catch (_) {}
    }

    // 5) Eşleşmişse Mac\'in tam diagnostics motorunu çek
    _backendChecks = [];
    if (reachable && appConfig.paired) {
      try {
        final full = await ApiClient(appConfig.seoBase).get('/diagnostics', retries: 0);
        _backendChecks = (full['checks'] as List? ?? []);
      } catch (_) {}
    }

    // İstemci-taraflı teşhis (deterministik)
    _diagnose(isLocalhost, seo.status, lacc.status, lanOn, reachable);
    if (mounted) setState(() { _checks = checks; _loading = false; });
  }

  _Check _reach(String label, ConnStatus s, int? ms, String host) {
    switch (s) {
      case ConnStatus.connected:
        return _Check(label, 'pass', '${ms ?? '?'} ms', 'Servise ulaşıldı.');
      case ConnStatus.unauthorized:
        return _Check(label, 'warning', 'ulaşıldı (401)', 'Servise ulaşıldı ama cihaz doğrulanmadı.', 'Eşleştirin.');
      case ConnStatus.timeout:
        return _Check(label, 'fail', 'zaman aşımı', 'Mac yanıt vermedi. Ağ/izolasyon olabilir.',
            'Telefon ve Mac aynı Wi-Fi\'da mı? Yönlendirici istemci izolasyonu kapalı mı?');
      default:
        return _Check(label, 'fail', 'ulaşılamıyor', 'Mac\'teki servise bağlanılamadı.',
            host == '127.0.0.1' || host == 'localhost'
                ? 'Mac IP adresini girin (telefonda 127.0.0.1 çalışmaz).'
                : 'Mac\'te servis çalışıyor mu (./run-lan.sh) ve IP doğru mu ($host)?');
    }
  }

  void _diagnose(bool isLocalhost, ConnStatus seo, ConnStatus lacc, bool lanOn, bool reachable) {
    if (isLocalhost) {
      _severity = 'critical';
      _summary = 'Uygulama Mac yerine telefonun kendisine (127.0.0.1) bağlanmaya çalışıyor.';
      _action = 'More › Bağlantı & Güvenlik → Mac IP adresini girin: ${_guessIp()}';
    } else if (seo == ConnStatus.timeout || lacc == ConnStatus.timeout) {
      _severity = 'critical';
      _summary = 'Mac\'e bağlanırken zaman aşımı. Ağ erişimi engelleniyor olabilir.';
      _action = 'Aynı Wi-Fi? iOS "Yerel Ağ" izni verildi mi? Yönlendirici istemci izolasyonu?';
    } else if (!reachable) {
      _severity = 'critical';
      _summary = 'Mac\'teki SEO servisine ulaşılamıyor.';
      _action = 'Mac\'te ./run-lan.sh çalışıyor mu ve IP doğru mu? iOS "Yerel Ağ" iznini verin.';
    } else if (!lanOn) {
      _severity = 'critical';
      _summary = 'Servis çalışıyor ama LAN modu kapalı (yalnız 127.0.0.1).';
      _action = 'Mac\'te ./run-lan.sh ile başlatın.';
    } else if (!appConfig.paired) {
      _severity = 'warning';
      _summary = 'Mac\'e ulaşıldı. Korumalı veriler için cihaz eşleştirilmeli.';
      _action = 'Bağlantı & Güvenlik → Mac\'te kod üretip telefona girin.';
    } else {
      _severity = 'ok';
      _summary = 'Bağlantı sağlıklı: Mac\'e ulaşıldı, LAN açık, cihaz eşleşmiş.';
      _action = '';
    }
  }

  String _guessIp() {
    // Mac tarafı IP tahmini: diagnostics motoru çektiyse oradan
    for (final c in _backendChecks) {
      if (c['id'] == 'ipv4' && c['result'] != null) return c['result'].toString();
    }
    return 'örn. 192.168.1.x';
  }

  Color _sev(String s) => s == 'ok' ? accent : (s == 'critical' ? Colors.redAccent : Colors.orangeAccent);
  IconData _icon(String s) => s == 'pass' ? Icons.check_circle : s == 'fail' ? Icons.cancel
      : s == 'warning' ? Icons.warning_amber : Icons.help_outline;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Bağlantı Tanılaması'), actions: [
        IconButton(onPressed: _loading ? null : _run, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading
          ? const LoadingView()
          : RefreshIndicator(onRefresh: _run, child: ListView(padding: const EdgeInsets.all(16), children: [
              Card(
                color: _sev(_severity).withValues(alpha: 0.12),
                child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [
                    Icon(_severity == 'ok' ? Icons.verified : Icons.priority_high, color: _sev(_severity), size: 20),
                    const SizedBox(width: 8),
                    Expanded(child: Text(_summary, style: TextStyle(fontWeight: FontWeight.bold, color: _sev(_severity)))),
                  ]),
                  if (_action.isNotEmpty) ...[const SizedBox(height: 8), Text('→ $_action', style: const TextStyle(fontSize: 13))],
                ])),
              ),
              const SizedBox(height: 12),
              for (final c in _checks) _tile(c),
              if (_backendChecks.isNotEmpty) ...[
                const Padding(padding: EdgeInsets.fromLTRB(4, 12, 4, 6), child: Text('Mac sistem kontrolleri', style: TextStyle(fontWeight: FontWeight.bold))),
                for (final c in _backendChecks) _backendTile(Map<String, dynamic>.from(c)),
              ],
            ])),
    );
  }

  Widget _tile(_Check c) => Card(child: ExpansionTile(
        leading: Icon(_icon(c.status), color: statusColor(c.status == 'pass' ? 'ok' : c.status == 'fail' ? 'error' : c.status), size: 20),
        title: Text(c.label, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
        subtitle: Text(c.result, style: const TextStyle(fontSize: 12, color: Colors.white54)),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        children: [
          Align(alignment: Alignment.centerLeft, child: Text(c.explanation, style: const TextStyle(fontSize: 12.5))),
          if (c.action.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8),
              child: Align(alignment: Alignment.centerLeft, child: Text('→ ${c.action}', style: const TextStyle(fontSize: 12.5, color: accent)))),
        ],
      ));

  Widget _backendTile(Map<String, dynamic> c) {
    final st = c['status']?.toString() ?? 'unknown';
    return Card(child: ListTile(
      dense: true,
      leading: Icon(_icon(st), color: statusColor(st == 'pass' ? 'ok' : st == 'fail' ? 'error' : st), size: 18),
      title: Text(c['id']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
      subtitle: Text(c['result']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: Colors.white54)),
    ));
  }
}
