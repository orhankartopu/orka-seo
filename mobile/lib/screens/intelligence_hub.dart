import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';
import 'lacc_screen.dart';
import 'seo_screen.dart';
import 'learning_center.dart';
import 'brand_intelligence_screen.dart';
import 'strategic_decision_center.dart';
import 'proactive_command_center.dart';
import 'more_screen.dart';

/// WS6 Area B — Intelligence workspace. Knowledge Graph keşfi (GERÇEK veri) + mevcut zekâ ekranlarına geçiş.
/// Dev graph'ı tek seferde render ETMEZ; sınırlı ilişki keşfi (topic/keyword). Uydurma citation yok.
class IntelligenceHub extends StatefulWidget {
  const IntelligenceHub({super.key});
  @override
  State<IntelligenceHub> createState() => _IntelligenceHubState();
}

class _IntelligenceHubState extends State<IntelligenceHub> {
  final _ctrl = TextEditingController();
  String _mode = 'topic'; // topic | keyword
  Map? _result;
  bool _loading = false;
  String? _error;

  @override
  void dispose() { _ctrl.dispose(); super.dispose(); }

  Future<void> _explore() async {
    final q = _ctrl.text.trim();
    if (q.isEmpty) return;
    setState(() { _loading = true; _error = null; _result = null; });
    try {
      final r = _mode == 'topic' ? await seoApi.graphTopicAuthority(q) : await seoApi.graphKeywordMap(q);
      setState(() { _result = r is Map ? r : {}; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  void _push(Widget w) => Navigator.push(context, MaterialPageRoute(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Zekâ')),
      body: ListView(padding: const EdgeInsets.all(12), children: [
        SectionCard('Knowledge Graph Keşfi', [
          Row(children: [
            ChoiceChip(label: const Text('Konu'), selected: _mode == 'topic', onSelected: (_) => setState(() => _mode = 'topic')),
            const SizedBox(width: 8),
            ChoiceChip(label: const Text('Sorgu'), selected: _mode == 'keyword', onSelected: (_) => setState(() => _mode = 'keyword')),
          ]),
          const SizedBox(height: 8),
          TextField(controller: _ctrl, onSubmitted: (_) => _explore(),
            decoration: InputDecoration(hintText: _mode == 'topic' ? 'Konu adı (ör. WordPress)' : 'Sorgu (ör. wordpress seo)',
              isDense: true, suffixIcon: IconButton(icon: const Icon(Icons.search), onPressed: _explore))),
          const SizedBox(height: 10),
          if (_loading) const LoadingView()
          else if (_error != null) Text('Hata: $_error', style: const TextStyle(color: OracleColors.red, fontSize: 12))
          else if (_result != null) _resultView(_result!),
        ]),
        const SizedBox(height: 8),
        _tile(Icons.psychology_outlined, 'Stratejik Karar Merkezi', 'Strategic Brain: brief, 6-rollü tartışma, karar + proaktif gündem', () => _push(const StrategicDecisionCenter())),
        _tile(Icons.radar_outlined, 'Proaktif Komuta Merkezi', 'Scheduler: zamanlanmış tarama, olaylar, öncelikli gündem, bildirim politikası', () => _push(const ProactiveCommandCenter())),
        _tile(Icons.account_balance_outlined, 'Marka Zekâsı', 'Brand Brain: kimlik, kitle, otorite, güven seviyeleri', () => _push(const BrandIntelligenceScreen())),
        _tile(Icons.auto_awesome, 'Oracle\'a Sor (AI)', 'Yerel RAG soru-cevap + kaynak/kanıt + grounding', () => _push(const LaccScreen())),
        _tile(Icons.insights_outlined, 'SEO Analiz', 'Dashboard + içerik + görevler', () => _push(const SeoScreen())),
        _tile(Icons.school_outlined, 'Öğrenme Merkezi', 'Gerçek/sentetik deneyimler + dersler', () => _push(const LearningCenter())),
        _tile(Icons.settings_outlined, 'Bağlantı & Ayarlar', 'Mac bağlantısı, eşleştirme, diğer modüller', () => _push(const MoreScreen())),
      ]),
    );
  }

  Widget _resultView(Map r) {
    if (_mode == 'topic') {
      if (r['found'] != true) return const Text('Bu konu için graph düğümü yok (topic extraction gerekli).', style: TextStyle(color: Colors.white38, fontSize: 12));
      return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: MetricCard('Sayfa', '${r['page_count'] ?? 0}', valueColor: OracleColors.cyan)),
          Expanded(child: MetricCard('Birincil', '${r['primary_pages'] ?? 0}', valueColor: OracleColors.violet)),
          Expanded(child: MetricCard('SC ölçülen', '${r['sc_measured_pages'] ?? 0}', valueColor: OracleColors.green)),
        ]),
        const SizedBox(height: 6),
        Text(r['authority_note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.orange)),
      ]);
    }
    final pages = (r['pages'] is List) ? r['pages'] as List : [];
    final can = r['cannibalization'];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Bu sorguya yanıt veren sayfalar: ${pages.length}', style: const TextStyle(fontSize: 12, color: Colors.white70)),
      ...pages.map((p) => Text('• $p', style: const TextStyle(fontSize: 11, color: Colors.white54))),
      if (can is Map) Padding(padding: const EdgeInsets.only(top: 6), child: Row(children: [
        const Text('Cannibalization: ', style: TextStyle(fontSize: 12, color: Colors.white70)),
        StatusBadge('${can['risk_level']}'),
      ])),
      if (can == null && pages.length <= 1) const Padding(padding: EdgeInsets.only(top: 6),
          child: Text('Tek/sıfır sayfa — page boyutu yoksa karar verilemez.', style: TextStyle(fontSize: 11, color: Colors.white38))),
    ]);
  }

  Widget _tile(IconData i, String t, String s, VoidCallback onTap) => Card(child: ListTile(
        leading: Icon(i, color: accent),
        title: Text(t, style: const TextStyle(fontWeight: FontWeight.w600)),
        subtitle: Text(s, style: const TextStyle(fontSize: 12, color: Colors.white54)),
        trailing: const Icon(Icons.chevron_right), onTap: onTap,
      ));
}
