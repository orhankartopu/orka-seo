import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';

/// WS6 Area E — Learning Center. GERÇEK ve SENTETİK (seeded) deneyimler AYRI etiketlenir.
/// real_world_learning_proven dürüstçe gösterilir. Sıfır gerçek deneyim varsa açıkça belirtilir.
class LearningCenter extends StatefulWidget {
  const LearningCenter({super.key});
  @override
  State<LearningCenter> createState() => _LearningCenterState();
}

class _LearningCenterState extends State<LearningCenter> {
  Map? _status;
  List<dynamic> _episodes = [];
  List<dynamic> _lessons = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final results = await Future.wait([
        seoApi.learningStatus().catchError((_) => <String, dynamic>{}),
        seoApi.experienceRecords(limit: 100).catchError((_) => <String, dynamic>{}),
        seoApi.lessons().catchError((_) => <String, dynamic>{}),
      ]);
      final st = results[0] is Map ? results[0] as Map : {};
      final ep = results[1];
      final ls = results[2];
      setState(() {
        _status = st;
        _episodes = (ep is Map && ep['episodes'] is List) ? ep['episodes'] as List
            : (ep is Map && ep['records'] is List) ? ep['records'] as List : (ep is List ? ep : []);
        _lessons = (ls is Map && ls['lessons'] is List) ? ls['lessons'] as List : (ls is List ? ls : []);
        _loading = false;
      });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Öğrenme Merkezi')),
      body: _loading ? const LoadingView() : _error != null ? ErrorView('Yüklenemedi: $_error', _load)
          : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
              _proofCard(),
              _countsCard(),
              SectionCard('Deneyimler (${_episodes.length})', _episodes.isEmpty
                  ? [const Text('Henüz deneyim kaydı yok.', style: TextStyle(color: Colors.white38, fontSize: 12))]
                  : _episodes.take(20).map((e) => _episodeRow(e as Map)).toList()),
              SectionCard('Dersler (${_lessons.length})', _lessons.isEmpty
                  ? [const Text('Henüz ders üretilmedi.', style: TextStyle(color: Colors.white38, fontSize: 12))]
                  : _lessons.take(20).map((l) => _lessonRow(l as Map)).toList()),
            ])),
    );
  }

  Widget _proofCard() {
    final proven = _status?['real_world_learning_proven'] == true;
    return Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Icon(proven ? Icons.verified : Icons.info_outline, color: proven ? OracleColors.green : OracleColors.orange, size: 18),
        const SizedBox(width: 8),
        const Text('Gerçek-dünya öğrenmesi', style: TextStyle(fontWeight: FontWeight.bold)),
      ]),
      const SizedBox(height: 6),
      Text(proven ? 'KANITLANDI' : 'KANITLANMADI',
          style: TextStyle(color: proven ? OracleColors.green : OracleColors.orange, fontWeight: FontWeight.bold)),
      const SizedBox(height: 4),
      const Text('Mekanizma hazır; ancak gerçek SEO müdahalesi + sonuç ölçümü olmadan gerçek öğrenme kanıtlanamaz. '
          'Sentetik (seeded) veriler gerçek öğrenme sayılmaz.', style: TextStyle(fontSize: 11, color: Colors.white54)),
    ])));
  }

  Widget _countsCard() {
    final real = _episodes.where((e) => e is Map && (e['is_seeded'] == 0 || e['is_seeded'] == false)).length;
    final seeded = _episodes.length - real;
    return Row(children: [
      Expanded(child: MetricCard('Gerçek deneyim', '$real', valueColor: OracleColors.green)),
      Expanded(child: MetricCard('Sentetik (seeded)', '$seeded', valueColor: OracleColors.violet)),
      Expanded(child: MetricCard('Ders', '${_lessons.length}', valueColor: OracleColors.cyan)),
    ]);
  }

  Widget _episodeRow(Map e) {
    final seeded = e['is_seeded'] == 1 || e['is_seeded'] == true;
    return Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
      Expanded(child: Text('${e['experience_type'] ?? e['outcome'] ?? '—'}', style: const TextStyle(fontSize: 12, color: Colors.white70))),
      StatusBadge(seeded ? 'SENTETİK' : 'GERÇEK', kind: seeded ? 'warning' : 'success'),
    ]));
  }

  Widget _lessonRow(Map l) => Padding(padding: const EdgeInsets.symmetric(vertical: 3), child: Row(children: [
        Expanded(child: Text('${l['pattern'] ?? l['lesson_type'] ?? l['id'] ?? '—'}', style: const TextStyle(fontSize: 12, color: Colors.white70), maxLines: 1, overflow: TextOverflow.ellipsis)),
        if (l['status'] != null) StatusBadge(l['status'].toString()),
      ]));
}
