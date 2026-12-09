import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';
import 'more_screen.dart';
import 'opportunities_explorer.dart';

/// WS-redesign — Growth Overview (Executive Dashboard). GERÇEK veri; mock YOK.
/// Bağımsız bölüm yüklemesi: bir servis hatası tüm ekranı çökertmez (kısmi render).
/// Karşılaştırma verisi yoksa yüzde UYDURULMAZ ("Karşılaştırma verisi yok"). V2 shadow etiketli.
class OverviewDashboard extends StatefulWidget {
  const OverviewDashboard({super.key});
  @override
  State<OverviewDashboard> createState() => _OverviewDashboardState();
}

class _OverviewDashboardState extends State<OverviewDashboard> {
  Map? _perf;
  List<dynamic> _opps = [];
  Map? _seoHealth;
  Map? _laccHealth;
  bool _loadingPerf = true, _loadingOpps = true;
  String? _perfErr;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loadingPerf = true; _loadingOpps = true; _perfErr = null; });
    // Her bölüm BAĞIMSIZ; biri patlarsa diğerleri render olur.
    seoApi.searchPerformance().then((r) => setState(() { _perf = r is Map ? r : {}; _loadingPerf = false; }))
        .catchError((e) => setState(() { _perfErr = e.toString(); _loadingPerf = false; }));
    seoApi.opportunityCompare(limit: 5).then((r) => setState(() {
          _opps = (r is Map && r['opportunities'] is List) ? r['opportunities'] as List : []; _loadingOpps = false;
        })).catchError((_) => setState(() { _opps = []; _loadingOpps = false; }));
    seoApi.health().then((r) => setState(() => _seoHealth = r is Map ? r : {})).catchError((_) => null);
    laccApi.health().then((r) => setState(() => _laccHealth = r is Map ? r : {})).catchError((_) => null);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(child: RefreshIndicator(onRefresh: _load, child: ListView(
        padding: const EdgeInsets.fromLTRB(OracleSpace.screenPad, 8, OracleSpace.screenPad, 24),
        children: [
          _header(),
          const SizedBox(height: 16),
          _kpiSection(),
          const SizedBox(height: 16),
          _priorityOpportunity(),
          const SizedBox(height: 16),
          _systemHealth(),
        ],
      ))),
    );
  }

  Widget _header() => Row(children: [
        Container(width: 34, height: 34,
          decoration: BoxDecoration(gradient: OracleColors.limeGradient, borderRadius: BorderRadius.circular(10)),
          child: const Icon(Icons.auto_graph, color: OracleColors.onLime, size: 20)),
        const SizedBox(width: 10),
        const Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Oracle', style: TextStyle(fontSize: 12, color: OracleColors.textDim, letterSpacing: 1)),
          Text('Growth Overview', style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
        ])),
        IconButton(icon: const Icon(Icons.settings_outlined), color: OracleColors.textDim,
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const MoreScreen()))),
      ]);

  Widget _kpiSection() {
    if (_loadingPerf) return const SizedBox(height: 180, child: LoadingView());
    if (_perfErr != null) return ErrorView('Arama verisi yüklenemedi', _load);
    final s = (_perf?['summary'] is Map) ? _perf!['summary'] as Map : {};
    final clicks = s['clicks'] ?? 0;
    final impr = s['impressions'] ?? 0;
    final ctr = s['ctr'];
    final pos = s['position'] ?? s['avg_position'];
    return Column(children: [
      // Karşılaştırma verisi yok → DeltaBadge null (uydurma yüzde yok). Tarihsel SC dup → caveat.
      const CaveatBanner('Tarihsel Search Console verisi uzlaştırılmadı (onay bekliyor); toplamlar şişkin olabilir.'),
      // Sprint 02 — veri dürüstlüğü: Search Console metriklerinin kaynak/güven durumu (dokununca detay).
      Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: Row(children: [
          const Text('Search Console', style: TextStyle(fontSize: 12, color: OracleColors.textDim)),
          const Spacer(),
          ProvenanceBadge(_perf?['provenance'] is Map ? _perf!['provenance'] as Map : null, label: 'GSC'),
        ]),
      ),
      Row(children: [
        Expanded(child: KpiCard(icon: Icons.ads_click, label: 'Organik tıklama', value: '$clicks',
          highlighted: true, delta: const DeltaBadge(null))),
        const SizedBox(width: 12),
        Expanded(child: KpiCard(icon: Icons.visibility_outlined, label: 'Gösterim', value: '$impr', delta: const DeltaBadge(null))),
      ]),
      const SizedBox(height: 12),
      Row(children: [
        Expanded(child: KpiCard(icon: Icons.percent, label: 'CTR',
          value: ctr == null ? '—' : '${((ctr as num) * 100).toStringAsFixed(2)}%', delta: const DeltaBadge(null))),
        const SizedBox(width: 12),
        Expanded(child: KpiCard(icon: Icons.leaderboard_outlined, label: 'Ort. konum',
          value: pos == null ? '—' : (pos as num).toStringAsFixed(1), delta: const DeltaBadge(null))),
      ]),
    ]);
  }

  Widget _priorityOpportunity() {
    if (_loadingOpps) return const SizedBox(height: 120, child: LoadingView());
    if (_opps.isEmpty) {
      return const SectionCard('Öncelikli Fırsat', [EmptyState('Açık fırsat yok', subtitle: 'Opportunity taraması çalıştırın.', icon: Icons.insights_outlined)]);
    }
    final o = _opps.first as Map;
    final conf = (o['v2_evidence_confidence'] as num?)?.toDouble();
    return SectionCard('Öncelikli Fırsat', [
      Row(children: [
        Expanded(child: Text(o['target_keyword']?.toString() ?? o['target_url']?.toString() ?? 'Fırsat',
            style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15))),
        const ShadowBadge(),
      ]),
      Text('${o['opportunity_type']}', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 12),
      Row(children: [
        _mini('V1 skor', '${o['v1_score']}', OracleColors.textDim),
        _mini('V2 çekicilik', '${o['v2_attractiveness']}', OracleColors.lime),
        _mini('Bekl. etki*', '${o['v2_expected_impact'] ?? '—'}', OracleColors.text),
        _mini('Zorluk', '${o['v2_difficulty']}', OracleColors.orange),
      ]),
      const SizedBox(height: 10),
      ConfidenceBar(conf),
      const SizedBox(height: 8),
      const Text('* Beklenen etki bir TAHMİNDİR; gerçekleşmiş sonuç değildir.', style: TextStyle(fontSize: 10, color: OracleColors.textMuted)),
      const SizedBox(height: 10),
      SizedBox(width: double.infinity, child: FilledButton(
        onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const OpportunitiesExplorer())),
        child: const Text('Tüm fırsatları aç'))),
    ]);
  }

  Widget _mini(String l, String v, Color c) => Expanded(child: Column(children: [
        Text(v, style: TextStyle(fontWeight: FontWeight.bold, color: c, fontSize: 15,
            fontFeatures: const [FontFeature.tabularFigures()]), maxLines: 1),
        Text(l, style: const TextStyle(fontSize: 9, color: OracleColors.textMuted), textAlign: TextAlign.center),
      ]));

  Widget _systemHealth() {
    final seoUp = _seoHealth != null && (_seoHealth!['status'] == 'ok' || _seoHealth!.isNotEmpty);
    final laccUp = _laccHealth != null && _laccHealth!.isNotEmpty;
    return SectionCard('Sistem Durumu', [
      _healthRow('SEO Analyzer', seoUp, _seoHealth == null ? 'yükleniyor' : (seoUp ? 'bağlı' : 'erişilemiyor')),
      _healthRow('Local AI (LACC/RAG)', laccUp, _laccHealth == null ? 'yükleniyor' : (laccUp ? 'bağlı' : 'erişilemiyor')),
      if (_seoHealth?['target'] != null)
        Padding(padding: const EdgeInsets.only(top: 6), child: Text('Hedef site: ${_seoHealth!['target']}',
            style: const TextStyle(fontSize: 11, color: OracleColors.textMuted))),
    ]);
  }

  Widget _healthRow(String name, bool up, String label) => Padding(padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(children: [
        Container(width: 8, height: 8, decoration: BoxDecoration(
          color: up ? OracleColors.green : OracleColors.textMuted, shape: BoxShape.circle)),
        const SizedBox(width: 10),
        Expanded(child: Text(name, style: const TextStyle(fontSize: 13))),
        Text(label, style: TextStyle(fontSize: 11, color: up ? OracleColors.green : OracleColors.textMuted)),
      ]));
}
