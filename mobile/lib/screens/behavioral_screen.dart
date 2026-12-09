import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 16 Davranışsal Öğrenme Merkezi — Oracle hangi stratejinin hangi koşulda daha iyi
/// sonuç verdiğini GERÇEK outcome'lardan öğrenir. Model eğitimi DEĞİL. Yetersiz örneklemde
/// deterministik baseline; güvenlik/izin asla değişmez. Tüm değerler gerçek kayıtlardan.
class BehavioralScreen extends StatefulWidget {
  const BehavioralScreen({super.key});
  @override
  State<BehavioralScreen> createState() => _BehavioralScreenState();
}

class _BehavioralScreenState extends State<BehavioralScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _strategies = [], _decisions = [], _adaptations = [];
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.behavioralOverview();
      final s = await seoApi.behavioralStrategies();
      final d = await seoApi.behavioralDecisions();
      final a = await seoApi.behavioralAdaptations();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _strategies = (s['strategies'] as List? ?? []);
          _decisions = (d['decisions'] as List? ?? []);
          _adaptations = (a['adaptations'] as List? ?? []);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _adapt() async {
    setState(() => _busy = true);
    try {
      await seoApi.behavioralSync();
      final r = await seoApi.behavioralAdapt();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Adaptasyon: ${r['evaluated_categories']} kategori değerlendirildi')));
      }
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _explain() async {
    final ctrl = TextEditingController();
    final problem = await showDialog<String>(context: context, builder: (c) => AlertDialog(
      backgroundColor: OracleColors.surface,
      title: const Text('Strateji seçimini açıkla'),
      content: TextField(controller: ctrl, maxLines: 2, decoration: const InputDecoration(
        hintText: 'Örn: Organik trafik neden düştü?', border: OutlineInputBorder())),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c), child: const Text('Vazgeç')),
        FilledButton(onPressed: () => Navigator.pop(c, ctrl.text.trim()), child: const Text('Açıkla')),
      ],
    ));
    if (problem == null || problem.length < 3) return;
    try {
      final r = await seoApi.behavioralSelect(problem);
      if (mounted) _showExplanation(Map<String, dynamic>.from(r));
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  void _showExplanation(Map<String, dynamic> r) {
    showModalBottomSheet(context: context, backgroundColor: OracleColors.bg2, isScrollControlled: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => Padding(padding: const EdgeInsets.all(18), child: Column(mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Oracle bu görev için neden bu stratejiyi seçti?', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: OracleColors.text)),
          const SizedBox(height: 12),
          Wrap(spacing: 6, runSpacing: 6, children: [
            OracleBadge('${r['selected_name']}', kind: 'info'),
            OracleBadge('${r['category']}'),
            OracleBadge('risk: ${r['risk']}', kind: r['risk'] == 'high' ? 'error' : 'warning'),
            OracleBadge('kaynak: ${r['selection_source'] == 'historical_adaptation' ? 'geçmiş kanıt' : 'baseline'}'),
          ]),
          const SizedBox(height: 12),
          Text(r['reason']?.toString() ?? '', style: const TextStyle(fontSize: 13, color: OracleColors.text)),
          const SizedBox(height: 10),
          Text('Örneklem: ${r['sample_size']} · güven: ${((r['confidence'] ?? 0) * 100).round()}% · belirsizlik: ${r['uncertainty']} · veri: ${r['data_availability']}',
              style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim)),
          const SizedBox(height: 12),
          const Text('Değerlendirilen alternatifler:', style: TextStyle(fontSize: 12, color: OracleColors.violet, fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          for (final c in (r['candidates'] as List? ?? []))
            Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Text(
              '• ${c['name']} — örnek ${c['sample']}, başarı ${c['success_rate'] == null ? 'ölçülmedi' : '%${((c['success_rate'] as num) * 100).round()}'}${c['over_budget'] == true ? ' (bütçe aşımı)' : ''}',
              style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim))),
          const SizedBox(height: 12),
          Text(r['note']?.toString() ?? '', style: const TextStyle(fontSize: 10.5, color: OracleColors.textMuted)),
          const SizedBox(height: 8),
        ])));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Davranışsal Öğrenme'), actions: [
        IconButton(onPressed: _busy ? null : _explain, icon: const Icon(Icons.help_outline), tooltip: 'Seçimi açıkla'),
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ov == null
          ? const Center(child: CircularProgressIndicator())
          : _ov == null
              ? Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.wifi_off, color: OracleColors.red, size: 34), const SizedBox(height: 10),
                  Text(_error ?? 'Ulaşılamadı', textAlign: TextAlign.center), const SizedBox(height: 14),
                  OracleGradientButton('Tekrar dene', icon: Icons.refresh, onPressed: _load)])))
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final ov = _ov!;
    return ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
      GridView.count(crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10, children: [
          OracleMetricCard('Strateji kararı', ov['total_decisions'], icon: Icons.alt_route),
          OracleMetricCard('Doğrulanmış sonuç', ov['verified_outcomes'], icon: Icons.verified, accentColor: OracleColors.green),
          OracleMetricCard('Yeterli örneklem', ov['strategies_with_sufficient_sample'], icon: Icons.insights, accentColor: OracleColors.cyan),
          OracleMetricCard('Adaptasyon', ov['accepted_adaptations'], icon: Icons.trending_up, accentColor: OracleColors.violet),
        ]),
      const SizedBox(height: 12),
      OracleGlassCard(child: Row(children: [
        const Expanded(child: Text('Gerçek sonuçlardan strateji seçimini uyarla', style: TextStyle(fontSize: 12.5, color: OracleColors.textDim))),
        OracleGradientButton('Öğren', icon: Icons.auto_graph, busy: _busy, onPressed: _busy ? null : _adapt),
      ])),
      const SizedBox(height: 6),
      Text(ov['note']?.toString() ?? '', style: const TextStyle(fontSize: 10.5, color: OracleColors.textMuted)),
      const SizedBox(height: 14),
      Row(children: [
        _tabChip('Stratejiler', 0), const SizedBox(width: 8),
        _tabChip('Kararlar (${_decisions.length})', 1), const SizedBox(width: 8),
        _tabChip('Adaptasyon (${_adaptations.length})', 2),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._strategyList() else if (_tab == 1) ..._decisionList() else ..._adaptationList(),
      const SizedBox(height: 24),
    ]);
  }

  Widget _tabChip(String label, int i) => ChoiceChip(label: Text(label, style: const TextStyle(fontSize: 12)),
    selected: _tab == i, onSelected: (_) => setState(() => _tab = i),
    selectedColor: OracleColors.purple.withValues(alpha: 0.25));

  List<Widget> _strategyList() => [
    for (final s in _strategies) _strategyCard(Map<String, dynamic>.from(s)),
  ];

  Widget _strategyCard(Map<String, dynamic> s) {
    final sr = s['verified_success_rate'];
    final sample = s['historical_sample'] ?? 0;
    final avail = s['capability_available'] == true;
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(s['name']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700, color: OracleColors.text))),
          OracleBadge(avail ? 'kullanılabilir' : 'yetenek yok', kind: avail ? 'success' : 'warning'),
        ]),
        const SizedBox(height: 6),
        Text('Kategoriler: ${(s['task_types'] as List? ?? []).join(', ')}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
        const SizedBox(height: 4),
        Row(children: [
          Text('maliyet: ${s['compute_cost']}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
          const SizedBox(width: 12),
          Text('örneklem: $sample', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
          const SizedBox(width: 12),
          Text(sr == null ? 'başarı: ölçülmedi' : 'başarı %${((sr as num) * 100).round()}',
              style: TextStyle(fontSize: 11, color: sr == null ? OracleColors.textMuted : OracleColors.green)),
        ]),
        if (sample is int && sample > 0) Padding(padding: const EdgeInsets.only(top: 8),
          child: OracleProgressBar((sr ?? 0).toDouble(), color: sr == null ? OracleColors.textMuted : OracleColors.green)),
        if ((s['limitations'] as List? ?? []).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6),
          child: Text('Sınır: ${(s['limitations'] as List).join('; ')}', style: const TextStyle(fontSize: 10.5, color: OracleColors.orange))),
      ])));
  }

  List<Widget> _decisionList() {
    if (_decisions.isEmpty) {
      return [const OracleGlassCard(child: Padding(padding: EdgeInsets.all(16), child: Center(child: Text(
        'Henüz strateji kararı yok. Sağ üstteki "?" ile bir seçim açıklat.', style: TextStyle(color: OracleColors.textMuted), textAlign: TextAlign.center))))];
    }
    return [for (final d in _decisions) Card(child: ListTile(dense: true,
      onTap: () async {
        final full = await seoApi.behavioralDecision(d['id'].toString());
        if (mounted) _showExplanation(Map<String, dynamic>.from(full));
      },
      leading: const Icon(Icons.alt_route, size: 18, color: OracleColors.violet),
      title: Text(d['problem']?.toString() ?? '', style: const TextStyle(fontSize: 12.5), maxLines: 1, overflow: TextOverflow.ellipsis),
      subtitle: Text('${d['category']} · ${d['selected_strategy']} · ${d['selection_source'] == 'historical_adaptation' ? 'geçmiş kanıt' : 'baseline'} · ${timeAgo(d['created_at'])}',
          style: const TextStyle(fontSize: 10.5, color: OracleColors.textDim)),
    ))];
  }

  List<Widget> _adaptationList() {
    if (_adaptations.isEmpty) {
      return [const OracleGlassCard(child: Padding(padding: EdgeInsets.all(16), child: Center(child: Text(
        'Henüz adaptasyon yok. "Öğren" ile gerçek sonuçları değerlendir.', style: TextStyle(color: OracleColors.textMuted), textAlign: TextAlign.center))))];
    }
    return [for (final a in _adaptations) Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
      padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('${a['category']} → ${a['to_behavior'] ?? '—'}', style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: OracleColors.text))),
          OracleBadge(a['status'] == 'accepted' ? 'kabul' : 'ret', kind: a['status'] == 'accepted' ? 'success' : 'warning'),
        ]),
        const SizedBox(height: 4),
        Text('${a['reason']} · örnek ${a['sample_size']}', style: const TextStyle(fontSize: 10.5, color: OracleColors.textDim)),
      ])))];
  }
}
