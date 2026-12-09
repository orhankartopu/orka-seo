import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 18 Zayıflık & Gelişim Merkezi — Oracle kendi zayıflıklarını GERÇEK verilerle keşfeder
/// (tahmin etmez), kök neden araştırır ve ölçülebilir fırsatlara çevirir. Kanıtsız bulgu CONFIRMED
/// değil; yüksek öncelik ≠ otomatik uygulama. Backend verisi; uydurma metrik yok.
class WeaknessScreen extends StatefulWidget {
  const WeaknessScreen({super.key});
  @override
  State<WeaknessScreen> createState() => _WeaknessScreenState();
}

const _sevColor = {'high': OracleColors.red, 'medium': OracleColors.orange, 'low': OracleColors.cyan};
const _statusLabel = {
  'DETECTED': 'Tespit', 'INVESTIGATING': 'İnceleniyor', 'CONFIRMED': 'Doğrulandı',
  'HYPOTHESIS': 'Hipotez', 'INSUFFICIENT_EVIDENCE': 'Yetersiz kanıt', 'RESOLVED': 'Çözüldü', 'DISMISSED': 'Reddedildi',
};

class _WeaknessScreenState extends State<WeaknessScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _weaks = [], _opps = [];
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.weaknessOverview();
      final w = await seoApi.weaknessList();
      final p = await seoApi.opportunityList();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _weaks = (w['weaknesses'] as List? ?? []);
          _opps = (p['opportunities'] as List? ?? []);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _scan() async {
    setState(() => _busy = true);
    try {
      final r = await seoApi.weaknessScan();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Tarama: ${r['weaknesses_found']} zayıflık, ${r['opportunities_generated']} fırsat')));
      }
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _oppAction(String oid, Future<dynamic> Function() fn, String ok) async {
    try {
      await fn();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(ok)));
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Zayıflık & Gelişim'), actions: [
        IconButton(onPressed: _busy ? null : _scan, icon: const Icon(Icons.radar), tooltip: 'Analizi yeniden çalıştır'),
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
      // Intelligence Health
      GridView.count(crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10, children: [
          OracleMetricCard('Yetenek', ov['total_capabilities'], icon: Icons.widgets_outlined),
          OracleMetricCard('Zayıflık', ov['total_weaknesses'], icon: Icons.warning_amber, accentColor: OracleColors.orange),
          OracleMetricCard('Doğrulanmış', ov['confirmed'], icon: Icons.verified, accentColor: OracleColors.red),
          OracleMetricCard('Açık fırsat', ov['open_opportunities'], icon: Icons.lightbulb_outline, accentColor: OracleColors.green),
        ]),
      const SizedBox(height: 8),
      Text('Son tarama: ${timeAgo(ov['last_scan'])} · ${ov['insufficient_evidence'] ?? 0} yetersiz kanıt',
          style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 6),
      Text(ov['note']?.toString() ?? '', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
      const SizedBox(height: 14),
      Row(children: [
        _tabChip('Zayıflıklar (${_weaks.length})', 0), const SizedBox(width: 8),
        _tabChip('Fırsatlar (${_opps.length})', 1),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._weaknessList() else ..._opportunityList(),
      const SizedBox(height: 24),
    ]);
  }

  Widget _tabChip(String label, int i) => ChoiceChip(label: Text(label, style: const TextStyle(fontSize: 12)),
    selected: _tab == i, onSelected: (_) => setState(() => _tab = i),
    selectedColor: OracleColors.purple.withValues(alpha: 0.25));

  List<Widget> _weaknessList() {
    if (_weaks.isEmpty) {
      return [const OracleGlassCard(child: Padding(padding: EdgeInsets.all(16), child: Center(child: Text(
        'Henüz zayıflık taranmadı. "Analizi yeniden çalıştır" ile gerçek veriden tespit et.',
        style: TextStyle(color: OracleColors.textMuted), textAlign: TextAlign.center))))];
    }
    return [for (final w in _weaks) _weaknessCard(Map<String, dynamic>.from(w))];
  }

  Widget _weaknessCard(Map<String, dynamic> w) {
    final sev = w['severity']?.toString() ?? 'low';
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
      borderColor: (_sevColor[sev] ?? OracleColors.textMuted).withValues(alpha: 0.3),
      onTap: () => _showWeakness(w['id'].toString()),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(w['title']?.toString() ?? '', style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: OracleColors.text))),
          OracleBadge(sev, kind: sev == 'high' ? 'error' : sev == 'medium' ? 'warning' : 'info'),
        ]),
        const SizedBox(height: 4),
        Text(w['description']?.toString() ?? '', style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim), maxLines: 2, overflow: TextOverflow.ellipsis),
        const SizedBox(height: 6),
        Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          OracleBadge(w['category']?.toString() ?? '', kind: 'info'),
          OracleBadge(_statusLabel[w['status']] ?? w['status']?.toString() ?? '', kind: w['status'] == 'CONFIRMED' ? 'error' : w['status'] == 'INSUFFICIENT_EVIDENCE' ? 'warning' : 'info'),
          Text('kanıt n=${w['sample_size']} · güven ${((w['confidence'] ?? 0) * 100).round()}%', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
        ]),
      ])));
  }

  Future<void> _showWeakness(String wid) async {
    try {
      final full = Map<String, dynamic>.from(await seoApi.weakness(wid));
      if (!mounted) return;
      showModalBottomSheet(context: context, backgroundColor: OracleColors.bg2, isScrollControlled: true,
        shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
        builder: (_) => DraggableScrollableSheet(expand: false, initialChildSize: 0.7, maxChildSize: 0.92,
          builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(18), children: [
            Text(full['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: OracleColors.text)),
            const SizedBox(height: 8),
            Wrap(spacing: 6, runSpacing: 6, children: [
              OracleBadge(full['category']?.toString() ?? '', kind: 'info'),
              OracleBadge(full['severity']?.toString() ?? '', kind: full['severity'] == 'high' ? 'error' : 'warning'),
              OracleBadge('kaynak: ${full['evidence_source']}'),
              OracleBadge(_statusLabel[full['status']] ?? ''),
            ]),
            const SizedBox(height: 12),
            Text(full['description']?.toString() ?? '', style: const TextStyle(fontSize: 13, color: OracleColors.text)),
            const SizedBox(height: 6),
            Text('Etki: ${full['impact']}', style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim)),
            const SizedBox(height: 12),
            const Text('Kök neden hipotezleri (korelasyon ≠ nedensellik)', style: TextStyle(fontSize: 12, color: OracleColors.violet, fontWeight: FontWeight.w600)),
            const SizedBox(height: 6),
            for (final rc in (full['root_causes'] as List? ?? [])) Padding(padding: const EdgeInsets.only(bottom: 8),
              child: OracleGlassCard(padding: const EdgeInsets.all(11), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(rc['hypothesis']?.toString() ?? '', style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: OracleColors.text)),
                const SizedBox(height: 3),
                Text(rc['explanation']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
                const SizedBox(height: 4),
                Text('Karşı kanıt: ${(rc['counter_evidence'] as List? ?? []).join('; ')}', style: const TextStyle(fontSize: 10.5, color: OracleColors.orange)),
                Text('Güven ${((rc['confidence'] ?? 0) * 100).round()}% · ${rc['additional_data_needed']}', style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
              ]))),
            const SizedBox(height: 10),
            Text('Önerilen inceleme: ${full['suggested_investigation']}', style: const TextStyle(fontSize: 11.5, color: OracleColors.cyan)),
            const SizedBox(height: 14),
            Row(children: [
              Expanded(child: OutlinedButton(onPressed: () { Navigator.pop(context); _oppAction(wid, () => seoApi.weaknessStatus(wid, 'INVESTIGATING'), 'İncelemeye alındı'); }, child: const Text('İncele'))),
              const SizedBox(width: 10),
              Expanded(child: OutlinedButton(style: OutlinedButton.styleFrom(foregroundColor: OracleColors.red),
                onPressed: () { Navigator.pop(context); _oppAction(wid, () => seoApi.weaknessStatus(wid, 'DISMISSED'), 'Reddedildi'); }, child: const Text('Reddet'))),
            ]),
            const SizedBox(height: 8),
          ])));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }

  List<Widget> _opportunityList() {
    if (_opps.isEmpty) {
      return [const OracleGlassCard(child: Padding(padding: EdgeInsets.all(16), child: Center(child: Text(
        'Henüz fırsat yok. Zayıflık taraması fırsat üretir.', style: TextStyle(color: OracleColors.textMuted)))))];
    }
    return [for (final o in _opps) _opportunityCard(Map<String, dynamic>.from(o))];
  }

  Widget _opportunityCard(Map<String, dynamic> o) {
    final score = o['priority_score'];
    final ranked = o['ranked'] == true && score != null;
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
      onTap: () => _showOpportunity(Map<String, dynamic>.from(o)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(o['title']?.toString() ?? '', style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: OracleColors.text))),
          const SizedBox(width: 8),
          ranked
              ? Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  OracleAnimatedCounter(value: score as num, color: OracleColors.purple, fontSize: 18),
                  const Text('öncelik', style: TextStyle(fontSize: 8.5, color: OracleColors.textMuted)),
                ])
              : const OracleBadge('UNRANKED', kind: 'warning'),
        ]),
        const SizedBox(height: 6),
        Text(o['measurable_success_criteria']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textDim), maxLines: 2, overflow: TextOverflow.ellipsis),
        const SizedBox(height: 6),
        Wrap(spacing: 6, runSpacing: 4, children: [
          OracleBadge('karmaşıklık: ${o['estimated_complexity']}'),
          OracleBadge('risk: ${o['estimated_risk']}', kind: o['estimated_risk'] == 'high' ? 'error' : 'info'),
          OracleBadge(o['status']?.toString() ?? '', kind: o['status'] == 'ACCEPTED' ? 'success' : o['status'] == 'REJECTED' ? 'error' : 'info'),
        ]),
      ])));
  }

  void _showOpportunity(Map<String, dynamic> o) {
    showModalBottomSheet(context: context, backgroundColor: OracleColors.bg2, isScrollControlled: true,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => Padding(padding: const EdgeInsets.all(18), child: Column(mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(o['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: OracleColors.text)),
          const SizedBox(height: 10),
          Text('Beklenen fayda: ${o['expected_benefit']}', style: const TextStyle(fontSize: 12.5, color: OracleColors.text)),
          const SizedBox(height: 6),
          Text('Ölçülebilir başarı kriteri:', style: const TextStyle(fontSize: 11.5, color: OracleColors.violet)),
          Text(o['measurable_success_criteria']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
          const SizedBox(height: 8),
          Text('Karmaşıklık ${o['estimated_complexity']} · risk ${o['estimated_risk']} · maliyet ${o['estimated_resource_cost']} · önerilen: ${o['recommended_phase']}',
              style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
          if ((o['priority_factors'] as Map? ?? {})['formula'] != null) Padding(padding: const EdgeInsets.only(top: 6),
            child: Text('Öncelik formülü: ${(o['priority_factors'] as Map)['formula']}', style: const TextStyle(fontSize: 9.5, color: OracleColors.textMuted))),
          const SizedBox(height: 14),
          Row(children: [
            Expanded(child: OracleGradientButton('Kabul et', icon: Icons.check, onPressed: () { Navigator.pop(context); _oppAction(o['id'].toString(), () => seoApi.opportunityStatus(o['id'].toString(), 'ACCEPTED'), 'Kabul edildi'); })),
            const SizedBox(width: 8),
            Expanded(child: OutlinedButton(onPressed: () { Navigator.pop(context); _oppAction(o['id'].toString(), () => seoApi.opportunityStatus(o['id'].toString(), 'DEFERRED'), 'Ertelendi'); }, child: const Text('Ertele'))),
          ]),
          const SizedBox(height: 8),
          SizedBox(width: double.infinity, child: OutlinedButton.icon(
            onPressed: () { Navigator.pop(context); _oppAction(o['id'].toString(), () => seoApi.opportunityInvestigate(o['id'].toString()), 'İnceleme görevi oluşturuldu (onay gerekir)'); },
            icon: const Icon(Icons.fact_check_outlined, size: 16), label: const Text('İnceleme görevi oluştur (Action Engine)'))),
          const SizedBox(height: 8),
          const Text('Not: İnceleme görevi yalnız önizlemedir; otomatik yürütme/kod değişikliği yok, onay gerekir.',
              style: TextStyle(fontSize: 10, color: OracleColors.textMuted)),
          const SizedBox(height: 8),
        ])));
  }
}
