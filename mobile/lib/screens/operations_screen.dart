import 'package:flutter/material.dart';
import '../api/services.dart';
import '../config.dart';
import '../widgets/components.dart';
import 'workflow_screen.dart' show WorkflowsTab, AuditTab;
import 'review_screen.dart';
import 'notifications_screen.dart';
import 'agents_screen.dart';
import 'diagnostics_screen.dart';
import 'incidents_screen.dart';
import 'actions_screen.dart';
import 'operations_actions.dart';

/// Operations hub — tam ekran modüllere yönlendirir (nested app-bar çakışması yok).
class OperationsScreen extends StatelessWidget {
  final void Function(String section)? onNavigate;
  const OperationsScreen({super.key, this.onNavigate});

  void _push(BuildContext c, Widget w) => Navigator.push(c, MaterialPageRoute(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Operations')),
      body: ListView(padding: const EdgeInsets.all(12), children: [
        _tile(context, Icons.swipe_right_alt_outlined, 'Öneri → Aksiyon', 'Recommendation → karar → güvenli aksiyon önizlemesi (preview_only)', () => _push(context, const RecommendationActionsScreen())),
        _tile(context, Icons.bolt, 'Action Center', 'AI önerileri → onay → yürütme → doğrulama', () => _push(context, const ActionsScreen())),
        _tile(context, Icons.account_tree_outlined, 'Workflow Center', 'İş akışlarını yönet', () => _push(context, const _Wrap('Workflow Center', WorkflowsTab()))),
        _tile(context, Icons.fact_check_outlined, 'Onay Merkezi', 'Bekleyen onayları ver', () => _push(context, const ReviewScreen())),
        _tile(context, Icons.notifications_outlined, 'Bildirimler', 'Sistem event\'leri', () => _push(context, NotificationsScreen(onNavigate: onNavigate))),
        _tile(context, Icons.smart_toy_outlined, 'Agent Control Center', 'AI ajanlarını çalıştır', () => _push(context, const AgentsScreen())),
        _tile(context, Icons.troubleshoot, 'Bağlantı Tanılaması', 'Sorun teşhisi + önerilen aksiyon', () => _push(context, const DiagnosticsScreen())),
        _tile(context, Icons.health_and_safety_outlined, 'Sağlık & Yedek', 'Servis sağlığı, yedek, tanılama', () => _push(context, const OperationsHealthPage())),
        _tile(context, Icons.history, 'Olay Geçmişi', 'Arıza/incident kayıtları', () => _push(context, const IncidentsScreen())),
        _tile(context, Icons.receipt_long_outlined, 'Denetim İzi', 'Audit log', () => _push(context, const _Wrap('Denetim İzi', AuditTab()))),
      ]),
    );
  }

  Widget _tile(BuildContext c, IconData i, String t, String s, VoidCallback onTap) => Card(
        child: ListTile(
          leading: Icon(i, color: accent),
          title: Text(t, style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(s, style: const TextStyle(fontSize: 12, color: Colors.white54)),
          trailing: const Icon(Icons.chevron_right),
          onTap: onTap,
        ),
      );
}

/// Basit tam-ekran sarmalayıcı (body-only tab widget'ları için).
class _Wrap extends StatelessWidget {
  final String title;
  final Widget child;
  const _Wrap(this.title, this.child);
  @override
  Widget build(BuildContext context) =>
      Scaffold(appBar: AppBar(title: Text(title)), body: child);
}

/// Sağlık & Yedek & Tanılama — gerçek ölçümler + bağlantı tanılaması.
class OperationsHealthPage extends StatefulWidget {
  const OperationsHealthPage({super.key});
  @override
  State<OperationsHealthPage> createState() => _OperationsHealthPageState();
}

class _OperationsHealthPageState extends State<OperationsHealthPage> {
  Map<String, dynamic>? _eco;
  List<dynamic> _backups = [];
  bool _loading = true;
  bool _diag = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final eco = await seoApi.ecosystem();
      final bk = await seoApi.backups();
      if (mounted) {
        setState(() {
          _eco = Map<String, dynamic>.from(eco);
          _backups = (bk is Map ? bk['backups'] : bk) as List? ?? [];
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _runDiagnostics() async {
    setState(() => _diag = true);
    await netApi.testAll();
    if (mounted) setState(() => _diag = false);
  }

  Future<void> _backup() async {
    final ok = await confirmAction(context, title: 'Yedek al', message: 'Her iki veritabanının bütünlük kontrollü yedeği alınacak.');
    if (!ok) return;
    try {
      await seoApi.backupCreate();
      _load();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Yedek alındı.')));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = _eco?['monitoring'];
    final lastBk = _backups.isNotEmpty ? _backups.first : null;
    return Scaffold(
      appBar: AppBar(title: const Text('Sağlık & Yedek'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
      body: _loading
          ? const LoadingView()
          : RefreshIndicator(
              onRefresh: _load,
              child: AnimatedBuilder(
                animation: appConfig,
                builder: (context, _) => ListView(padding: const EdgeInsets.all(16), children: [
                  SectionCard('Servisler', [
                    _row('SEO Analyzer', 'aktif', true),
                    _row('Control Center', m?['lacc_service']?['up'] == true ? 'aktif' : 'kapalı', m?['lacc_service']?['up'] == true),
                    _row('Ollama', m?['ollama']?['up'] == true ? (m['ollama']['version']?.toString() ?? 'aktif') : 'kapalı', m?['ollama']?['up'] == true),
                    _row('Aktif crawl', '${m?['active_crawls'] ?? 0}', true),
                  ]),
                  const SizedBox(height: 12),
                  SectionCard('Bağlantı Tanılaması', [
                    _row('SEO durumu', connLabel(appConfig.seoStatus), appConfig.seoStatus == ConnStatus.connected),
                    _row('LACC durumu', connLabel(appConfig.laccStatus), appConfig.laccStatus == ConnStatus.connected),
                    if (appConfig.seoLatencyMs != null) _row('SEO gecikme', '${appConfig.seoLatencyMs} ms', true),
                    if (appConfig.laccLatencyMs != null) _row('LACC gecikme', '${appConfig.laccLatencyMs} ms', true),
                    if (appConfig.lastError != null) _row('Son hata', appConfig.lastError!, false),
                    const SizedBox(height: 8),
                    FilledButton.icon(onPressed: _diag ? null : _runDiagnostics,
                        icon: _diag ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.network_check),
                        label: const Text('Bağlantı testi çalıştır')),
                  ]),
                  const SizedBox(height: 12),
                  SectionCard('Yedekleme', [
                    _row('Son yedek', lastBk != null ? '${timeAgo(lastBk['created_at'])} önce' : 'yok', lastBk != null),
                    _row('Durum', lastBk?['status']?.toString() ?? '—', lastBk?['status'] == 'ok'),
                    _row('Toplam yedek', '${_backups.length}', true),
                    const SizedBox(height: 8),
                    FilledButton.icon(onPressed: _backup, icon: const Icon(Icons.backup_outlined), label: const Text('Şimdi yedekle')),
                    const Padding(padding: EdgeInsets.only(top: 8),
                        child: Text('Geri yükleme yalnız masaüstü arayüzünden, güçlü onayla yapılır (mobilde yanlışlıkla tetiklenmez).',
                            style: TextStyle(fontSize: 11, color: Colors.white38))),
                  ]),
                ]),
              ),
            ),
    );
  }

  Widget _row(String k, String v, bool ok) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 5),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          Text(k, style: const TextStyle(color: Colors.white70)),
          Flexible(child: Text(v, textAlign: TextAlign.right, style: TextStyle(color: ok ? accent : Colors.redAccent, fontWeight: FontWeight.w500))),
        ]),
      );
}
