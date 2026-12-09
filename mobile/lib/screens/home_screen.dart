import 'package:flutter/material.dart';
import '../api/services.dart';
import '../api/api_client.dart';
import '../config.dart';
import '../widgets/components.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import 'oracle_screen.dart';

/// Command Center 2.0 — gerçek backend'den tek çağrıyla (/mobile/command) toplanan
/// sistem durumu + bugünün operasyonu + öncelikler + hızlı aksiyonlar.
class HomeScreen extends StatefulWidget {
  final void Function(String section) onNavigate;
  const HomeScreen({super.key, required this.onNavigate});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true;
  bool _fromCache = false;
  DateTime? _cachedAt;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final d = await seoApi.command();
      Cache.put('command', d);
      if (mounted) {
        setState(() {
          _data = Map<String, dynamic>.from(d);
          _fromCache = false;
          _error = null;
          _loading = false;
        });
        appConfig.setStatus(seo: ConnStatus.connected, connectedNow: true);
      }
    } catch (e) {
      final cached = Cache.get('command');
      if (mounted) {
        setState(() {
          if (cached != null) {
            _data = Map<String, dynamic>.from(cached.$1);
            _fromCache = true;
            _cachedAt = cached.$2;
          }
          _error = e is ApiException ? e.message : '$e';
          _loading = false;
        });
        appConfig.setStatus(seo: e is ApiException ? e.kind : ConnStatus.unreachable, error: _error);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Genel Bakış'),
        actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _body(),
      ),
    );
  }

  Widget _body() {
    if (_loading && _data == null) return ListView(children: const [SizedBox(height: 200), LoadingView()]);
    if (_data == null) {
      return ListView(children: [const SizedBox(height: 140), ErrorView(_error ?? 'Bağlantı yok', _load)]);
    }
    final sys = _data!['system'] ?? {};
    final today = _data!['today'] ?? {};
    final priorities = (_data!['priorities'] as List? ?? []);
    final activityList = (_data!['recent_activity'] as List? ?? []);
    final lacc = sys['lacc_service'] ?? {};
    final ollama = sys['ollama'] ?? {};
    final lastBackup = sys['last_backup'];
    final online = sys['seo_service']?['up'] == true;

    return ListView(padding: const EdgeInsets.all(16), children: [
      // Premium karşılama başlığı
      Row(children: [
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Merhaba', style: TextStyle(fontSize: 13, color: OracleColors.textDim)),
          const SizedBox(height: 2),
          Text(online ? 'Oracle sistemin hazır.' : 'Sisteme ulaşılamıyor.',
              style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: OracleColors.text, letterSpacing: -0.4)),
        ])),
        OracleAiActivity(state: online ? 'idle' : 'error', label: online ? 'Çevrimiçi' : 'Çevrimdışı', size: 38),
      ]),
      const SizedBox(height: 16),
      if (_fromCache)
        Container(
          margin: const EdgeInsets.only(bottom: 12),
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(color: Colors.orange.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(8)),
          child: Row(children: [
            const Icon(Icons.cloud_off, size: 16, color: Colors.orangeAccent),
            const SizedBox(width: 8),
            Expanded(child: Text('Çevrimdışı — önbellekteki veri (son güncelleme: ${timeAgo(_cachedAt?.toIso8601String())} önce)',
                style: const TextStyle(fontSize: 12, color: Colors.orangeAccent))),
          ]),
        ),
      // Project Oracle — intelligence katmanı girişi (premium gradyan)
      OracleGlassCard(
        gradient: OracleColors.purpleGradient,
        borderColor: Colors.transparent,
        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const OracleScreen())),
        child: const Row(children: [
          Icon(Icons.auto_awesome, color: Colors.white),
          SizedBox(width: 12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Project Oracle', style: TextStyle(fontWeight: FontWeight.w800, color: Colors.white, fontSize: 15)),
            SizedBox(height: 2),
            Text('Zekâ merkezi · brief · en iyi hamle · deneyimler', style: TextStyle(fontSize: 12, color: Colors.white70)),
          ])),
          Icon(Icons.chevron_right, color: Colors.white70),
        ]),
      ),
      const SizedBox(height: 12),
      // Sistem durumu
      SectionCard('Sistem Durumu', [
        _statusRow('SEO Analyzer', (sys['seo_service']?['up'] == true), sys['seo_service']?['label']?.toString()),
        _statusRow('Control Center', lacc['up'] == true, lacc['up'] == true ? 'aktif' : 'kapalı'),
        _statusRow('Ollama', ollama['up'] == true, ollama['up'] == true ? (sys['active_model']?.toString() ?? '') : 'kapalı'),
      ], trailing: StatusBadge(connLabel(appConfig.seoStatus), kind: appConfig.seoStatus == ConnStatus.connected ? 'ok' : 'warning')),
      const SizedBox(height: 12),
      // Hızlı durum metrikleri (animasyonlu, gerçek değerler)
      GridView.count(
        crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.1, mainAxisSpacing: 10, crossAxisSpacing: 10,
        children: [
          OracleMetricCard('Aktif iş akışı', sys['active_workflows'] as num?, icon: Icons.account_tree_outlined, onTap: () => widget.onNavigate('workflows')),
          OracleMetricCard('Onay bekleyen', sys['pending_approvals'] as num?, icon: Icons.fact_check_outlined,
              accentColor: (sys['pending_approvals'] ?? 0) > 0 ? OracleColors.orange : OracleColors.purple, onTap: () => widget.onNavigate('approvals')),
          OracleMetricCard('Okunmamış bildirim', sys['notifications_unread'] as num?, icon: Icons.notifications_outlined, onTap: () => widget.onNavigate('notifications')),
          OracleMetricCard('Aktif tarama', sys['active_crawls'] as num?, icon: Icons.travel_explore, accentColor: OracleColors.cyan),
        ],
      ),
      const SizedBox(height: 12),
      // Öncelikler
      if (priorities.isNotEmpty)
        SectionCard('Öncelikler', [
          for (final p in priorities)
            ListTile(
              dense: true, contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.priority_high, size: 18, color: statusColor(p['level'])),
              title: Text(p['text']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
              trailing: const Icon(Icons.chevron_right, size: 18),
              onTap: () => widget.onNavigate(p['deep_link']?.toString() ?? 'operations'),
            ),
        ]),
      if (priorities.isNotEmpty) const SizedBox(height: 12),
      // Bugünün operasyonu
      SectionCard("Bugünün Operasyonu", [
        _kv('Tamamlanan görev (bugün)', '${today['completed_today'] ?? 0}'),
        _kv('Bekleyen / çalışan', '${today['pending_tasks'] ?? 0} / ${today['running_tasks'] ?? 0}'),
        _kv('Başarısız görev', '${today['failed_tasks'] ?? 0}'),
        _kv('Agent çalışması', '${today['agent_executions'] ?? 0}'),
        _kv('Aktif deney', '${today['active_experiments'] ?? 0}'),
        _kv('Son yedek', lastBackup != null ? '${timeAgo(lastBackup['created_at'])} önce (${lastBackup['status']})' : 'yok'),
      ]),
      const SizedBox(height: 12),
      // Hızlı aksiyonlar
      SectionCard('Hızlı Aksiyonlar', [
        Wrap(spacing: 8, runSpacing: 8, children: [
          ActionChipButton(Icons.smart_toy_outlined, 'AI Sohbet', () => widget.onNavigate('ai')),
          ActionChipButton(Icons.bolt, 'Agent çalıştır', () => widget.onNavigate('agents')),
          ActionChipButton(Icons.account_tree_outlined, 'Workflow', () => widget.onNavigate('workflows')),
          ActionChipButton(Icons.fact_check_outlined, 'Onaylar', () => widget.onNavigate('approvals')),
          ActionChipButton(Icons.trending_up, 'Growth', () => widget.onNavigate('growth')),
          ActionChipButton(Icons.backup_outlined, 'Yedek al', _backupNow),
        ]),
      ]),
      const SizedBox(height: 12),
      // Son aktivite
      SectionCard('Son Aktivite', [
        if (activityList.isEmpty) const Text('Henüz aktivite yok.', style: TextStyle(color: Colors.white38, fontSize: 12)),
        for (final a in activityList.take(10))
          ListTile(
            dense: true, contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.circle, size: 7, color: accent),
            title: Text(a['title']?.toString() ?? a['event_type']?.toString() ?? '', style: const TextStyle(fontSize: 12.5), maxLines: 1, overflow: TextOverflow.ellipsis),
            trailing: Text(timeAgo(a['created_at']?.toString()), style: const TextStyle(fontSize: 11, color: Colors.white38)),
          ),
      ]),
    ]);
  }

  Future<void> _backupNow() async {
    final ok = await confirmAction(context, title: 'Yedek al', message: 'Her iki veritabanının yedeği alınacak (bütünlük kontrollü).');
    if (!ok) return;
    try {
      final r = await seoApi.backupCreate();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Yedek: ${r['status']}')));
      _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  Widget _statusRow(String name, bool up, String? detail) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 5),
        child: Row(children: [
          Icon(Icons.circle, size: 10, color: up ? accent : Colors.redAccent),
          const SizedBox(width: 8),
          Text(name, style: const TextStyle(fontWeight: FontWeight.w500)),
          const Spacer(),
          Text(detail ?? (up ? 'aktif' : 'kapalı'), style: TextStyle(fontSize: 12, color: up ? Colors.white54 : Colors.redAccent)),
        ]),
      );

  Widget _kv(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          Text(k, style: const TextStyle(color: Colors.white70, fontSize: 13)),
          Text(v, style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 13)),
        ]),
      );
}
