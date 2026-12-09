import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 29 Stage 6 — Experiment Intelligence.
/// Gerçek deney kayıtları; sonuç/çalışma türü/nedensellik ve veri yeterliliği açıkça gösterilir.
/// Ölçülmeyen metrik başarı sayılmaz (NOT_MEASURED / INSUFFICIENT_DATA). Salt-okunur görünüm.
class ExperimentScreen extends StatefulWidget {
  const ExperimentScreen({super.key});
  @override
  State<ExperimentScreen> createState() => _ExperimentScreenState();
}

const _outcomeColor = {
  'POSITIVE': Colors.greenAccent, 'NEGATIVE': Colors.redAccent, 'NEUTRAL': Colors.amberAccent,
  'INCONCLUSIVE': Colors.white54, 'INSUFFICIENT_DATA': Colors.orangeAccent,
};
const _studyLabel = {
  'RANDOMIZED_CONTROLLED': 'RCT', 'MATCHED_CONTROL': 'Eşleştirilmiş kontrol',
  'OBSERVATIONAL_BEFORE_AFTER': 'Gözlemsel (önce/sonra)',
};

class _ExperimentScreenState extends State<ExperimentScreen> {
  List<dynamic> _items = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.experimentsList();
      if (mounted) setState(() { _items = (r['experiments'] as List? ?? []); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = e.toString(); _loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Deney Zekâsı')),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null
                ? ListView(children: [Padding(padding: const EdgeInsets.all(24), child: Text('Hata: $_error'))])
                : _items.isEmpty
                    ? ListView(children: const [Padding(padding: EdgeInsets.all(24),
                        child: Text('Henüz deney yok. Deney tasarlamak gerçek sitede değişiklik yapmaz; '
                            'ölçüm Search Console verisine dayanır.', style: TextStyle(color: Colors.white54)))])
                    : ListView.builder(
                        padding: const EdgeInsets.all(12),
                        itemCount: _items.length,
                        itemBuilder: (_, i) => _card(Map<String, dynamic>.from(_items[i])),
                      ),
      ),
    );
  }

  Widget _card(Map<String, dynamic> e) {
    final ev = e['latest_evaluation'] as Map?;
    final outcome = ev?['outcome']?.toString() ?? 'NOT_MEASURED';
    final color = _outcomeColor[outcome] ?? Colors.white38;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(e['name']?.toString() ?? e['id'].toString(),
                style: const TextStyle(fontWeight: FontWeight.w600))),
            Container(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(color: color.withValues(alpha: 0.18), borderRadius: BorderRadius.circular(6)),
                child: Text(outcome, style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.w700))),
          ]),
          const SizedBox(height: 6),
          Text(e['hypothesis']?.toString() ?? '', style: const TextStyle(fontSize: 12.5, color: Colors.white70)),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 4, children: [
            _chip('Durum', e['lifecycle_status']?.toString() ?? '-'),
            _chip('Çalışma', _studyLabel[e['study_type']] ?? (e['study_type']?.toString() ?? 'belirsiz')),
            _chip('Kontrol', (e['has_control'] == 1 || e['has_control'] == true) ? 'var' : 'yok'),
            if (ev?['causality_class'] != null) _chip('Nedensellik', ev!['causality_class'].toString()),
            if (ev?['confidence'] != null) _chip('Güven', ev!['confidence'].toString()),
            if (e['is_seeded'] == 1 || e['is_seeded'] == true) _chip('Tür', 'SENTETİK'),
          ]),
          const SizedBox(height: 6),
          Text('oluşturma: ${timeAgo(e['created_at']?.toString() ?? '')}',
              style: const TextStyle(fontSize: 11, color: Colors.white38)),
        ]),
      ),
    );
  }

  Widget _chip(String k, String v) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
        decoration: BoxDecoration(color: Colors.white10, borderRadius: BorderRadius.circular(6)),
        child: Text('$k: $v', style: const TextStyle(fontSize: 11, color: Colors.white70)),
      );
}
