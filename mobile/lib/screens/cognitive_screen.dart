import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';

/// Phase 13 Cognitive Center — problemi analiz ettir: sınıflama → kanıt → bilgi boşluğu →
/// nedensel/karşı-olgusal → öz-eleştiri → karar (readiness+confidence+belirsizlik).
/// Gerçek backend; AI kesinlik iddiası yok; karar yürütme Action Engine + onay üzerinden.
class CognitiveScreen extends StatefulWidget {
  const CognitiveScreen({super.key});
  @override
  State<CognitiveScreen> createState() => _CognitiveScreenState();
}

const _readinessColor = {
  'READY_TO_DECIDE': accent, 'DECIDE_WITH_UNCERTAINTY': Color(0xFF5AA9FF),
  'NEED_MORE_DATA': Colors.orangeAccent, 'DEFER': Colors.orangeAccent, 'BLOCKED': Colors.redAccent,
};

class _CognitiveScreenState extends State<CognitiveScreen> {
  final _ctrl = TextEditingController();
  String _tier = 'auto';
  bool _busy = false;
  Map<String, dynamic>? _result;
  Map<String, dynamic>? _metrics;
  List<dynamic> _history = [];

  @override
  void initState() { super.initState(); _loadMeta(); }

  Future<void> _loadMeta() async {
    try {
      final m = await seoApi.cognitiveMetrics();
      final h = await seoApi.cognitiveDecisions();
      if (mounted) setState(() { _metrics = Map<String, dynamic>.from(m); _history = (h['sessions'] as List? ?? []); });
    } catch (_) {}
  }

  Future<void> _analyze() async {
    final p = _ctrl.text.trim();
    if (p.length < 3) { ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Bir problem/soru yazın.'))); return; }
    setState(() => _busy = true);
    try {
      final r = await seoApi.cognitiveAnalyze(p, tier: _tier == 'auto' ? null : _tier);
      if (mounted) setState(() => _result = Map<String, dynamic>.from(r));
      await _loadMeta();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Cognitive Center'), actions: [IconButton(onPressed: _loadMeta, icon: const Icon(Icons.refresh))]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(controller: _ctrl, maxLines: 2, decoration: const InputDecoration(
          labelText: 'Problem / soru', hintText: 'Örn: Organik trafik neden düştü?', border: OutlineInputBorder())),
        const SizedBox(height: 8),
        Row(children: [
          const Text('Derinlik:', style: TextStyle(fontSize: 12, color: Colors.white54)),
          const SizedBox(width: 8),
          for (final t in const ['auto', 'fast', 'standard', 'deep'])
            Padding(padding: const EdgeInsets.symmetric(horizontal: 2),
              child: ChoiceChip(label: Text(t, style: const TextStyle(fontSize: 11)), selected: _tier == t, onSelected: (_) => setState(() => _tier = t))),
        ]),
        const SizedBox(height: 8),
        FilledButton.icon(onPressed: _busy ? null : _analyze,
          icon: _busy ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.psychology),
          label: Text(_busy ? 'Düşünüyor…' : 'Analiz et')),
        const SizedBox(height: 14),
        if (_result != null) ..._resultView(_result!),
        if (_result == null && _metrics != null) _metricsCard(),
        if (_result == null) ..._historyView(),
      ]),
    );
  }

  List<Widget> _resultView(Map<String, dynamic> r) {
    final readiness = r['readiness']?.toString() ?? '';
    final causal = r['causal_analysis'];
    final crit = r['critique'] ?? {};
    final gaps = (r['missing_information'] as List? ?? []);
    return [
      Card(color: (_readinessColor[readiness] ?? Colors.white38).withValues(alpha: 0.12),
        child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(r['decision']?.toString() ?? '', style: TextStyle(fontWeight: FontWeight.bold, color: _readinessColor[readiness] ?? Colors.white))),
          ]),
          const SizedBox(height: 8),
          Wrap(spacing: 6, runSpacing: 6, children: [
            StatusBadge(readiness, kind: readiness == 'READY_TO_DECIDE' ? 'ok' : readiness == 'BLOCKED' ? 'error' : 'warning'),
            StatusBadge('${r['problem_category']}'),
            StatusBadge('tier: ${r['tier']}'),
            StatusBadge('güven %${((r['confidence'] ?? 0) * 100).round()}'),
            StatusBadge('belirsizlik: ${r['uncertainty']}'),
          ]),
          const SizedBox(height: 6),
          Text('LLM kullanıldı: ${r['provenance']?['llm_used'] == true ? 'evet' : 'hayır (deterministik)'} · strateji: ${r['reasoning_strategy']}',
              style: const TextStyle(fontSize: 11, color: Colors.white38)),
        ]))),
      const SizedBox(height: 10),
      _expand('Kanıt (gözlem ≠ varsayım)', [
        const Text('Gözlemler:', style: TextStyle(fontSize: 11, color: accent)),
        for (final f in (r['evidence']?['facts'] as List? ?? [])) Text('• ${f['statement']} [${f['source_type']}]', style: const TextStyle(fontSize: 12)),
        if ((r['evidence']?['assumptions'] as List? ?? []).isNotEmpty) const Padding(padding: EdgeInsets.only(top: 6), child: Text('Varsayımlar:', style: TextStyle(fontSize: 11, color: Colors.orangeAccent))),
        for (final a in (r['evidence']?['assumptions'] as List? ?? [])) Text('• ${a['statement']}', style: const TextStyle(fontSize: 12, color: Colors.white60)),
      ]),
      if (causal != null) _expand('Nedensel analiz (korelasyon ≠ nedensellik)', [
        Text('Nedensellik: ${causal['causality']}', style: const TextStyle(fontSize: 12, color: Colors.orangeAccent)),
        const SizedBox(height: 4),
        for (final c in (causal['possible_causes'] as List? ?? []).take(5))
          Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Text('• ${c['cause']} — ${c['hypothesis_strength']}', style: const TextStyle(fontSize: 12))),
        Padding(padding: const EdgeInsets.only(top: 6), child: Text(causal['note']?.toString() ?? '', style: const TextStyle(fontSize: 10.5, color: Colors.white38))),
      ]),
      if ((r['hypotheses'] as List? ?? []).isNotEmpty) _expand('Hipotezler', [for (final h in (r['hypotheses'] as List)) Text('• $h', style: const TextStyle(fontSize: 12))]),
      if ((r['alternative_solutions'] as List? ?? []).isNotEmpty) _expand('Alternatifler', [for (final a in (r['alternative_solutions'] as List)) Text('• $a', style: const TextStyle(fontSize: 12))]),
      _expand('Öz-eleştiri (adversarial)', [
        for (final a in (crit['evidence_audit'] as List? ?? [])) Text('⚠ $a', style: const TextStyle(fontSize: 12, color: Colors.orangeAccent)),
        for (final q in (crit['adversarial_questions'] as List? ?? [])) Text('? $q', style: const TextStyle(fontSize: 12, color: Colors.white60)),
        if (crit['llm_critique'] != null) Padding(padding: const EdgeInsets.only(top: 4), child: Text(crit['llm_critique'].toString(), style: const TextStyle(fontSize: 11.5))),
        Padding(padding: const EdgeInsets.only(top: 4), child: Text('Sonuç: ${crit['verdict']}', style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600))),
      ]),
      if (gaps.isNotEmpty) _expand('Eksik bilgi (${gaps.length})', [
        for (final g in gaps) Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('• ${g['missing']} (${g['importance']})', style: const TextStyle(fontSize: 12)),
          Text('  ${g['why']}', style: const TextStyle(fontSize: 10.5, color: Colors.white38)),
          Text('  → ${g['suggested_action']}', style: const TextStyle(fontSize: 10.5, color: accent)),
        ])),
      ]),
      const SizedBox(height: 8),
      Text('Doğrulama planı: ${r['validation_plan']}', style: const TextStyle(fontSize: 11, color: Colors.white38)),
      const SizedBox(height: 20),
    ];
  }

  Widget _expand(String title, List<Widget> children) => Card(child: ExpansionTile(
    title: Text(title, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
    childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
    children: [Align(alignment: Alignment.centerLeft, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: children))],
  ));

  Widget _metricsCard() {
    final m = _metrics!;
    return SectionCard('Cognitive Metrikler', [
      Text('Oturum: ${m['total_sessions'] ?? 0}', style: const TextStyle(fontSize: 13)),
      if (m['by_tier'] != null) Text('Tier: ${m['by_tier']}', style: const TextStyle(fontSize: 12, color: Colors.white54)),
      if (m['deterministic_fallback_rate'] != null) Text('Deterministik fallback oranı: ${m['deterministic_fallback_rate']}', style: const TextStyle(fontSize: 12, color: Colors.white54)),
      Text(m['note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: Colors.white38)),
    ]);
  }

  List<Widget> _historyView() {
    if (_history.isEmpty) return [const SizedBox(height: 20), const EmptyState('Henüz analiz yok', subtitle: 'Bir problem yazıp "Analiz et".', icon: Icons.psychology_outlined)];
    return [const SizedBox(height: 12), const Padding(padding: EdgeInsets.all(4), child: Text('Son kararlar', style: TextStyle(fontWeight: FontWeight.bold))),
      for (final s in _history.take(15)) Card(child: ListTile(
        dense: true,
        title: Text(s['problem']?.toString() ?? '', style: const TextStyle(fontSize: 12.5), maxLines: 1, overflow: TextOverflow.ellipsis),
        subtitle: Text('${s['category']} · ${s['tier']} · güven %${((s['confidence'] ?? 0) * 100).round()}', style: const TextStyle(fontSize: 11, color: Colors.white54)),
        trailing: StatusBadge(s['decision']?.toString() ?? '', kind: s['decision'] == 'READY_TO_DECIDE' ? 'ok' : 'warning'),
      ))];
  }
}
