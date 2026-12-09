import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';

/// Görev Merkezi (Phase 11/15.1) — tüm modüllerin aksiyonları: keşfet → plan → onay → yürüt →
/// doğrula. Premium. Gerçek backend; buton başarı demek değildir, sunucu sonucu beklenir.
class ActionsScreen extends StatefulWidget {
  const ActionsScreen({super.key});
  @override
  State<ActionsScreen> createState() => _ActionsScreenState();
}

const _prioColors = {'critical': OracleColors.red, 'high': OracleColors.orange, 'medium': OracleColors.purple, 'low': OracleColors.textDim};
const _modeLabel = {'fully_supported': 'yürütülebilir', 'preview_only': 'yalnız önizleme', 'not_implemented': 'yürütülemez'};

class _ActionsScreenState extends State<ActionsScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true, _busy = false;
  String? _error;
  String _filter = 'active';

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final d = await seoApi.actions(status: _filter == 'all' ? null : _filter);
      if (mounted) setState(() { _data = Map<String, dynamic>.from(d); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _discover() async {
    setState(() => _busy = true);
    try {
      final r = await seoApi.actionDiscover();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Keşif: ${r['created']} yeni, ${r['merged']} birleşti')));
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = _data?['summary'] ?? {};
    final list = (_data?['actions'] as List? ?? []);
    return Scaffold(
      appBar: AppBar(title: const Text('Görev Merkezi'), actions: [
        IconButton(onPressed: _busy ? null : _discover, icon: const Icon(Icons.radar), tooltip: 'Keşfet'),
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _data == null
          ? const Center(child: CircularProgressIndicator())
          : _data == null
              ? ErrorView(_error ?? 'Bağlantı yok', _load)
              : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
                  Row(children: [
                    Expanded(child: OracleMetricCard('Onay bekleyen', s['pending_approval'] as num?, icon: Icons.fact_check_outlined,
                        accentColor: (s['pending_approval'] ?? 0) > 0 ? OracleColors.orange : OracleColors.purple)),
                    const SizedBox(width: 8),
                    Expanded(child: OracleMetricCard('Yüksek öncelik', s['high_priority'] as num?, icon: Icons.priority_high)),
                    const SizedBox(width: 8),
                    Expanded(child: OracleMetricCard('Tamam (bugün)', s['completed_today'] as num?, icon: Icons.check_circle, accentColor: OracleColors.green)),
                  ]),
                  const SizedBox(height: 12),
                  SizedBox(height: 40, child: ListView(scrollDirection: Axis.horizontal, children: [
                    for (final f in const ['active', 'pending', 'COMPLETED', 'FAILED', 'all'])
                      Padding(padding: const EdgeInsets.symmetric(horizontal: 4),
                        child: ChoiceChip(
                          label: Text({'active': 'Aktif', 'pending': 'Onay bekleyen', 'COMPLETED': 'Tamam', 'FAILED': 'Hata', 'all': 'Tümü'}[f]!),
                          selected: _filter == f, onSelected: (_) { setState(() => _filter = f); _load(); })),
                  ])),
                  const SizedBox(height: 8),
                  if (list.isEmpty) const EmptyState('Aksiyon yok', subtitle: 'Keşfet (radar) ile modüllerden aksiyon üret.', icon: Icons.bolt),
                  for (final a in list) _card(Map<String, dynamic>.from(a)),
                ])),
    );
  }

  Widget _card(Map<String, dynamic> a) {
    final mode = a['execution_mode']?.toString() ?? '';
    final prio = _prioColors[a['priority']] ?? OracleColors.textDim;
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
      padding: const EdgeInsets.all(12),
      onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => ActionDetailScreen(a['id'].toString()))).then((_) => _load()),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Container(width: 4, height: 42, margin: const EdgeInsets.only(right: 11, top: 2),
          decoration: BoxDecoration(color: prio, borderRadius: BorderRadius.circular(2))),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(a['title']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600, color: OracleColors.text), maxLines: 2, overflow: TextOverflow.ellipsis),
          const SizedBox(height: 3),
          Text('${a['source']} · ${a['type']}', style: const TextStyle(fontSize: 10.5, color: OracleColors.textDim)),
          const SizedBox(height: 6),
          Wrap(spacing: 6, runSpacing: 4, children: [
            OracleBadge(a['status']?.toString() ?? '', kind: a['status'] == 'COMPLETED' ? 'success' : a['status'] == 'PENDING_APPROVAL' ? 'warning' : 'info'),
            OracleBadge(_modeLabel[mode] ?? mode, kind: mode == 'fully_supported' ? 'success' : 'info'),
          ]),
        ])),
        const SizedBox(width: 8),
        Text('${(a['priority_score'] as num?)?.round() ?? ''}', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: prio)),
      ]),
    ));
  }
}

// ---------------- Detail ----------------
class ActionDetailScreen extends StatefulWidget {
  final String id;
  const ActionDetailScreen(this.id, {super.key});
  @override
  State<ActionDetailScreen> createState() => _ActionDetailScreenState();
}

class _ActionDetailScreenState extends State<ActionDetailScreen> {
  Map<String, dynamic>? _a;
  bool _loading = true, _busy = false;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final d = await seoApi.actionGet(widget.id);
      if (mounted) setState(() { _a = Map<String, dynamic>.from(d); _loading = false; });
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _op(String op, {String? confirm}) async {
    if (confirm != null) {
      final ok = await confirmAction(context, title: 'Onay', message: confirm, destructive: op == 'reject' || op == 'cancel');
      if (!ok) return;
    }
    setState(() => _busy = true);
    try {
      await seoApi.actionOp(widget.id, op); // sunucu sonucu beklenir; buton başarı değildir
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
      if (mounted) setState(() => _busy = false);
      return;
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final a = _a;
    return Scaffold(
      appBar: AppBar(title: const Text('Aksiyon'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
      body: _loading && a == null ? const LoadingView() : a == null ? const ErrorViewStub()
          : ListView(padding: const EdgeInsets.all(16), children: [
              Text(a['title']?.toString() ?? '', style: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 6, children: [
                StatusBadge(a['status']?.toString() ?? '', kind: a['status'] == 'COMPLETED' ? 'ok' : 'info'),
                StatusBadge('öncelik: ${a['priority']}', kind: a['priority'] == 'critical' || a['priority'] == 'high' ? 'warning' : 'neutral'),
                StatusBadge('risk: ${a['risk_level']}'),
                StatusBadge(_modeLabel[a['execution_mode']] ?? '${a['execution_mode']}', kind: a['execution_mode'] == 'fully_supported' ? 'ok' : 'neutral'),
              ]),
              const SizedBox(height: 12),
              SectionCard('Problem', [Text(a['description']?.toString() ?? '—', style: const TextStyle(fontSize: 13))]),
              const SizedBox(height: 10),
              if ((a['plan'] ?? {}).isNotEmpty) _planCard(Map<String, dynamic>.from(a['plan'])),
              if ((a['preview'] ?? {}).isNotEmpty) _previewCard(Map<String, dynamic>.from(a['preview'])),
              if ((a['verification'] ?? {}).isNotEmpty) _verifyCard(Map<String, dynamic>.from(a['verification'])),
              const SizedBox(height: 10),
              _controls(a),
              const SizedBox(height: 12),
              SectionCard('Zaman Çizelgesi', [
                for (final e in (a['timeline'] as List? ?? []))
                  Padding(padding: const EdgeInsets.symmetric(vertical: 2),
                    child: Text('${(e['created_at'] ?? '').toString().substring(11, 19)} · ${e['event_type']} (${e['actor']})',
                        style: const TextStyle(fontSize: 11.5, color: Colors.white60))),
              ]),
            ]),
    );
  }

  Widget _planCard(Map<String, dynamic> p) => Padding(padding: const EdgeInsets.only(bottom: 10),
      child: SectionCard('AI Plan (${p['source'] ?? '?'})', [
        if (p['objective'] != null) Text('Amaç: ${p['objective']}', style: const TextStyle(fontSize: 12.5)),
        if (p['reasoning_summary'] != null) Padding(padding: const EdgeInsets.only(top: 4),
            child: Text(p['reasoning_summary'].toString(), style: const TextStyle(fontSize: 11.5, color: Colors.white54))),
        const SizedBox(height: 6),
        for (final s in (p['steps'] as List? ?? []))
          Text('${s['step']}. ${s['tool']} — ${s['description']}', style: const TextStyle(fontSize: 11.5)),
      ]));

  Widget _previewCard(Map<String, dynamic> pv) => Padding(padding: const EdgeInsets.only(bottom: 10),
      child: SectionCard('Önizleme', [
        if (pv['current_state'] != null) ...[
          const Text('Mevcut:', style: TextStyle(fontSize: 11, color: Colors.white54)),
          Text(pv['current_state'].toString(), style: const TextStyle(fontSize: 12.5)),
          const SizedBox(height: 6),
          const Text('Önerilen:', style: TextStyle(fontSize: 11, color: accent)),
          Text(pv['proposed_state'].toString(), style: const TextStyle(fontSize: 12.5, color: accent)),
        ],
        if (pv['note'] != null) Padding(padding: const EdgeInsets.only(top: 8),
            child: Text('⚠ ${pv['note']}', style: const TextStyle(fontSize: 11, color: Colors.orangeAccent))),
      ]));

  Widget _verifyCard(Map<String, dynamic> v) => Padding(padding: const EdgeInsets.only(bottom: 10),
      child: SectionCard('Doğrulama', [
        Row(children: [
          StatusBadge(v['verdict']?.toString() ?? '', kind: v['verdict'] == 'VERIFIED' ? 'ok' : v['verdict'] == 'FAILED' ? 'error' : 'warning'),
          const SizedBox(width: 8),
          Expanded(child: Text(v['detail']?.toString() ?? '', style: const TextStyle(fontSize: 12))),
        ]),
      ]));

  Widget _controls(Map<String, dynamic> a) {
    if (_busy) return const Center(child: Padding(padding: EdgeInsets.all(12), child: CircularProgressIndicator()));
    final status = a['status']?.toString() ?? '';
    final mode = a['execution_mode']?.toString() ?? '';
    final btns = <Widget>[];
    if (status == 'DISCOVERED' || status == 'NEEDS_REVIEW' || status == 'ANALYZING') {
      btns.add(FilledButton.icon(onPressed: () => _op('plan'), icon: const Icon(Icons.psychology), label: const Text('AI Plan oluştur')));
    } else if (status == 'PLANNED') {
      btns.add(FilledButton.icon(onPressed: () => _op('preview'), icon: const Icon(Icons.preview), label: const Text('Önizleme oluştur')));
    } else if (status == 'PENDING_APPROVAL' || status == 'DEFERRED') {
      btns.add(FilledButton(onPressed: () => _op('approve'), child: const Text('Onayla')));
      btns.add(OutlinedButton(onPressed: () => _op('defer'), child: const Text('Ertele')));
      btns.add(OutlinedButton(style: OutlinedButton.styleFrom(foregroundColor: Colors.redAccent),
          onPressed: () => _op('reject', confirm: 'Bu aksiyon reddedilsin mi?'), child: const Text('Reddet')));
    } else if (status == 'APPROVED') {
      if (mode == 'fully_supported') {
        btns.add(FilledButton.icon(onPressed: () => _op('execute', confirm: 'Aksiyon yürütülsün mü? (Yayınlama yapılmaz; taslak/işlem oluşturulur.)'),
            icon: const Icon(Icons.play_arrow), label: const Text('Yürüt')));
      } else {
        btns.add(const Chip(label: Text('Yalnız önizleme — gerçek yürütme yok'), backgroundColor: Color(0x22FFFFFF)));
      }
    }
    if (!['COMPLETED', 'REJECTED', 'CANCELLED', 'EXPIRED'].contains(status)) {
      btns.add(TextButton(onPressed: () => _op('cancel', confirm: 'İptal edilsin mi?'), child: const Text('İptal', style: TextStyle(color: Colors.white38))));
    }
    if (btns.isEmpty) return const SizedBox.shrink();
    return Wrap(spacing: 8, runSpacing: 8, children: btns);
  }
}

class ErrorViewStub extends StatelessWidget {
  const ErrorViewStub({super.key});
  @override
  Widget build(BuildContext context) => const EmptyState('Aksiyon yüklenemedi', icon: Icons.error_outline);
}
