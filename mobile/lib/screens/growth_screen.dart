import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';
import 'workflow_screen.dart' show GrowthTab;

/// Growth hub — SEO & Growth modüllerine yönlendirir.
class GrowthScreen extends StatelessWidget {
  const GrowthScreen({super.key});
  void _push(BuildContext c, Widget w) => Navigator.push(c, MaterialPageRoute(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Growth')),
      body: ListView(padding: const EdgeInsets.all(12), children: [
        _provenanceBanner(),
        const SizedBox(height: 8),
        _tile(context, Icons.verified_outlined, 'Growth Validation', '30-gün doğrulama + sonuçlar',
            () => _push(context, Scaffold(appBar: AppBar(title: const Text('Growth Validation')), body: const GrowthTab()))),
        _tile(context, Icons.lightbulb_outline, 'Fırsatlar', 'Opportunity Queue + aksiyonlar', () => _push(context, const OpportunitiesScreen())),
        _tile(context, Icons.science_outlined, 'Deney Lab', 'SEO deneyleri + yaşam döngüsü', () => _push(context, const ExperimentsScreen())),
        _tile(context, Icons.auto_graph, 'İçerik Zekâsı', 'Sayfa sınıflama + öneriler', () => _push(context, const ContentIntelScreen())),
      ]),
    );
  }

  /// Sprint 02 — veri dürüstlüğü: Growth SEO modülleri Search Console verisine dayanır.
  /// Kaynak/güven durumu tek noktada; dokununca kaynak, tarih aralığı ve açıklama.
  Widget _provenanceBanner() => FutureBuilder(
        future: seoApi.searchPerformance(),
        builder: (context, snap) {
          final prov = (snap.data is Map && (snap.data as Map)['provenance'] is Map)
              ? (snap.data as Map)['provenance'] as Map
              : null;
          return Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(children: [
                const Expanded(child: Text('SEO modülleri Search Console verisine dayanır',
                    style: TextStyle(fontSize: 12, color: Colors.white70))),
                const SizedBox(width: 8),
                if (snap.connectionState == ConnectionState.waiting)
                  const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2))
                else
                  ProvenanceBadge(prov, label: 'GSC'),
              ]),
            ),
          );
        },
      );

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

// ---------------- Opportunities ----------------
class OpportunitiesScreen extends StatefulWidget {
  const OpportunitiesScreen({super.key});
  @override
  State<OpportunitiesScreen> createState() => _OpportunitiesScreenState();
}

class _OpportunitiesScreenState extends State<OpportunitiesScreen> {
  List<dynamic>? _ops;
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.opportunities(status: 'inbox');
      if (mounted) setState(() { _ops = r as List; _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _act(String id, String action) async {
    try {
      await seoApi.oppAct(id, action);
      if (mounted) { Navigator.of(context).popUntil((r) => r.isFirst || r.settings.name == null); }
      _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  void _open(Map<String, dynamic> o) {
    final ev = (o['evidence'] is Map) ? o['evidence'] as Map : const {};
    final comps = (ev['components'] ?? {}) as Map;
    final obs = (ev['observed'] is Map) ? ev['observed'] as Map : const {};
    final src = (ev['source_records'] is Map) ? ev['source_records'] as Map : const {};
    // Kaynak kanıtı: SC kökenli fırsatlar gerçek GSC kayıtlarına (dedup_key) bağlıdır.
    // SEEDED satırların dedup_key'i NULL olduğundan, dedup_key VARSA kaynak gerçek GSC'dir (VERIFIED).
    final scKeys = (src['sc_dedup_keys'] is List) ? src['sc_dedup_keys'] as List : const [];
    final gscVerified = scKeys.isNotEmpty;
    String fmtNum(v) => v == null ? '—' : (v is num ? (v % 1 == 0 ? v.toInt().toString() : v.toStringAsFixed(2)) : v.toString());
    final hasObs = obs['impressions'] != null || obs['position'] != null || obs['clicks'] != null;
    showModalBottomSheet(context: context, isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(expand: false, initialChildSize: 0.65, maxChildSize: 0.9,
        builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(16), children: [
          Row(children: [StatusBadge(o['type']?.toString() ?? ''), const Spacer(),
            Text('${(o['score'] as num).round()}', style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold, color: accent))]),
          const SizedBox(height: 8),
          Text(o['title']?.toString() ?? '', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 6, children: [
            if (gscVerified) StatusBadge('GSC · VERIFIED', kind: 'ok')
            else if (o['source'] != null) StatusBadge('Kaynak: ${o['source']}'),
            StatusBadge('veri: ${o['data_confidence']}', kind: o['data_confidence'] == 'high' ? 'ok' : 'warning'),
            StatusBadge('etki ${o['impact']}/efor ${o['effort']}'),
          ]),
          if (o['keywords'] != null) Padding(padding: const EdgeInsets.only(top: 8),
              child: Text('Sorgu: ${o['keywords']}', style: const TextStyle(fontSize: 12.5, color: Colors.white70))),
          if (o['url'] != null) Padding(padding: const EdgeInsets.only(top: 6), child: Text(o['url'].toString(), style: const TextStyle(fontSize: 12, color: Colors.white54))),
          if (hasObs) ...[
            const SizedBox(height: 12),
            const Text('Gözlemlenen (gerçek GSC)', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13)),
            const SizedBox(height: 4),
            Text('Gösterim ${fmtNum(obs['impressions'])} · Tık ${fmtNum(obs['clicks'])} · Pozisyon ${fmtNum(obs['position'])} · CTR ${fmtNum(obs['ctr'])}',
                style: const TextStyle(fontSize: 12, color: Colors.white70, fontFamily: 'monospace')),
            if (gscVerified) Padding(padding: const EdgeInsets.only(top: 4),
                child: Text('Kanıt: ${scKeys.length} gerçek GSC kaydı${src['has_page_dimension'] == false ? ' · sayfa boyutu yok' : ''}',
                    style: const TextStyle(fontSize: 10.5, color: Colors.white38))),
          ],
          const SizedBox(height: 12),
          const Text('Skor bileşenleri (deterministik)', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13)),
          const SizedBox(height: 4),
          Text(comps.entries.map((e) => '${e.key}: ${(e.value as num).round()}').join(' · '),
              style: const TextStyle(fontSize: 12, color: Colors.white60, fontFamily: 'monospace')),
          const SizedBox(height: 16),
          Wrap(spacing: 8, runSpacing: 8, children: [
            FilledButton(onPressed: () => _act(o['id'].toString(), 'create_task'), child: const Text('Görev oluştur')),
            OutlinedButton(onPressed: () => _act(o['id'].toString(), 'create_brief'), child: const Text('Brief oluştur')),
            OutlinedButton(style: OutlinedButton.styleFrom(foregroundColor: Colors.redAccent),
                onPressed: () => _act(o['id'].toString(), 'dismiss'), child: const Text('Yoksay')),
          ]),
          const SizedBox(height: 24),
        ])));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Fırsatlar'), actions: [
        IconButton(onPressed: () async { try { await seoApi.scan(); } catch (_) {} _load(); }, icon: const Icon(Icons.radar)),
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ops == null ? const LoadingView()
          : _ops == null ? ErrorView(_error ?? 'Bağlantı yok', _load)
          : RefreshIndicator(onRefresh: _load,
              child: _ops!.isEmpty
                  ? ListView(children: const [SizedBox(height: 120), EmptyState('Fırsat yok', subtitle: 'Tarama ikonuyla fırsat üret.', icon: Icons.lightbulb_outline)])
                  : ListView(padding: const EdgeInsets.all(12), children: [
                      for (final o in _ops!) _card(Map<String, dynamic>.from(o)),
                    ])),
    );
  }

  Widget _card(Map<String, dynamic> o) {
    final score = (o['score'] as num).round();
    return Card(child: ListTile(
      title: Text(o['title']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
      subtitle: Text('${o['type']} · etki ${o['impact']}/efor ${o['effort']}', style: const TextStyle(fontSize: 11.5, color: Colors.white54)),
      trailing: Text('$score', style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold,
          color: score >= 70 ? Colors.redAccent : score >= 50 ? Colors.orangeAccent : accent)),
      onTap: () => _open(o),
    ));
  }
}

// ---------------- Experiments ----------------
class ExperimentsScreen extends StatefulWidget {
  const ExperimentsScreen({super.key});
  @override
  State<ExperimentsScreen> createState() => _ExperimentsScreenState();
}

class _ExperimentsScreenState extends State<ExperimentsScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.experimentLab();
      if (mounted) setState(() { _data = Map<String, dynamic>.from(r); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _act(String id, String action, {String? date}) async {
    try {
      if (action == 'implement') {
        await seoApi.experimentImplement(id, date);
      } else {
        await seoApi.experimentAction(id, action);
      }
      if (mounted) Navigator.pop(context);
      _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  void _open(Map<String, dynamic> e) {
    final status = e['status']?.toString() ?? 'planned';
    final btns = <Widget>[];
    if (status == 'planned') btns.add(FilledButton(onPressed: () => _act(e['id'].toString(), 'approve'), child: const Text('Onayla')));
    if (status == 'planned' || status == 'approved') btns.add(OutlinedButton(onPressed: () => _act(e['id'].toString(), 'implement'), child: const Text('Uygulandı')));
    if (e['implemented_date'] != null && !['completed', 'inconclusive', 'reverted', 'cancelled'].contains(status)) {
      btns.add(FilledButton(onPressed: () => _act(e['id'].toString(), 'measure'), child: const Text('Ölç')));
    }
    if (!['reverted', 'cancelled'].contains(status)) {
      btns.add(OutlinedButton(style: OutlinedButton.styleFrom(foregroundColor: Colors.redAccent),
          onPressed: () => _act(e['id'].toString(), 'cancel'), child: const Text('İptal')));
    }
    final r = (e['result'] ?? {}) as Map;
    showModalBottomSheet(context: context, isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(expand: false, initialChildSize: 0.6, maxChildSize: 0.9,
        builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(16), children: [
          Text(e['name']?.toString() ?? e['url']?.toString() ?? '', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          Wrap(spacing: 8, children: [
            StatusBadge(status, kind: status == 'completed' ? 'ok' : 'info'),
            StatusBadge('veri: ${e['data_quality'] ?? '?'}', kind: e['data_quality'] == 'high' ? 'ok' : 'warning'),
            if (e['verdict'] != null) StatusBadge(e['verdict'].toString(), kind: e['verdict'] == 'success' ? 'ok' : e['verdict'] == 'fail' ? 'error' : null),
          ]),
          const SizedBox(height: 10),
          if (e['url'] != null) Text(e['url'].toString(), style: const TextStyle(fontSize: 12, color: Colors.white54)),
          if (r['delta_clicks'] != null) Padding(padding: const EdgeInsets.only(top: 8),
              child: Text('Δ tık ${r['delta_clicks']} · Δ konum ${r['delta_position']} · eşzamanlı ${r['concurrent_changes'] ?? 0}', style: const TextStyle(fontSize: 12))),
          for (final n in (r['notes'] as List? ?? [])) Padding(padding: const EdgeInsets.only(top: 4), child: Text('⚠ $n', style: const TextStyle(fontSize: 11, color: Colors.orangeAccent))),
          const SizedBox(height: 14),
          Wrap(spacing: 8, runSpacing: 8, children: btns),
          const SizedBox(height: 24),
        ])));
  }

  @override
  Widget build(BuildContext context) {
    final exps = (_data?['experiments'] as List? ?? []);
    final s = _data?['summary'] ?? {};
    return Scaffold(
      appBar: AppBar(title: const Text('Deney Lab'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
      body: _loading && _data == null ? const LoadingView()
          : _data == null ? ErrorView(_error ?? 'Bağlantı yok', _load)
          : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
              Row(children: [
                Expanded(child: MetricCard('Aktif', '${s['active'] ?? 0}')),
                const SizedBox(width: 10),
                Expanded(child: MetricCard('Olumlu', '${s['positive_signals'] ?? 0}', valueColor: accent)),
                const SizedBox(width: 10),
                Expanded(child: MetricCard('Belirsiz', '${s['inconclusive'] ?? 0}')),
              ]),
              const SizedBox(height: 12),
              if (exps.isEmpty) const EmptyState('Deney yok', subtitle: 'Masaüstünden deney planlayın.', icon: Icons.science_outlined),
              for (final e in exps) _card(Map<String, dynamic>.from(e)),
            ])),
    );
  }

  Widget _card(Map<String, dynamic> e) => Card(child: ListTile(
        title: Text(e['name']?.toString() ?? e['url']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
        subtitle: Text('${e['change_type'] ?? ''}${e['verdict'] != null ? ' · ${e['verdict']}' : ''}', style: const TextStyle(fontSize: 11.5, color: Colors.white54)),
        trailing: StatusBadge(e['status']?.toString() ?? '', kind: e['status'] == 'completed' ? 'ok' : 'info'),
        onTap: () => _open(e),
      ));
}

// ---------------- Content Intelligence ----------------
class ContentIntelScreen extends StatefulWidget {
  const ContentIntelScreen({super.key});
  @override
  State<ContentIntelScreen> createState() => _ContentIntelScreenState();
}

class _ContentIntelScreenState extends State<ContentIntelScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true;
  String? _error;
  static const _names = {
    'losing_traffic': 'Trafik kaybı', 'declining_rankings': 'Sıralama düşüşü', 'impressions_no_clicks': 'Gösterim var tık yok',
    'should_expand': 'Genişlet', 'competing_url': 'Rakip URL', 'should_consolidate': 'Birleştir', 'leave_unchanged': 'Dokunma',
  };

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.contentIntelligence();
      if (mounted) setState(() { _data = Map<String, dynamic>.from(r); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = (_data?['items'] as List? ?? []);
    return Scaffold(
      appBar: AppBar(title: const Text('İçerik Zekâsı'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
      body: _loading && _data == null ? const LoadingView()
          : _data == null ? ErrorView(_error ?? 'Bağlantı yok', _load)
          : RefreshIndicator(onRefresh: _load, child: items.isEmpty
              ? ListView(children: const [SizedBox(height: 120), EmptyState('Sayfa yok', subtitle: 'Önce site tara + SC import.')])
              : ListView(padding: const EdgeInsets.all(12), children: [
                  for (final it in items) _card(Map<String, dynamic>.from(it)),
                ])),
    );
  }

  Widget _card(Map<String, dynamic> it) {
    final cls = it['classification']?.toString() ?? '';
    return Card(child: Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: Text(it['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13), maxLines: 1, overflow: TextOverflow.ellipsis)),
        StatusBadge(it['confidence']?.toString() ?? '', kind: it['confidence'] == 'high' ? 'ok' : 'warning'),
      ]),
      const SizedBox(height: 4),
      StatusBadge(_names[cls] ?? cls, kind: cls == 'leave_unchanged' ? null : 'warning'),
      const SizedBox(height: 6),
      Text(it['reason']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: Colors.white60)),
      const SizedBox(height: 4),
      Text('→ ${it['recommended_action']}', style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w500)),
    ])));
  }
}
