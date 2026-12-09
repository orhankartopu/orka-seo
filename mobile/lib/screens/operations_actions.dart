import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';

/// Operations Center 3.0 — Öneri → Aksiyon (Action Management).
/// GERÇEK backend verisi. Recommendation → Decision/kanıt → preview_only Action HAZIRLA → önizleme + geçmiş.
/// İKİ KAPI: preview hazırlanır ama gerçek SEO YÜRÜTÜLMEZ (execution BLOCKED, preview_only). Mock yok.
class RecommendationActionsScreen extends StatefulWidget {
  const RecommendationActionsScreen({super.key});
  @override
  State<RecommendationActionsScreen> createState() => _RecommendationActionsScreenState();
}

class _RecommendationActionsScreenState extends State<RecommendationActionsScreen> {
  List<dynamic> _recs = [];
  bool _loading = true;
  String? _error;
  String _status = 'all';

  static const _statuses = {'all': 'Tümü', 'DRAFT': 'Yeni', 'APPROVED': 'Onaylı',
    'REJECTED': 'Reddedildi', 'DEFERRED': 'Ertelendi', 'COMPLETED': 'Tamamlandı'};

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final r = await seoApi.recommendationsList();
      setState(() { _recs = (r is Map && r['recommendations'] is List) ? r['recommendations'] as List : []; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  List<dynamic> get _filtered => _status == 'all'
      ? _recs
      : _recs.where((r) => r is Map && r['current_status'] == _status).toList();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Öneri → Aksiyon')),
      body: _loading ? const LoadingView() : _error != null ? ErrorView('Yüklenemedi: $_error', _load)
          : RefreshIndicator(onRefresh: _load, child: Column(children: [
              Padding(padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
                child: SingleChildScrollView(scrollDirection: Axis.horizontal, child: Row(
                  children: _statuses.entries.map((e) => Padding(padding: const EdgeInsets.only(right: 6),
                    child: ChoiceChip(label: Text(e.value), selected: _status == e.key,
                      onSelected: (_) => setState(() => _status = e.key)))).toList()))),
              Expanded(child: _filtered.isEmpty
                  ? const EmptyState('Öneri yok', subtitle: 'Pipeline taraması çalıştırıldığında öneriler burada görünür.', icon: Icons.recommend_outlined)
                  : ListView(padding: const EdgeInsets.all(12), children: _filtered.map((r) => _recCard(r as Map)).toList())),
            ])),
    );
  }

  Widget _recCard(Map r) => Card(child: InkWell(
    onTap: () => _openDetail(r['id'].toString()),
    borderRadius: BorderRadius.circular(OracleSpace.radiusSm),
    child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: Text(r['title']?.toString() ?? r['id'].toString(), style: const TextStyle(fontWeight: FontWeight.w600))),
        if (r['current_status'] != null) StatusBadge(r['current_status'].toString()),
      ]),
      const SizedBox(height: 4),
      Text('${r['recommendation_type'] ?? ''}${r['priority'] != null ? ' · ${r['priority']}' : ''}',
          style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      if (r['confidence'] != null) ...[const SizedBox(height: 8), ConfidenceBar((r['confidence'] as num).toDouble())],
    ])),
  ));

  Future<void> _openDetail(String rid) async {
    showModalBottomSheet(context: context, isScrollControlled: true, backgroundColor: OracleColors.surface,
      builder: (_) => _DetailSheet(rid: rid));
  }
}

/// Recommendation detayı + prepare-action preview + action history. Kendi state'i (double-tap koruması).
class _DetailSheet extends StatefulWidget {
  final String rid;
  const _DetailSheet({required this.rid});
  @override
  State<_DetailSheet> createState() => _DetailSheetState();
}

class _DetailSheetState extends State<_DetailSheet> {
  Map? _rec;
  List<dynamic> _actions = [];
  bool _loading = true;
  bool _preparing = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final results = await Future.wait([
        seoApi.recommendationGet(widget.rid).catchError((_) => <String, dynamic>{}),
        seoApi.recommendationActions(widget.rid).catchError((_) => <String, dynamic>{}),
      ]);
      setState(() {
        _rec = results[0] is Map ? results[0] as Map : {};
        _actions = (results[1] is Map && results[1]['actions'] is List) ? results[1]['actions'] as List : [];
        _loading = false;
      });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _prepare() async {
    if (_preparing) return;                               // double-tap koruması
    final ok = await confirmAction(context,
      title: 'Aksiyon önizlemesi hazırla',
      message: 'Bu öneri için preview_only bir aksiyon hazırlanacak. GERÇEK SEO değişikliği YAPILMAZ '
          '(güvenlik politikası). Devam edilsin mi?', confirm: 'Hazırla');
    if (!ok || !mounted) return;
    setState(() => _preparing = true);
    try {
      await seoApi.prepareActionPreview(widget.rid);
      await _load();                                      // önizleme + geçmişi yeniden çek
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hazırlanamadı: $e')));
    } finally {
      if (mounted) setState(() => _preparing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return DraggableScrollableSheet(expand: false, initialChildSize: 0.75, maxChildSize: 0.95, builder: (_, sc) {
      if (_loading) return const SizedBox(height: 240, child: LoadingView());
      if (_error != null) return SizedBox(height: 240, child: ErrorView('Yüklenemedi: $_error', _load));
      final rec = _rec ?? {};
      final ev = rec['evidence'];
      final conf = (rec['confidence'] as num?)?.toDouble();
      return ListView(controller: sc, padding: const EdgeInsets.all(18), children: [
        Text(rec['title']?.toString() ?? widget.rid, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
        const SizedBox(height: 4),
        Text('${rec['recommendation_type'] ?? ''}${rec['priority'] != null ? ' · ${rec['priority']}' : ''}'
            '${rec['current_status'] != null ? ' · ${rec['current_status']}' : ''}',
            style: const TextStyle(fontSize: 12, color: OracleColors.textMuted)),
        const SizedBox(height: 12),
        if (conf != null) ConfidenceBar(conf),
        const SizedBox(height: 12),
        if (rec['description'] != null && rec['description'].toString().isNotEmpty) ...[
          const Text('Açıklama', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Text(rec['description'].toString(), style: const TextStyle(color: OracleColors.textDim, fontSize: 13)),
          const SizedBox(height: 12),
        ],
        if (rec['decision_id'] != null) _kv('İlgili karar', rec['decision_id'].toString()),
        if (rec['target_url'] != null) _kv('Hedef sayfa', rec['target_url'].toString()),
        if (rec['opportunity_id'] != null) _kv('İlgili fırsat', rec['opportunity_id'].toString()),
        if (ev != null) ...[
          const SizedBox(height: 8),
          const Text('Kanıt', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Text(_short(ev), style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
        ],
        const SizedBox(height: 16),
        // --- Prepare action (Kapı 1) ---
        SizedBox(width: double.infinity, child: FilledButton.icon(
          onPressed: _preparing ? null : _prepare,
          icon: _preparing
              ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: OracleColors.onLime))
              : const Icon(Icons.bolt),
          label: Text(_preparing ? 'Hazırlanıyor…' : 'Aksiyon Önizlemesi Hazırla'))),
        const SizedBox(height: 14),
        // --- Action history / preview result ---
        const Text('Hazırlanan Aksiyonlar', style: TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 6),
        if (_actions.isEmpty)
          const Text('Henüz aksiyon hazırlanmadı.', style: TextStyle(fontSize: 12, color: OracleColors.textMuted))
        else ..._actions.map((a) => _actionCard(a as Map)),
        const SizedBox(height: 10),
      ]);
    });
  }

  Widget _actionCard(Map a) {
    final pv = a['preview'] is Map ? a['preview'] as Map : {};
    final before = pv['current_state'], after = pv['proposed_state'];
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: OracleColors.card2, borderRadius: BorderRadius.circular(OracleSpace.radiusSm),
        border: Border.all(color: OracleColors.border)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(a['type']?.toString() ?? 'action', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13))),
          if (a['status'] != null) StatusBadge(a['status'].toString()),
        ]),
        const SizedBox(height: 4),
        Row(children: [
          if (a['risk_level'] != null) Padding(padding: const EdgeInsets.only(right: 8),
            child: Text('Risk: ${a['risk_level']}', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted))),
          Text('Mod: ${a['execution_mode'] ?? '—'}', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
        ]),
        if (before != null || after != null) ...[
          const SizedBox(height: 8),
          Text('Önceki: ${before ?? '—'}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
          Text('Önerilen: ${after ?? '—'}', style: const TextStyle(fontSize: 11, color: OracleColors.lime)),
        ],
        const SizedBox(height: 10),
        const CaveatBanner('Bu aksiyon yalnızca önizleme olarak hazırlandı. Gerçek SEO değişikliği güvenlik '
            'politikası nedeniyle yürütülmüyor (preview_only).'),
      ]),
    );
  }

  Widget _kv(String k, String v) => Padding(padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(width: 100, child: Text(k, style: const TextStyle(fontSize: 11, color: OracleColors.textMuted))),
        Expanded(child: Text(v, style: const TextStyle(fontSize: 11, color: OracleColors.textDim))),
      ]));

  String _short(dynamic v) {
    final s = v.toString();
    return s.length > 300 ? '${s.substring(0, 300)}…' : s;
  }
}
