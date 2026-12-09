import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';

/// Phase 14/15.1 Yetenek Zekâ Merkezi (Self-Model) — premium. Oracle'ın kendi yeteneklerini
/// gerçek maturity + kanıta dayalı dürüst sunumu. Maturity kodun varlığından değil; test +
/// gerçek kullanımdan. Örneklemsiz performans "Henüz ölçülmedi". Backend verisi korundu.
class SelfModelScreen extends StatefulWidget {
  const SelfModelScreen({super.key});
  @override
  State<SelfModelScreen> createState() => _SelfModelScreenState();
}

const _maturityOrder = ['UNKNOWN', 'DEFINED', 'IMPLEMENTED', 'TESTED', 'VALIDATED', 'PROVEN'];
const _maturityColor = {
  'UNKNOWN': OracleColors.textMuted, 'DEFINED': OracleColors.textDim, 'IMPLEMENTED': OracleColors.cyan,
  'TESTED': OracleColors.orange, 'VALIDATED': OracleColors.purple, 'PROVEN': OracleColors.green,
};

class _SelfModelScreenState extends State<SelfModelScreen> {
  Map<String, dynamic>? _model;
  List<dynamic> _caps = [];
  Map<String, dynamic>? _weak;
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final m = await seoApi.selfModel();
      final c = await seoApi.capabilities();
      final w = await seoApi.selfModelWeaknesses();
      if (mounted) {
        setState(() {
          _model = Map<String, dynamic>.from(m);
          _caps = (c['capabilities'] as List? ?? []);
          _weak = Map<String, dynamic>.from(w);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _evaluate() async {
    setState(() => _busy = true);
    try {
      await seoApi.selfModelEvaluate();
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Yetenek Zekâsı'), actions: [
        IconButton(onPressed: _busy ? null : _evaluate, icon: const Icon(Icons.fact_check_outlined), tooltip: 'Yeniden değerlendir'),
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _model == null
          ? const Center(child: CircularProgressIndicator())
          : _model == null
              ? _errorView()
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _errorView() => Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
    const Icon(Icons.wifi_off, color: OracleColors.red, size: 34), const SizedBox(height: 10),
    Text(_error ?? 'Ulaşılamadı', textAlign: TextAlign.center), const SizedBox(height: 14),
    OracleGradientButton('Tekrar dene', icon: Icons.refresh, onPressed: _load)])));

  Widget _body() {
    final m = _model!;
    final byMat = Map<String, dynamic>.from(m['by_maturity'] ?? {});
    final weak = (_weak?['weaknesses'] as List? ?? []);
    final total = m['total_capabilities'] ?? 0;
    return ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
      // Maturity dağılımı — yatay ilerleme
      OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Icon(Icons.auto_graph, size: 18, color: OracleColors.violet), const SizedBox(width: 8),
          Text('$total yetenek · ${m['capabilities_with_measured_performance']} ölçülü',
              style: const TextStyle(fontWeight: FontWeight.w700, color: OracleColors.text)),
        ]),
        const SizedBox(height: 12),
        for (final lvl in _maturityOrder)
          if ((byMat[lvl] ?? 0) > 0) Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
            SizedBox(width: 92, child: Text(lvl, style: TextStyle(fontSize: 10.5, color: _maturityColor[lvl], fontWeight: FontWeight.w600))),
            Expanded(child: OracleProgressBar((byMat[lvl] ?? 0) / (total == 0 ? 1 : total), color: _maturityColor[lvl]!, height: 9)),
            const SizedBox(width: 8),
            SizedBox(width: 20, child: Text('${byMat[lvl]}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim), textAlign: TextAlign.right)),
          ])),
        const SizedBox(height: 8),
        Text(m['honesty_note']?.toString() ?? '', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
      ])),
      const SizedBox(height: 14),
      if (weak.isNotEmpty) ...[
        const OracleSectionHeader('Zayıflıklar', icon: Icons.priority_high),
        for (final w in weak.take(8)) Padding(padding: const EdgeInsets.only(bottom: 6), child: OracleGlassCard(
          padding: const EdgeInsets.all(11), borderColor: OracleColors.status(w['severity']).withValues(alpha: 0.3),
          child: Row(children: [
            Icon(Icons.warning_amber, size: 18, color: OracleColors.status(w['severity'])),
            const SizedBox(width: 10),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${w['capability']} · ${w['type']}', style: const TextStyle(fontSize: 12.5, color: OracleColors.text)),
              Text(w['evidence']?.toString() ?? '', style: const TextStyle(fontSize: 10.5, color: OracleColors.textDim)),
            ])),
            OracleBadge(w['severity']?.toString() ?? '', kind: w['severity']),
          ]))),
        const SizedBox(height: 14),
      ],
      const OracleSectionHeader('Yetenekler', icon: Icons.widgets_outlined),
      for (final c in _caps) _capCard(Map<String, dynamic>.from(c)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _capCard(Map<String, dynamic> c) {
    final mat = c['maturity']?.toString() ?? 'UNKNOWN';
    final level = (c['maturity_level'] ?? 0) as int;
    final sr = c['success_rate'];
    final sample = c['sample_size'] ?? 0;
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(padding: EdgeInsets.zero,
      child: Theme(data: Theme.of(context).copyWith(dividerColor: Colors.transparent), child: ExpansionTile(
        tilePadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 2),
        title: Text(c['name']?.toString() ?? c['id']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600, color: OracleColors.text)),
        subtitle: Padding(padding: const EdgeInsets.only(top: 6), child: _maturityTrack(level)),
        childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
        children: [Align(alignment: Alignment.centerLeft, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            OracleBadge('L$level $mat', kind: mat == 'PROVEN' ? 'success' : mat == 'VALIDATED' ? 'info' : 'warning'),
            const SizedBox(width: 8),
            Text('örneklem: $sample', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
            const Spacer(),
            Text(sr == null ? 'Henüz ölçülmedi' : 'başarı %${((sr as num) * 100).round()}',
                style: TextStyle(fontSize: 11, color: sr == null ? OracleColors.textMuted : OracleColors.green, fontWeight: FontWeight.w600)),
          ]),
          const SizedBox(height: 8),
          Text('Durum: ${c['implementation_status']} · modül: ${c['module'] ?? '—'} · güven: ${c['confidence']}',
              style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
          if ((c['dependencies'] as List? ?? []).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4),
            child: Text('Bağımlılık: ${(c['dependencies'] as List).join(', ')}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim))),
          if ((c['known_limitations'] as List? ?? []).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4),
            child: Text('Sınır: ${(c['known_limitations'] as List).join('; ')}', style: const TextStyle(fontSize: 11, color: OracleColors.orange))),
        ]))],
      ))));
  }

  /// L0→L5 yatay ilerleme (uygulama ≠ kanıtlanmış performans).
  Widget _maturityTrack(int level) => Row(children: [
    for (var i = 0; i < 6; i++) ...[
      Expanded(child: Container(height: 4, decoration: BoxDecoration(
        color: i <= level ? _maturityColor[_maturityOrder[i]] : OracleColors.glass,
        borderRadius: BorderRadius.circular(2)))),
      if (i < 5) const SizedBox(width: 3),
    ],
  ]);
}
