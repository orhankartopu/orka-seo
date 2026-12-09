import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';

/// WS6 Area C — Growth Opportunity Explorer.
/// GERÇEK veri (/oracle/opportunities/compare). V1 ve V2 birlikte; V2 SHADOW olarak açıkça etiketli.
/// Her fırsat: V1 skor, V2 çekicilik, kanıt güveni, beklenen etki (tahmin), zorluk, rankΔ, eksik kanıt.
/// Mobil uygulama V2'yi production'a ALMAZ. Şişkin tarihsel SC uyarısı görünür. Mock yok.
class OpportunitiesExplorer extends StatefulWidget {
  const OpportunitiesExplorer({super.key});
  @override
  State<OpportunitiesExplorer> createState() => _OpportunitiesExplorerState();
}

class _OpportunitiesExplorerState extends State<OpportunitiesExplorer> {
  List<dynamic> _all = [];
  bool _loading = true;
  String? _error;
  String? _caveat;
  String _priority = 'all';
  String _conf = 'all';
  String _sort = 'v2';
  String _query = '';

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final res = await seoApi.opportunityCompare(limit: 50);
      final ops = (res is Map && res['opportunities'] is List) ? res['opportunities'] as List : [];
      String? cav;
      for (final o in ops) { if (o is Map && o['sc_data_caveat'] != null) { cav = o['sc_data_caveat'].toString(); break; } }
      setState(() { _all = ops; _caveat = cav; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  List<dynamic> get _filtered {
    return _all.where((o) {
      if (o is! Map) return false;
      if (_priority != 'all' && o['v1_priority'] != _priority) return false;
      final c = (o['v2_evidence_confidence'] ?? 0) as num;
      if (_conf == 'high' && c < 0.6) return false;
      if (_conf == 'med' && (c < 0.4 || c >= 0.6)) return false;
      if (_conf == 'low' && c >= 0.4) return false;
      if (_query.isNotEmpty) {
        final hay = '${o['target_keyword'] ?? ''} ${o['target_url'] ?? ''} ${o['opportunity_type'] ?? ''}'.toLowerCase();
        if (!hay.contains(_query.toLowerCase())) return false;
      }
      return true;
    }).toList()
      ..sort((a, b) => _sort == 'v1'
          ? ((b['v1_score'] ?? 0) as num).compareTo((a['v1_score'] ?? 0) as num)
          : ((b['v2_attractiveness'] ?? 0) as num).compareTo((a['v2_attractiveness'] ?? 0) as num));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Fırsatlar'), actions: const [Padding(padding: EdgeInsets.only(right: 12), child: Center(child: ShadowBadge()))]),
      body: _loading
          ? const LoadingView()
          : _error != null
              ? ErrorView('Yüklenemedi: $_error', _load)
              : RefreshIndicator(onRefresh: _load, child: Column(children: [
                  _filters(),
                  Expanded(child: _filtered.isEmpty
                      ? const EmptyState('Eşleşen fırsat yok', subtitle: 'Filtreleri değiştir veya tarama çalıştır.', icon: Icons.insights_outlined)
                      : ListView(padding: const EdgeInsets.all(12), children: [
                          if (_caveat != null) CaveatBanner(_caveat!),
                          ..._filtered.map((o) => _card(o as Map)),
                        ])),
                ])),
    );
  }

  Widget _filters() => Padding(padding: const EdgeInsets.fromLTRB(12, 8, 12, 0), child: Column(children: [
        TextField(
          decoration: const InputDecoration(hintText: 'Ara: keyword / URL / tür', isDense: true, prefixIcon: Icon(Icons.search, size: 18)),
          onChanged: (v) => setState(() => _query = v),
        ),
        const SizedBox(height: 8),
        SingleChildScrollView(scrollDirection: Axis.horizontal, child: Row(children: [
          _chip('Öncelik', _priority, {'all': 'Tümü', 'CRITICAL': 'Kritik', 'HIGH': 'Yüksek', 'MEDIUM': 'Orta', 'LOW': 'Düşük', 'INSUFFICIENT_DATA': 'Yetersiz'}, (v) => setState(() => _priority = v)),
          const SizedBox(width: 6),
          _chip('Güven', _conf, {'all': 'Tümü', 'high': 'Yüksek', 'med': 'Orta', 'low': 'Düşük'}, (v) => setState(() => _conf = v)),
          const SizedBox(width: 6),
          _chip('Sırala', _sort, {'v2': 'V2 çekicilik', 'v1': 'V1 skor'}, (v) => setState(() => _sort = v)),
        ])),
      ]));

  Widget _chip(String label, String current, Map<String, String> opts, void Function(String) onPick) => PopupMenuButton<String>(
        onSelected: onPick,
        itemBuilder: (_) => opts.entries.map((e) => PopupMenuItem(value: e.key, child: Text(e.value))).toList(),
        child: Chip(label: Text('$label: ${opts[current]}', style: const TextStyle(fontSize: 12)), avatar: const Icon(Icons.filter_list, size: 15)),
      );

  Widget _card(Map o) {
    final rc = (o['rank_change'] ?? 0) as int;
    final conf = (o['v2_evidence_confidence'] as num?)?.toDouble();
    return Card(child: InkWell(
      onTap: () => _detail(o),
      borderRadius: BorderRadius.circular(12),
      child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(o['target_keyword']?.toString() ?? o['target_url']?.toString() ?? o['opportunity_id'].toString(),
              style: const TextStyle(fontWeight: FontWeight.w600))),
          if (o['v1_priority'] != null) StatusBadge(o['v1_priority'].toString()),
        ]),
        Text('${o['opportunity_type']}', style: const TextStyle(fontSize: 11, color: Colors.white38)),
        const SizedBox(height: 10),
        Row(children: [
          _m('V1', '${o['v1_score']}', Colors.white54),
          _m('V2 çekicilik', '${o['v2_attractiveness']}', OracleColors.cyan),
          _m('Bekl. etki*', '${o['v2_expected_impact'] ?? '—'}', Colors.white70),
          _m('Zorluk', '${o['v2_difficulty']}', OracleColors.orange),
          if (rc != 0) _m('rankΔ', '${rc > 0 ? '+' : ''}$rc', rc > 0 ? OracleColors.green : OracleColors.red),
        ]),
        const SizedBox(height: 8),
        ConfidenceBar(conf),
        if ((o['missing_evidence'] as List?)?.isNotEmpty ?? false) Padding(padding: const EdgeInsets.only(top: 6),
            child: Text('Eksik kanıt: ${(o['missing_evidence'] as List).join(', ')}', style: const TextStyle(fontSize: 10, color: OracleColors.orange))),
      ])),
    ));
  }

  Widget _m(String l, String v, Color c) => Expanded(child: Column(children: [
        Text(v, style: TextStyle(fontWeight: FontWeight.bold, color: c, fontSize: 15), maxLines: 1),
        Text(l, style: const TextStyle(fontSize: 9, color: Colors.white54), textAlign: TextAlign.center),
      ]));

  void _detail(Map o) {
    final gc = (o['graph_context'] is Map) ? o['graph_context'] as Map : {};
    final related = (gc['related_pages'] is List) ? gc['related_pages'] as List : [];
    final links = (gc['internal_link_candidates'] is List) ? gc['internal_link_candidates'] as List : [];
    showModalBottomSheet(context: context, isScrollControlled: true, backgroundColor: OracleColors.surface,
      builder: (_) => DraggableScrollableSheet(expand: false, initialChildSize: 0.7, maxChildSize: 0.95, builder: (_, sc) =>
        ListView(controller: sc, padding: const EdgeInsets.all(18), children: [
          Row(children: [Expanded(child: Text(o['target_keyword']?.toString() ?? o['target_url']?.toString() ?? 'Fırsat',
              style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16))), const ShadowBadge()]),
          const SizedBox(height: 4),
          Text('${o['opportunity_type']} · ${o['v1_priority'] ?? ''}', style: const TextStyle(color: Colors.white38, fontSize: 12)),
          const SizedBox(height: 14),
          if (o['sc_data_caveat'] != null) CaveatBanner(o['sc_data_caveat'].toString()),
          const Text('Neden bu fırsat?', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Text(o['explanation']?.toString().isNotEmpty == true ? o['explanation'].toString() : 'Açıklama verisi yok.',
              style: const TextStyle(color: Colors.white70, fontSize: 13)),
          const SizedBox(height: 14),
          ConfidenceBar((o['v2_evidence_confidence'] as num?)?.toDouble()),
          const SizedBox(height: 14),
          const Text('Faktör katkıları (V2 çekicilik)', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          if (o['v2_factor_contributions'] is Map && (o['v2_factor_contributions'] as Map).isNotEmpty)
            ...(o['v2_factor_contributions'] as Map).entries.map((e) => Padding(padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
                  Text(e.key.toString(), style: const TextStyle(fontSize: 12, color: Colors.white70)),
                  Text(e.value.toString(), style: const TextStyle(fontSize: 12, color: OracleColors.cyan)),
                ])))
          else const Text('Faktör verisi yok.', style: TextStyle(color: Colors.white38, fontSize: 12)),
          const SizedBox(height: 14),
          const Text('İlgili sayfalar (graph)', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          if (related.isEmpty) const Text('İlişkili sayfa yok / veri eksik.', style: TextStyle(color: Colors.white38, fontSize: 12))
          else ...related.map((r) => Text('• ${r is Map ? r['url'] : r}', style: const TextStyle(fontSize: 12, color: Colors.white70))),
          const SizedBox(height: 10),
          const Text('İç link fırsatları', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          if (links.isEmpty) const Text('Aday yok / veri eksik.', style: TextStyle(color: Colors.white38, fontSize: 12))
          else ...links.map((r) => Text('• ${r is Map ? r['source'] : r}', style: const TextStyle(fontSize: 12, color: Colors.white70))),
          const SizedBox(height: 16),
          const Text('* Beklenen etki bir TAHMİNDİR; gerçekleşmiş sonuç değildir.',
              style: TextStyle(fontSize: 11, color: Colors.white38)),
          const SizedBox(height: 8),
          const Text('V2 shadow değerlendirmedir; uzlaştırılmış SC verisine göre doğrulanmadı ve production skoru olarak kullanılmaz.',
              style: TextStyle(fontSize: 11, color: OracleColors.violet)),
        ]),
      ));
  }
}
