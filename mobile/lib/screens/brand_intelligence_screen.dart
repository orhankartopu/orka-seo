import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';

/// ORACLE ONE — Brand Intelligence Center. GERÇEK backend verisi (mock yok).
/// Güven seviyeleri GÖRSEL olarak ayrılır (VERIFIED/USER_CONFIRMED vs INFERRED/PROPOSED/UNKNOWN).
/// Kullanıcı Oracle'ın sorularını cevaplayabilir; cevap USER_CONFIRMED bilgi olur. Eksik bilgi dürüstçe gösterilir.
class BrandIntelligenceScreen extends StatefulWidget {
  const BrandIntelligenceScreen({super.key});
  @override
  State<BrandIntelligenceScreen> createState() => _BrandIntelligenceScreenState();
}

const _tierColor = {
  'VERIFIED': OracleColors.green, 'USER_CONFIRMED': OracleColors.green,
  'OBSERVED': OracleColors.cyan, 'INFERRED': OracleColors.orange,
  'PROPOSED': OracleColors.violet, 'UNKNOWN': OracleColors.textMuted,
};

class _BrandIntelligenceScreenState extends State<BrandIntelligenceScreen> {
  Map? _summary;
  List<dynamic> _knowledge = [];
  List<dynamic> _questions = [];
  List<dynamic> _gaps = [];
  bool _loading = true, _discovering = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final res = await Future.wait([
        seoApi.brandSummary().catchError((_) => <String, dynamic>{}),
        seoApi.brandKnowledge().catchError((_) => <String, dynamic>{}),
        seoApi.brandQuestions().catchError((_) => <String, dynamic>{}),
        seoApi.brandGaps().catchError((_) => <String, dynamic>{}),
      ]);
      setState(() {
        _summary = res[0] is Map ? res[0] as Map : {};
        _knowledge = (res[1] is Map && res[1]['knowledge'] is List) ? res[1]['knowledge'] as List : [];
        _questions = (res[2] is Map && res[2]['questions'] is List) ? res[2]['questions'] as List : [];
        _gaps = (res[3] is Map && res[3]['gaps'] is List) ? res[3]['gaps'] as List : [];
        _loading = false;
      });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _discover() async {
    if (_discovering) return;
    setState(() => _discovering = true);
    try { await seoApi.brandDiscover(); await _load(); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Keşif başarısız: $e'))); }
    finally { if (mounted) setState(() => _discovering = false); }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Marka Zekâsı'), actions: [
        IconButton(onPressed: _discovering ? null : _discover,
          icon: _discovering ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.travel_explore), tooltip: 'Keşfet'),
      ]),
      body: _loading ? const LoadingView() : _error != null ? ErrorView('Yüklenemedi: $_error', _load)
          : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
              _summaryCard(),
              if (_questions.isNotEmpty) _questionsCard(),
              _gapsCard(),
              _knowledgeCard(),
            ])),
    );
  }

  Widget _summaryCard() {
    final s = _summary ?? {};
    return Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('${s['brand'] ?? 'Marka'}', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
      const SizedBox(height: 10),
      Row(children: [
        Expanded(child: MetricCard('Bilgi', '${s['knowledge_count'] ?? 0}', valueColor: OracleColors.text)),
        Expanded(child: MetricCard('Doğrulanmış', '${s['verified'] ?? 0}', valueColor: OracleColors.green)),
        Expanded(child: MetricCard('Çıkarım', '${s['inferred_or_proposed'] ?? 0}', valueColor: OracleColors.orange)),
      ]),
      const SizedBox(height: 8),
      Row(children: [
        Expanded(child: MetricCard('Eksik', '${s['gaps'] ?? 0}', valueColor: OracleColors.textMuted)),
        Expanded(child: MetricCard('Soru', '${s['open_questions'] ?? 0}', valueColor: OracleColors.cyan)),
        Expanded(child: MetricCard('Çelişki', '${s['open_conflicts'] ?? 0}', valueColor: OracleColors.red)),
      ]),
      const SizedBox(height: 8),
      const Text('VERIFIED/USER_CONFIRMED güvenilir; INFERRED/PROPOSED Oracle çıkarımı (onay bekler). Eksik bilgi uydurulmaz.',
          style: TextStyle(fontSize: 11, color: OracleColors.textMuted)),
    ])));
  }

  Widget _questionsCard() => SectionCard('Oracle\'ın Soruları (${_questions.length})',
      _questions.take(6).map((q) => _questionRow(q as Map)).toList());

  Widget _questionRow(Map q) => Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: Column(
    crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(q['question']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
      Row(children: [
        Text('${q['category']}·${q['attr']}', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
        const Spacer(),
        TextButton(onPressed: () => _answer(q), child: const Text('Cevapla')),
      ]),
      const Divider(height: 1, color: OracleColors.border),
    ]));

  Future<void> _answer(Map q) async {
    final ctrl = TextEditingController();
    final ans = await showModalBottomSheet<String>(context: context, isScrollControlled: true,
      backgroundColor: OracleColors.surface,
      builder: (_) => Padding(padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
        child: Padding(padding: const EdgeInsets.all(18), child: Column(mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(q['question']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 12),
            TextField(controller: ctrl, maxLines: 3, autofocus: true,
              decoration: const InputDecoration(hintText: 'Cevabın (USER_CONFIRMED olarak kaydedilir)')),
            const SizedBox(height: 12),
            SizedBox(width: double.infinity, child: FilledButton(
              onPressed: () => Navigator.pop(context, ctrl.text.trim()), child: const Text('Kaydet'))),
          ]))));
    if (ans == null || ans.isEmpty || !mounted) return;
    try { await seoApi.brandAnswer(q['id'].toString(), ans); await _load(); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Kaydedilemedi: $e'))); }
  }

  Widget _gapsCard() => SectionCard('Eksik Bilgi (${_gaps.length})', _gaps.isEmpty
      ? [const Text('Eksik yok.', style: TextStyle(fontSize: 12, color: OracleColors.textMuted))]
      : _gaps.take(10).map((g) => Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
          const Icon(Icons.help_outline, size: 14, color: OracleColors.textMuted),
          const SizedBox(width: 8),
          Expanded(child: Text('${(g as Map)['category']} · ${g['attr']}', style: const TextStyle(fontSize: 12, color: OracleColors.textDim))),
          const StatusBadge('UNKNOWN', kind: 'default'),
        ]))).toList());

  Widget _knowledgeCard() {
    if (_knowledge.isEmpty) {
      return const SectionCard('Marka Bilgisi', [EmptyState('Henüz marka bilgisi yok', subtitle: 'Keşfet\'e dokun veya soruları cevapla.', icon: Icons.account_balance_outlined)]);
    }
    return SectionCard('Marka Bilgisi (${_knowledge.length})', _knowledge.take(30).map((k) => _knowledgeRow(k as Map)).toList());
  }

  Widget _knowledgeRow(Map k) {
    final tier = k['confidence_tier']?.toString() ?? 'UNKNOWN';
    final c = _tierColor[tier] ?? OracleColors.textMuted;
    return Padding(padding: const EdgeInsets.symmetric(vertical: 5), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: Text('${k['category']} · ${k['attr']}', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted))),
        Container(padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
          decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(6)),
          child: Text(tier, style: TextStyle(fontSize: 9, color: c, fontWeight: FontWeight.w700))),
      ]),
      const SizedBox(height: 2),
      Text(k['value']?.toString() ?? '—', style: const TextStyle(fontSize: 13)),
      if (k['limitations'] != null) Text(k['limitations'].toString(), style: const TextStyle(fontSize: 10, color: OracleColors.orange)),
      const SizedBox(height: 4),
      const Divider(height: 1, color: OracleColors.border),
    ]));
  }
}
