import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';

/// ORACLE ONE — Proactive Command Center. GERÇEK backend verisi (mock yok).
/// Oracle'ın kendi gündemi: zamanlanmış görevler, olaylar, önem-öncelikli içgörüler, bildirim politikası.
/// Yalnız read-only/güvenli görevler; execution BLOCKED; canlı SEO/WP mutasyonu YOK.
class ProactiveCommandCenter extends StatelessWidget {
  const ProactiveCommandCenter({super.key});
  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 3,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Proaktif Komuta Merkezi'),
          bottom: const TabBar(isScrollable: true, tabs: [
            Tab(text: 'Bugünkü Zekâ'),
            Tab(text: 'Zamanlanmış'),
            Tab(text: 'Bildirim'),
          ]),
        ),
        body: const TabBarView(children: [_TodayTab(), _ScheduledTab(), _NotifTab()]),
      ),
    );
  }
}

const _prioColor = {
  'CRITICAL': OracleColors.red, 'HIGH': OracleColors.orange,
  'NORMAL': OracleColors.cyan, 'LOW': OracleColors.textMuted,
};

// ============================================================ TODAY
class _TodayTab extends StatefulWidget {
  const _TodayTab();
  @override
  State<_TodayTab> createState() => _TodayTabState();
}

class _TodayTabState extends State<_TodayTab> {
  List<dynamic> _insights = [];
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final r = await seoApi.proactiveInsights();
      setState(() { _insights = (r is Map && r['insights'] is List) ? r['insights'] : []; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _scanAndDeliver() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await seoApi.proactiveScan();
      final d = await seoApi.notifDeliver();
      await _load();
      if (mounted && d is Map) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text('Tarama + bildirim: gönderildi ${d['sent']}, özet ${d['digest']}, saklandı ${d['stored_only']}')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally { if (mounted) setState(() => _busy = false); }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const LoadingView();
    if (_error != null) return ErrorView('Yüklenemedi: $_error', _load);
    final byPrio = <String, List<dynamic>>{};
    for (final i in _insights) {
      final p = (i as Map)['priority']?.toString() ?? 'NORMAL';
      byPrio.putIfAbsent(p, () => []).add(i);
    }
    final crit = [...?byPrio['CRITICAL'], ...?byPrio['HIGH']];
    return RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
      Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Bugünkü Zekâ', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
        const SizedBox(height: 10),
        Row(children: [
          Expanded(child: MetricCard('Açık gündem', '${_insights.length}', valueColor: OracleColors.text)),
          Expanded(child: MetricCard('Kritik/Yüksek', '${crit.length}', valueColor: OracleColors.orange)),
        ]),
        const SizedBox(height: 10),
        SizedBox(width: double.infinity, child: FilledButton.icon(
          onPressed: _busy ? null : _scanAndDeliver,
          icon: _busy ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.radar),
          label: const Text('Tara + Bildirimleri uygula'))),
      ]))),
      if (crit.isNotEmpty) SectionCard('Kritik İçgörüler (${crit.length})', crit.map((i) => _insightRow(i as Map)).toList()),
      SectionCard('Tüm Gündem (${_insights.length})', _insights.isEmpty
          ? [const EmptyState('Gündem yok', subtitle: '"Tara" ile Oracle önemli olayları keşfetsin.', icon: Icons.radar)]
          : _insights.map((i) => _insightRow(i as Map)).toList()),
    ]));
  }

  Widget _insightRow(Map i) {
    final prio = i['priority']?.toString() ?? 'NORMAL';
    final c = _prioColor[prio] ?? OracleColors.textMuted;
    final imp = (i['importance'] as num?)?.toDouble() ?? 0;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 4), padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(color: OracleColors.surface, borderRadius: BorderRadius.circular(10),
          border: Border.all(color: OracleColors.border)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Container(padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
            decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(6)),
            child: Text(prio, style: TextStyle(fontSize: 9, color: c, fontWeight: FontWeight.w700))),
          const SizedBox(width: 8),
          Expanded(child: Text(i['title']?.toString() ?? '—', style: const TextStyle(fontWeight: FontWeight.w600))),
          Text('${(imp * 100).round()}%', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
        ]),
        const SizedBox(height: 4),
        Text('Görüşüm: ${i['oracle_opinion'] ?? '—'}', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
        Text('Kararın: ${i['decision_requested'] ?? '—'}', style: const TextStyle(fontSize: 11, color: OracleColors.cyan)),
        Row(children: [
          TextButton(onPressed: () => _discuss(i['id'].toString()), child: const Text('Tartış')),
          TextButton(onPressed: () => _dismiss(i['id'].toString()),
              child: const Text('Reddet', style: TextStyle(color: OracleColors.textMuted))),
        ]),
      ]),
    );
  }

  Future<void> _discuss(String id) async {
    try { await seoApi.proactiveDiscuss(id); await _load();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Konuşma açıldı (Stratejik Karar Merkezi > Oracle Konuşma).')));
    } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }

  Future<void> _dismiss(String id) async {
    try { await seoApi.proactiveDismiss(id); await _load(); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }
}

// ============================================================ SCHEDULED
class _ScheduledTab extends StatefulWidget {
  const _ScheduledTab();
  @override
  State<_ScheduledTab> createState() => _ScheduledTabState();
}

class _ScheduledTabState extends State<_ScheduledTab> {
  List<dynamic> _jobs = [];
  Map? _health;
  List<dynamic> _runs = [];
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final res = await Future.wait([
        seoApi.schedulerJobs().catchError((_) => <String, dynamic>{}),
        seoApi.schedulerHealth().catchError((_) => <String, dynamic>{}),
        seoApi.schedulerRuns().catchError((_) => <String, dynamic>{}),
      ]);
      setState(() {
        _jobs = (res[0] is Map && res[0]['jobs'] is List) ? res[0]['jobs'] : [];
        _health = res[1] is Map ? res[1] as Map : {};
        _runs = (res[2] is Map && res[2]['runs'] is List) ? res[2]['runs'] : [];
        _loading = false;
      });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _tick() async {
    if (_busy) return;
    setState(() => _busy = true);
    try { final r = await seoApi.schedulerTick(); await _load();
      if (mounted && r is Map) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Çalıştırıldı: ${r['ran']} iş')));
    } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
    finally { if (mounted) setState(() => _busy = false); }
  }

  Future<void> _run(String jobType) async {
    try { final r = await seoApi.schedulerRun(jobType); await _load();
      if (mounted && r is Map) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$jobType: ${r['status']}')));
    } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const LoadingView();
    if (_error != null) return ErrorView('Yüklenemedi: $_error', _load);
    final h = _health ?? {};
    return RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
      Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Scheduler Sağlığı', style: TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 10),
        Row(children: [
          Expanded(child: MetricCard('İş', '${_jobs.length}')),
          Expanded(child: MetricCard('Çalışma', '${h['total_runs'] ?? 0}', valueColor: OracleColors.cyan)),
          Expanded(child: MetricCard('Hata', '${h['failed_runs'] ?? 0}',
              valueColor: (h['failed_runs'] ?? 0) == 0 ? OracleColors.green : OracleColors.orange)),
        ]),
        if ((h['open_circuits'] is List) && (h['open_circuits'] as List).isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 8),
              child: Text('Açık devreler: ${(h['open_circuits'] as List).join(", ")}',
                  style: const TextStyle(fontSize: 12, color: OracleColors.red))),
        const SizedBox(height: 8),
        SizedBox(width: double.infinity, child: FilledButton.icon(
          onPressed: _busy ? null : _tick,
          icon: _busy ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.play_arrow),
          label: const Text('Vadesi gelenleri çalıştır (tick)'))),
      ]))),
      SectionCard('Zamanlanmış Görevler', _jobs.map((j) => _jobRow(j as Map)).toList()),
      SectionCard('Son Çalışmalar (${_runs.length})', _runs.isEmpty
          ? [const Text('Henüz çalışma yok.', style: TextStyle(fontSize: 12, color: OracleColors.textMuted))]
          : _runs.take(15).map((r) => _runRow(r as Map)).toList()),
    ]));
  }

  Widget _jobRow(Map j) {
    final status = j['last_status']?.toString() ?? 'idle';
    final circuit = (j['circuit_open'] ?? 0) == 1;
    return Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(j['job_type']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
        Text('her ${((j['interval_seconds'] ?? 0) / 3600).toStringAsFixed(0)} saat · $status${circuit ? " · ⛔ devre açık" : ""}',
            style: TextStyle(fontSize: 11, color: circuit ? OracleColors.red : OracleColors.textMuted)),
      ])),
      StatusBadge(status, kind: status == 'success' ? 'success' : status == 'failed' || status == 'timeout' ? 'warning' : 'default'),
      IconButton(icon: const Icon(Icons.play_circle_outline, size: 20), tooltip: 'Çalıştır',
          onPressed: () => _run(j['job_type'].toString())),
    ]));
  }

  Widget _runRow(Map r) {
    final st = r['status']?.toString() ?? '';
    final c = st == 'success' ? OracleColors.green : OracleColors.orange;
    return Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
      Icon(st == 'success' ? Icons.check_circle_outline : Icons.error_outline, size: 14, color: c),
      const SizedBox(width: 8),
      Expanded(child: Text(r['job_type']?.toString() ?? '', style: const TextStyle(fontSize: 12))),
      if (r['duration_ms'] != null) Text('${(r['duration_ms'] as num).round()}ms',
          style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
      const SizedBox(width: 6),
      Text(st, style: TextStyle(fontSize: 10, color: c)),
    ]));
  }
}

// ============================================================ NOTIFICATION SETTINGS
class _NotifTab extends StatefulWidget {
  const _NotifTab();
  @override
  State<_NotifTab> createState() => _NotifTabState();
}

class _NotifTabState extends State<_NotifTab> {
  Map? _s;
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final r = await seoApi.notifSettings();
      setState(() { _s = r is Map ? r : {}; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _update(Map<String, dynamic> body) async {
    try {
      final r = await seoApi.notifSettingsUpdate(body);
      if (mounted) setState(() => _s = r is Map ? r : _s);
    } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const LoadingView();
    if (_error != null) return ErrorView('Yüklenemedi: $_error', _load);
    final s = _s ?? {};
    final minP = s['min_priority']?.toString() ?? 'HIGH';
    final night = (s['night_notifications'] ?? 0) == 1;
    final cap = (s['daily_cap'] as num?)?.toInt() ?? 10;
    return ListView(padding: const EdgeInsets.all(12), children: [
      const CaveatBanner('Bildirimler kullanıcıyı rahatsız etmez: öncelik kapısı, sessiz saatler, günlük sınır. Varsayılan GECE BİLDİRİM YOK. Harici/ücretli push servisi eklenmedi.'),
      SectionCard('Minimum Öncelik (bu altı yalnız sistemde)', [
        Wrap(spacing: 8, children: ['CRITICAL', 'HIGH', 'NORMAL', 'LOW'].map((p) => ChoiceChip(
          label: Text(p), selected: minP == p,
          onSelected: (_) => _update({'min_priority': p}))).toList()),
      ]),
      SectionCard('Gece Bildirimi', [
        SwitchListTile(dense: true, value: night,
          title: const Text('Gece bildirim gönder', style: TextStyle(fontSize: 13)),
          subtitle: Text('Sessiz saat: ${s['quiet_hours_start'] ?? 22}:00 – ${s['quiet_hours_end'] ?? 8}:00',
              style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
          onChanged: (v) => _update({'night_notifications': v})),
      ]),
      SectionCard('Günlük Üst Sınır', [
        Row(children: [
          Text('$cap bildirim/gün', style: const TextStyle(fontSize: 13)),
          const Spacer(),
          IconButton(icon: const Icon(Icons.remove_circle_outline),
              onPressed: cap > 1 ? () => _update({'daily_cap': cap - 1}) : null),
          IconButton(icon: const Icon(Icons.add_circle_outline),
              onPressed: cap < 50 ? () => _update({'daily_cap': cap + 1}) : null),
        ]),
      ]),
    ]);
  }
}
