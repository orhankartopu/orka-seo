import 'package:flutter/material.dart';
import '../api/services.dart';

/// WS2/WS3 — Growth Intelligence (V2 shadow + graph context).
/// Her fırsat için dört boyut AYRI gösterilir: Çekicilik / Kanıt Güveni / Beklenen Etki / Zorluk.
/// GERÇEK backend verisi (/oracle/opportunities/compare). Mock yok. Veri yoksa dürüst boş durum.
/// V2 production default DEĞİLDİR (shadow). Şişkin SC uyarısı gösterilir.
class GrowthIntelligenceScreen extends StatefulWidget {
  const GrowthIntelligenceScreen({super.key});
  @override
  State<GrowthIntelligenceScreen> createState() => _GrowthIntelligenceScreenState();
}

class _GrowthIntelligenceScreenState extends State<GrowthIntelligenceScreen> {
  List<dynamic> _items = [];
  bool _loading = true;
  String? _error;
  String? _caveat;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final res = await seoApi.opportunityCompare(limit: 50);
      final ops = (res is Map && res['opportunities'] is List) ? res['opportunities'] as List : [];
      String? caveat;
      for (final o in ops) {
        if (o is Map && o['sc_data_caveat'] != null) { caveat = o['sc_data_caveat'].toString(); break; }
      }
      setState(() { _items = ops; _caveat = caveat; _loading = false; });
    } catch (e) {
      setState(() { _error = e.toString(); _loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Büyüme Zekâsı (V2 shadow)')),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null
                ? _retry()
                : _items.isEmpty
                    ? _empty()
                    : ListView(padding: const EdgeInsets.all(12), children: [
                        if (_caveat != null) _caveatCard(_caveat!),
                        ..._items.map((o) => _card(o as Map)),
                      ]),
      ),
    );
  }

  Widget _retry() => Center(
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Icon(Icons.error_outline, color: Colors.redAccent, size: 40),
        Padding(padding: const EdgeInsets.all(12), child: Text('Yüklenemedi: $_error', textAlign: TextAlign.center)),
        FilledButton(onPressed: _load, child: const Text('Tekrar dene')),
      ]));

  Widget _empty() => ListView(children: const [
        SizedBox(height: 120),
        Icon(Icons.insights_outlined, size: 48, color: Colors.white30),
        SizedBox(height: 12),
        Padding(padding: EdgeInsets.all(16), child: Text(
          'Henüz fırsat yok. Opportunity taraması çalıştırıldığında ve Search Console verisi '
          'geldiğinde burada V1/V2 karşılaştırması görünür.', textAlign: TextAlign.center,
          style: TextStyle(color: Colors.white54))),
      ]);

  Widget _caveatCard(String text) => Card(
        color: Colors.orange.withValues(alpha: 0.12),
        child: Padding(padding: const EdgeInsets.all(12),
            child: Row(children: [
              const Icon(Icons.warning_amber_outlined, color: Colors.orangeAccent, size: 18),
              const SizedBox(width: 8),
              Expanded(child: Text(text, style: const TextStyle(fontSize: 11, color: Colors.orangeAccent))),
            ])),
      );

  Widget _dim(String label, dynamic value, Color c) => Expanded(
        child: Column(children: [
          Text(value == null ? '—' : value.toString(),
              style: TextStyle(fontWeight: FontWeight.bold, color: c, fontSize: 16)),
          Text(label, style: const TextStyle(fontSize: 10, color: Colors.white54), textAlign: TextAlign.center),
        ]));

  Widget _card(Map o) {
    final rc = (o['rank_change'] ?? 0) as int;
    final related = (o['graph_context'] is Map && o['graph_context']['related_pages'] is List)
        ? (o['graph_context']['related_pages'] as List) : [];
    final missing = (o['missing_evidence'] is List) ? (o['missing_evidence'] as List) : [];
    return Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(o['target_keyword']?.toString() ?? o['target_url']?.toString() ?? o['opportunity_id'].toString(),
              style: const TextStyle(fontWeight: FontWeight.w600))),
          if (rc != 0) Container(
            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
            decoration: BoxDecoration(color: (rc > 0 ? Colors.green : Colors.red).withValues(alpha: 0.2),
                borderRadius: BorderRadius.circular(6)),
            child: Text('${rc > 0 ? '▲' : '▼'}${rc.abs()} vs V1',
                style: TextStyle(fontSize: 10, color: rc > 0 ? Colors.greenAccent : Colors.redAccent))),
        ]),
        Text('${o['opportunity_type']}', style: const TextStyle(fontSize: 11, color: Colors.white38)),
        const SizedBox(height: 10),
        Row(children: [
          _dim('Çekicilik', o['v2_attractiveness'], Colors.cyanAccent),
          _dim('Kanıt güveni', o['v2_evidence_confidence'], Colors.amberAccent),
          _dim('Bekl. etki (tahmin)', o['v2_expected_impact'], Colors.white70),
          _dim('Zorluk', o['v2_difficulty'], Colors.orangeAccent),
          _dim('V1 skor', o['v1_score'], Colors.white38),
        ]),
        const SizedBox(height: 8),
        if (o['explanation'] != null && o['explanation'].toString().isNotEmpty)
          Text(o['explanation'].toString(), style: const TextStyle(fontSize: 11, color: Colors.white54)),
        if (related.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6),
            child: Text('İlgili sayfalar: ${related.map((r) => r is Map ? r['url'] : r).join(', ')}',
                style: const TextStyle(fontSize: 10, color: Colors.white38))),
        if (missing.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6),
            child: Text('Eksik kanıt: ${missing.join(', ')}',
                style: const TextStyle(fontSize: 10, color: Colors.orangeAccent))),
      ])));
  }
}
