import 'package:flutter/material.dart';
import '../api/services.dart';
import '../main.dart';
import 'seo_screen.dart' show TabBarWrapper;

const _accent = Color(0xFF2DD4A7);

/// Phase 7 mobil komuta merkezi: Workflow yönetimi + Operasyon/Sağlık + Denetim izi.
class WorkflowScreen extends StatefulWidget {
  const WorkflowScreen({super.key});
  @override
  State<WorkflowScreen> createState() => _WorkflowScreenState();
}

class _WorkflowScreenState extends State<WorkflowScreen> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Komuta Merkezi'),
        bottom: TabBarWrapper(
          index: _tab,
          onChanged: (i) => setState(() => _tab = i),
          tabs: const ['Workflow', 'Büyüme', 'Operasyon', 'Denetim'],
        ),
        actions: [IconButton(onPressed: () => setState(() {}), icon: const Icon(Icons.refresh))],
      ),
      body: IndexedStack(index: _tab, children: [
        WorkflowsTab(key: ValueKey(_tab == 0)),
        GrowthTab(key: ValueKey(_tab == 1)),
        HealthTab(key: ValueKey(_tab == 2)),
        AuditTab(key: ValueKey(_tab == 3)),
      ]),
    );
  }
}

const _labels = {
  'content_growth': 'İçerik Büyümesi',
  'technical_seo': 'Teknik SEO',
  'autonomous_opportunity': 'Otonom Fırsat',
  'cross_project': 'Projeler Arası',
};

class WorkflowsTab extends StatefulWidget {
  const WorkflowsTab({super.key});
  @override
  State<WorkflowsTab> createState() => WorkflowsTabState();
}

class WorkflowsTabState extends State<WorkflowsTab> {
  Future<void> _create() async {
    final type = await showModalBottomSheet<String>(
      context: context,
      builder: (_) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          for (final e in _labels.entries)
            ListTile(leading: const Icon(Icons.add_task), title: Text(e.value), onTap: () => Navigator.pop(context, e.key)),
        ]),
      ),
    );
    if (type == null) return;
    try {
      await seoApi.workflowCreate(type);
      if (mounted) setState(() {});
    } catch (e) {
      _snack('Hata: $e');
    }
  }

  Future<void> _act(String id, String action) async {
    try {
      await seoApi.workflowAction(id, action);
      if (mounted) {
        Navigator.of(context).popUntil((r) => r.isFirst);
        setState(() {});
      }
    } catch (e) {
      _snack('Hata: $e');
    }
  }

  void _snack(String m) {
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));
  }

  void _open(Map w) async {
    final full = await seoApi.workflow(w['id'].toString()).catchError((_) => w);
    final approvals = (full['approval_states'] as List? ?? []);
    final inApproval = approvals.contains(full['state']);
    final terminal = full['is_terminal'] == true;
    final timeline = (full['timeline'] as List? ?? []);
    if (!mounted) return;
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.6,
        maxChildSize: 0.9,
        builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(16), children: [
          Text(_labels[full['type']] ?? full['type'].toString(),
              style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          Text(full['id'].toString(), style: const TextStyle(color: Colors.white38, fontFamily: 'monospace')),
          const SizedBox(height: 10),
          Wrap(spacing: 8, children: [
            Chip(label: Text(full['state'].toString()), backgroundColor: _accent.withValues(alpha: 0.2)),
            if (full['paused'] == 1) const Chip(label: Text('duraklatıldı')),
            if (full['failure'] != null) const Chip(label: Text('hata'), backgroundColor: Color(0x33FF5252)),
          ]),
          if (full['failure'] != null)
            Padding(padding: const EdgeInsets.only(top: 8), child: Text('⚠ ${full['failure']}', style: const TextStyle(color: Colors.orangeAccent))),
          const SizedBox(height: 12),
          if (!terminal)
            Wrap(spacing: 8, runSpacing: 4, children: [
              if (inApproval) ...[
                FilledButton(onPressed: () => _act(full['id'].toString(), 'approve'), child: const Text('Onayla')),
                OutlinedButton(onPressed: () => _act(full['id'].toString(), 'reject'), child: const Text('Reddet')),
              ] else
                FilledButton(onPressed: () => _act(full['id'].toString(), 'advance'), child: const Text('İlerlet')),
              if (full['paused'] == 1)
                OutlinedButton(onPressed: () => _act(full['id'].toString(), 'resume'), child: const Text('Devam'))
              else
                OutlinedButton(onPressed: () => _act(full['id'].toString(), 'pause'), child: const Text('Duraklat')),
              if (full['failure'] != null)
                OutlinedButton(onPressed: () => _act(full['id'].toString(), 'retry'), child: const Text('Tekrar dene')),
              OutlinedButton(
                style: OutlinedButton.styleFrom(foregroundColor: Colors.redAccent),
                onPressed: () => _act(full['id'].toString(), 'cancel'),
                child: const Text('İptal')),
            ])
          else
            const Text('Workflow tamamlandı; işlem yok.', style: TextStyle(color: Colors.white54)),
          const Divider(height: 28),
          Text('Geçiş geçmişi (${timeline.length})', style: const TextStyle(fontWeight: FontWeight.bold)),
          for (final t in timeline)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: Text('${(t['created_at'] ?? '').toString().substring(11, 19)} · ${t['from_state'] ?? '∅'} → ${t['to_state']}  (${t['actor']})',
                  style: const TextStyle(fontSize: 12, color: Colors.white70)),
            ),
          const SizedBox(height: 24),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
          onPressed: _create, icon: const Icon(Icons.add), label: const Text('Workflow'), backgroundColor: _accent),
      body: AsyncView(
        cacheKey: 'workflows',
        load: () => seoApi.workflows(),
        isEmpty: (d) => (d['workflows'] as List).isEmpty,
        emptyText: 'Henüz workflow yok. + ile başlat.',
        builder: (d) {
          final c = d['counts'] ?? {};
          final list = d['workflows'] as List;
          return ListView(padding: const EdgeInsets.all(12), children: [
            Wrap(spacing: 8, runSpacing: 8, children: [
              _pill('Aktif', c['active']), _pill('Onay', c['waiting_approval']),
              _pill('Duraklı', c['paused']), _pill('Tamam', c['completed']), _pill('Hata', c['failed']),
            ]),
            const SizedBox(height: 12),
            for (final w in list)
              Card(
                child: ListTile(
                  title: Text('${_labels[w['type']] ?? w['type']}'),
                  subtitle: Text('${w['state']}${w['failure'] != null ? ' · hata' : ''}',
                      style: TextStyle(color: w['failure'] != null ? Colors.redAccent : Colors.white54)),
                  trailing: w['paused'] == 1
                      ? const Icon(Icons.pause_circle_outline, color: Colors.orangeAccent)
                      : const Icon(Icons.chevron_right),
                  onTap: () => _open(w as Map),
                ),
              ),
          ]);
        },
      ),
    );
  }

  Widget _pill(String label, dynamic v) => Chip(
        label: Text('$label: ${v ?? 0}'),
        visualDensity: VisualDensity.compact,
      );
}

class GrowthTab extends StatefulWidget {
  const GrowthTab({super.key});
  @override
  State<GrowthTab> createState() => GrowthTabState();
}

class GrowthTabState extends State<GrowthTab> {
  Future<Map<String, dynamic>> _load() async {
    final gv = await seoApi.growthValidation().catchError((_) => null);
    final ex = await seoApi.experimentLab().catchError((_) => null);
    final aq = await seoApi.aiQuality().catchError((_) => null);
    return {'gv': gv, 'ex': ex, 'aq': aq};
  }

  String _u(dynamic v) => (v == null || v == 'unknown') ? 'bilinmiyor' : v.toString();

  @override
  Widget build(BuildContext context) {
    return AsyncView(
      cacheKey: 'growth_validation',
      load: _load,
      builder: (d) {
        final dash = d['gv']?['dashboard'] ?? {};
        final run = d['gv']?['active_run'];
        final a = dash['ecosystem_activity'] ?? {};
        final s = dash['seo_outcomes'] ?? {};
        final ex = d['ex']?['summary'] ?? {};
        final aq = (dash['ai_quality'] ?? {});
        return ListView(padding: const EdgeInsets.all(16), children: [
          Card(
            color: const Color(0xFF13241F),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(dash['honesty']?.toString() ?? 'Boş metrikler "bilinmiyor" gösterilir, 0 değil.',
                  style: const TextStyle(fontSize: 11.5, color: Colors.white60)),
            ),
          ),
          if (run != null)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text('30-Günlük doğrulama: ${run['start_date']} → ${run['end_date']} (${run['status']})',
                  style: const TextStyle(color: _accent, fontSize: 12)),
            ),
          _group('Ekosistem Aktivitesi', [
            _row('Fırsat bulundu / kabul', Text('${a['opportunities_discovered'] ?? 0} / ${a['opportunities_accepted'] ?? 0}')),
            _row('Görev tamam', Text('${a['tasks_completed'] ?? 0}/${a['tasks_created'] ?? 0}')),
            _row('Deney / aktif workflow', Text('${a['experiments'] ?? 0} / ${a['active_workflows'] ?? 0}')),
          ]),
          _group('SEO Sonuçları (ölçülen)', [
            _row('Tık (taban→son)', Text('${_u(s['baseline_clicks'])} → ${_u(s['latest_clicks'])}')),
            _row('Gösterim (taban→son)', Text('${_u(s['baseline_impressions'])} → ${_u(s['latest_impressions'])}')),
            _row('Ölçülen URL', Text(_u(s['urls_measured']))),
          ]),
          if (s['note'] != null)
            Padding(padding: const EdgeInsets.all(6), child: Text('⚠ ${s['note']}', style: const TextStyle(fontSize: 11, color: Colors.orangeAccent))),
          _group('Deneyler', [
            _row('Aktif', Text('${ex['active'] ?? 0}')),
            _row('Olumlu / Olumsuz', Text('${ex['positive_signals'] ?? 0} / ${ex['negative_signals'] ?? 0}')),
            _row('Belirsiz', Text('${ex['inconclusive'] ?? 0}')),
          ]),
          _group('AI Kalitesi', [
            _row('Toplam öneri', Text('${aq['total'] ?? 0}')),
            _row('Faydalı oranı', Text(aq['helpful_rate'] != null ? '${((aq['helpful_rate'] as num) * 100).round()}%' : '—')),
            _row('Olumlu sonuç', Text(aq['positive_outcome_rate'] != null ? '${((aq['positive_outcome_rate'] as num) * 100).round()}%' : 'ölçülmedi')),
          ]),
        ]);
      },
    );
  }

  Widget _row(String k, Widget v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [Text(k, style: const TextStyle(color: Colors.white70)), v]),
      );
  Widget _group(String title, List<Widget> rows) => Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            ...rows,
          ]),
        ),
      );
}

class HealthTab extends StatefulWidget {
  const HealthTab({super.key});
  @override
  State<HealthTab> createState() => HealthTabState();
}

class HealthTabState extends State<HealthTab> {
  bool _busy = false;

  Future<void> _backup() async {
    setState(() => _busy = true);
    try {
      final r = await seoApi.backupCreate();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Yedek alındı: ${r['status']}')));
        setState(() {});
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<Map<String, dynamic>> _load() async {
    final eco = await seoApi.ecosystem().catchError((_) => null);
    final wf = await seoApi.workflows().catchError((_) => {'counts': {}});
    final bk = await seoApi.backups().catchError((_) => {'backups': []});
    return {'eco': eco, 'wf': wf, 'bk': bk};
  }

  @override
  Widget build(BuildContext context) {
    return AsyncView(
      cacheKey: 'ecosystem',
      load: _load,
      builder: (d) {
        final eco = d['eco'];
        final m = eco?['monitoring'];
        final c = d['wf']?['counts'] ?? {};
        final backups = (d['bk']?['backups'] as List? ?? []);
        final lastBk = backups.isNotEmpty ? backups.first : null;
        return ListView(padding: const EdgeInsets.all(16), children: [
          _group('Servis Sağlığı (ölçülen)', [
            _row('SEO servisi', _badge('aktif', true)),
            _row('Control Center', m == null ? _nm() : _badge(m['lacc_service']?['up'] == true ? 'aktif' : 'kapalı', m['lacc_service']?['up'] == true)),
            _row('Ollama (yerel)', m == null ? _nm() : _badge(m['ollama']?['up'] == true ? 'aktif' : 'kapalı', m['ollama']?['up'] == true)),
            _row('Aktif crawl', m == null ? _nm() : Text('${m['active_crawls']}')),
          ]),
          _group('Workflow', [
            _row('Toplam / Aktif', Text('${c['total'] ?? 0} / ${c['active'] ?? 0}')),
            _row('Onay bekleyen', Text('${c['waiting_approval'] ?? 0}')),
            _row('Hatalı / Duraklı', Text('${c['failed'] ?? 0} / ${c['paused'] ?? 0}')),
          ]),
          _group('Yedekleme', [
            _row('Son yedek', lastBk == null ? const Text('yok', style: TextStyle(color: Colors.white54)) : _badge(lastBk['status'].toString(), lastBk['status'] == 'ok')),
            _row('Toplam yedek', Text('${backups.length}')),
          ]),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: _busy ? null : _backup,
            icon: _busy ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.backup_outlined),
            label: const Text('Şimdi yedekle'),
          ),
          const SizedBox(height: 12),
          const Text('Ölçülemeyen değerler "Ölçülmedi" olarak işaretlenir; tahmin edilmez.',
              style: TextStyle(fontSize: 11, color: Colors.white38)),
        ]);
      },
    );
  }

  Widget _nm() => const Text('Ölçülmedi', style: TextStyle(color: Colors.white38));
  Widget _badge(String t, bool ok) => Text(t, style: TextStyle(color: ok ? _accent : Colors.redAccent, fontWeight: FontWeight.w600));
  Widget _row(String k, Widget v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [Text(k, style: const TextStyle(color: Colors.white70)), v]),
      );
  Widget _group(String title, List<Widget> rows) => Card(
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            ...rows,
          ]),
        ),
      );
}

class AuditTab extends StatelessWidget {
  const AuditTab({super.key});
  static const _names = {
    'observed': 'Gözlem', 'deterministic': 'Deterministik', 'ai': 'AI Yorumu', 'user_decision': 'Karar',
    'execution': 'Uygulama', 'result': 'Sonuç', 'learning': 'Öğrenme', 'system': 'Sistem',
  };

  @override
  Widget build(BuildContext context) {
    return AsyncView(
      cacheKey: 'audit',
      load: () => seoApi.audit(),
      isEmpty: (d) => (d['entries'] as List).isEmpty,
      emptyText: 'Denetim kaydı yok.',
      builder: (d) {
        final entries = d['entries'] as List;
        final sep = d['summary']?['layer_separation']?.toString() ?? '';
        return ListView(padding: const EdgeInsets.all(12), children: [
          if (sep.isNotEmpty)
            Padding(padding: const EdgeInsets.all(6), child: Text(sep, style: const TextStyle(fontSize: 11, color: Colors.white38))),
          for (final e in entries)
            Card(
              child: ListTile(
                dense: true,
                leading: Text((e['created_at'] ?? '').toString().length >= 19 ? (e['created_at']).toString().substring(11, 19) : '',
                    style: const TextStyle(fontSize: 11, color: Colors.white38)),
                title: Text(e['action']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
                subtitle: Text('${_names[e['category']] ?? e['category']} · ${e['detail'] ?? ''}',
                    maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 11)),
              ),
            ),
        ]);
      },
    );
  }
}
