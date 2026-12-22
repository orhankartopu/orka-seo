import 'package:flutter/material.dart';
import '../config.dart';
import '../api/services.dart';
import 'diagnostics_screen.dart';

const _accent = Color(0xFF2DD4A7);

/// Bağlantı & Güvenlik Merkezi (Phase 9): Mac bağlantısı, cihaz eşleştirme,
/// bağlantı testi, güvenlik durumu, cihaz yönetimi.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});
  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _ip = TextEditingController();
  final _code = TextEditingController();
  final _name = TextEditingController(text: 'iPhone');
  bool _busy = false;
  Map<String, dynamic>? _seoNet;

  @override
  void initState() {
    super.initState();
    final host = Uri.tryParse(appConfig.seoBase)?.host ?? '';
    if (host.isNotEmpty && host != '127.0.0.1') _ip.text = host;
    _refreshNet();
  }

  Future<void> _refreshNet() async {
    try {
      final s = await netApi.seoStatus();
      if (mounted) setState(() => _seoNet = Map<String, dynamic>.from(s));
    } catch (_) {
      if (mounted) setState(() => _seoNet = null);
    }
  }

  Future<void> _saveHost() async {
    final ip = _ip.text.trim();
    if (ip.isEmpty) return;
    if (!await appConfig.setHost(ip)) {
      _snack('Yalnız yerel ağ adresi girin (ör. 192.168.1.20 veya mac.local).');
      return;
    }
    await _test();
    await _refreshNet();
  }

  Future<void> _test() async {
    setState(() => _busy = true);
    try {
      await netApi.testAll();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pair() async {
    final code = _code.text.trim();
    if (code.isEmpty) {
      _snack('Mac\'te üretilen eşleştirme kodunu girin.');
      return;
    }
    setState(() => _busy = true);
    try {
      final r = await netApi.pair(code, _name.text.trim());
      await appConfig.setPairing(r['token'], r['device_id'] ?? '', r['name'] ?? _name.text.trim());
      _code.clear();
      await _test();
      _snack('Eşleştirildi ✓');
    } catch (e) {
      _snack('Eşleştirme başarısız: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _unpair() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('Bağlantıyı kes'),
        content: const Text('Cihaz token\'ı bu telefondan silinecek. Mac tarafında da iptal etmek için cihazı "Kaldır" ile kaldırın.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Vazgeç')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Kes')),
        ],
      ),
    );
    if (ok != true) return;
    final id = appConfig.deviceId;
    var revoked = false;
    try {
      if (id != null && id.isNotEmpty) {
        await netApi.revoke(id);
        revoked = true;
      }
    } catch (_) {}
    await appConfig.clearPairing();
    Cache.clear();
    _snack(revoked
        ? 'Bağlantı kesildi.'
        : 'Token bu telefondan silindi, ancak Mac\'te iptal edilemedi. Mac\'ten cihazı kaldırın.');
    if (mounted) setState(() {});
  }

  void _snack(String m) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: appConfig,
      builder: (context, _) {
        final lanMode = _seoNet?['lan_mode'] == true;
        return Scaffold(
          appBar: AppBar(title: const Text('Bağlantı & Güvenlik'), actions: [
            IconButton(onPressed: _busy ? null : () { _test(); _refreshNet(); }, icon: const Icon(Icons.refresh)),
          ]),
          body: ListView(padding: const EdgeInsets.all(16), children: [
            _statusCard(),
            const SizedBox(height: 10),
            FilledButton.icon(
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const DiagnosticsScreen())),
              icon: const Icon(Icons.troubleshoot),
              label: const Text('Tam tanılama çalıştır'),
            ),
            const SizedBox(height: 14),
            _section('Mac Bağlantısı', [
              const Text('MacBook\'un LAN IP adresi (örn. 192.168.1.176). SEO :8100, LACC :8000 olarak türetilir.',
                  style: TextStyle(fontSize: 12, color: Colors.white54)),
              const SizedBox(height: 10),
              TextField(controller: _ip, keyboardType: TextInputType.url,
                  decoration: const InputDecoration(labelText: 'Mac IP adresi', border: OutlineInputBorder(), prefixText: 'http://')),
              const SizedBox(height: 8),
              Text('SEO: ${appConfig.seoBase}\nLACC: ${appConfig.laccBase}',
                  style: const TextStyle(fontSize: 11, color: Colors.white38)),
              const SizedBox(height: 10),
              Row(children: [
                Expanded(child: FilledButton.icon(onPressed: _busy ? null : _saveHost, icon: const Icon(Icons.save), label: const Text('Kaydet & Test'))),
                const SizedBox(width: 10),
                OutlinedButton(onPressed: _busy ? null : _test, child: const Text('Test')),
              ]),
            ]),
            const SizedBox(height: 14),
            _pairingCard(lanMode),
            const SizedBox(height: 14),
            _section('Güvenlik', [
              _kv('LAN modu (Mac)', lanMode ? 'Açık' : (_seoNet == null ? 'Bilinmiyor' : 'Kapalı (yalnız 127.0.0.1)'),
                  lanMode ? _accent : Colors.white54),
              _kv('Bağlı servis bind', _seoNet?['bind_host']?.toString() ?? '—', Colors.white70),
              _kv('Eşleşmiş cihaz', appConfig.paired ? (appConfig.deviceName ?? 'iPhone') : 'yok', appConfig.paired ? _accent : Colors.white54),
              _kv('Token', appConfig.paired ? 'Keychain\'de saklı' : 'yok', Colors.white70),
              const SizedBox(height: 6),
              const Text('LAN erişimi Mac\'te açıkça etkinleştirilmeden servisler internete/LAN\'a açılmaz. '
                  'Token iOS Keychain\'de tutulur, düz metin gösterilmez. İnternete port açılmaz.',
                  style: TextStyle(fontSize: 11, color: Colors.white38)),
            ]),
            const SizedBox(height: 14),
            const Card(
              child: Padding(
                padding: EdgeInsets.all(14),
                child: Text('Tüm AI işlemleri yereldeki Ollama ile çalışır. Dış/ücretli AI API yoktur. '
                    'Onay gerektiren işlemler (görev onayı, içerik yayını) açıkça gösterilir ve otomatik yapılmaz.',
                    style: TextStyle(fontSize: 12, color: Colors.white54)),
              ),
            ),
          ]),
        );
      },
    );
  }

  Widget _statusCard() {
    Widget badge(String label, ConnStatus s, int? ms) {
      final ok = s == ConnStatus.connected;
      final color = ok ? _accent : (s == ConnStatus.unauthorized ? Colors.orangeAccent : Colors.redAccent);
      return Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: const TextStyle(fontSize: 12, color: Colors.white54)),
          const SizedBox(height: 4),
          Row(children: [
            Icon(Icons.circle, size: 10, color: color),
            const SizedBox(width: 6),
            Text(connLabel(s), style: TextStyle(color: color, fontWeight: FontWeight.w600)),
          ]),
          if (ms != null) Text('$ms ms', style: const TextStyle(fontSize: 11, color: Colors.white38)),
        ]),
      );
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Bağlantı Durumu', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 10),
          Row(children: [
            badge('SEO Analyzer', appConfig.seoStatus, appConfig.seoLatencyMs),
            badge('Control Center', appConfig.laccStatus, appConfig.laccLatencyMs),
          ]),
          if (appConfig.lastConnected != null)
            Padding(padding: const EdgeInsets.only(top: 8),
                child: Text('Son bağlantı: ${_ago(appConfig.lastConnected!)}', style: const TextStyle(fontSize: 11, color: Colors.white38))),
          if (appConfig.lastError != null)
            Padding(padding: const EdgeInsets.only(top: 4),
                child: Text('⚠ ${appConfig.lastError}', style: const TextStyle(fontSize: 11, color: Colors.orangeAccent))),
        ]),
      ),
    );
  }

  Widget _pairingCard(bool lanMode) {
    if (appConfig.paired) {
      return _section('Cihaz Eşleştirme', [
        Row(children: [
          const Icon(Icons.verified_user, color: _accent, size: 18),
          const SizedBox(width: 8),
          Expanded(child: Text('Eşleşmiş: ${appConfig.deviceName ?? 'iPhone'}', style: const TextStyle(color: _accent))),
        ]),
        const SizedBox(height: 10),
        OutlinedButton.icon(
          style: OutlinedButton.styleFrom(foregroundColor: Colors.redAccent),
          onPressed: _busy ? null : _unpair, icon: const Icon(Icons.link_off), label: const Text('Bağlantıyı kes / cihazı kaldır')),
      ]);
    }
    return _section('Cihaz Eşleştirme', [
      Text(lanMode
          ? 'Mac\'te ⚠ run-lan.sh ile LAN modu açık. Mac\'in web arayüzünden (Settings) bir eşleştirme kodu üretin ve aşağıya girin.'
          : 'Mac\'te LAN modu kapalı görünüyor. Önce Mac\'te ./run-lan.sh ile LAN modunu açın, sonra eşleştirme kodu üretin.',
          style: const TextStyle(fontSize: 12, color: Colors.white54)),
      const SizedBox(height: 10),
      TextField(controller: _name, decoration: const InputDecoration(labelText: 'Cihaz adı', border: OutlineInputBorder())),
      const SizedBox(height: 10),
      TextField(controller: _code, keyboardType: TextInputType.number,
          decoration: const InputDecoration(labelText: 'Eşleştirme kodu (6 hane)', border: OutlineInputBorder())),
      const SizedBox(height: 10),
      FilledButton.icon(onPressed: _busy ? null : _pair, icon: const Icon(Icons.phonelink_ring), label: const Text('Eşleştir')),
    ]);
  }

  Widget _kv(String k, String v, Color c) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          Text(k, style: const TextStyle(color: Colors.white70)),
          Flexible(child: Text(v, textAlign: TextAlign.right, style: TextStyle(color: c, fontWeight: FontWeight.w500))),
        ]),
      );

  Widget _section(String title, List<Widget> children) => Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            ...children,
          ]),
        ),
      );

  String _ago(DateTime t) {
    final d = DateTime.now().difference(t);
    if (d.inMinutes < 1) return 'az önce';
    if (d.inMinutes < 60) return '${d.inMinutes} dk önce';
    if (d.inHours < 24) return '${d.inHours} sa önce';
    return '${d.inDays} gün önce';
  }
}
