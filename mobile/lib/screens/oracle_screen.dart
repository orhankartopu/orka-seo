import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';
import 'oracle2_screens.dart';
import 'cognitive_screen.dart';
import 'self_model_screen.dart';
import 'autonomy_screen.dart';
import 'experience_screen.dart';
import 'behavioral_screen.dart';
import 'weakness_screen.dart';
import 'improvement_lab_screen.dart';
import 'validation_screen.dart';
import 'evolution_screen.dart';
import 'version_screen.dart';

/// Project Oracle (Phase 12) — intelligence katmanı: en iyi hamle + günün brief'i +
/// değişiklikler. Her insight kaynak tipi (observed/calculated/...) + confidence taşır.
class OracleScreen extends StatefulWidget {
  const OracleScreen({super.key});
  @override
  State<OracleScreen> createState() => _OracleScreenState();
}

const _srcColor = {
  'observed': accent, 'calculated': Color(0xFF5AA9FF), 'inferred': Colors.orangeAccent,
  'predicted': Colors.purpleAccent, 'ai_generated': Colors.pinkAccent,
};
const _catIcon = {
  'change': Icons.trending_up, 'risk': Icons.warning_amber, 'opportunity': Icons.lightbulb_outline,
  'progress': Icons.flag_outlined, 'meta': Icons.info_outline,
};

class _OracleScreenState extends State<OracleScreen> {
  Map<String, dynamic>? _ov, _brief;
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final ov = await seoApi.oracleOverview();
      final b = await seoApi.oracleBrief();
      if (mounted) setState(() { _ov = Map<String, dynamic>.from(ov); _brief = Map<String, dynamic>.from(b); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _run() async {
    setState(() => _busy = true);
    try {
      final r = await seoApi.oracleRun();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Intelligence turu: ${r['brief_headline']}')));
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
      appBar: AppBar(title: const Text('Project Oracle'), actions: [
        IconButton(onPressed: _busy ? null : _run, icon: const Icon(Icons.auto_awesome), tooltip: 'Intelligence çalıştır'),
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ov == null
          ? const LoadingView()
          : _ov == null
              ? ErrorView(_error ?? 'Oracle\'a ulaşılamadı', _load)
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final ov = _ov!;
    final b = _brief ?? {};
    final bm = b['best_move'] ?? ov['best_move'] ?? {};
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        const Icon(Icons.hub, color: accent, size: 18),
        const SizedBox(width: 8),
        Text('System Intelligence · ${ov['status'] == 'online' ? 'ONLINE' : ov['status']}',
            style: const TextStyle(fontWeight: FontWeight.bold, color: accent)),
      ]),
      const SizedBox(height: 12),
      GridView.count(
        crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10,
        children: [
          MetricCard('Önemli değişim', '${ov['important_changes'] ?? 0}', valueColor: (ov['important_changes'] ?? 0) > 0 ? Colors.orangeAccent : null),
          MetricCard('Yeni fırsat', '${ov['new_opportunities'] ?? 0}'),
          MetricCard('Aktif misyon', '${ov['active_missions'] ?? 0}'),
          MetricCard('Aktif tahmin', '${ov['active_predictions'] ?? 0}'),
        ],
      ),
      const SizedBox(height: 10),
      // Oracle 2.0 navigasyon
      SizedBox(height: 40, child: ListView(scrollDirection: Axis.horizontal, children: [
        _navChip(context, Icons.psychology, 'Cognitive', const CognitiveScreen()),
        _navChip(context, Icons.auto_graph, 'Self-Model', const SelfModelScreen()),
        _navChip(context, Icons.shield_outlined, 'Autonomy', const AutonomyScreen()),
        _navChip(context, Icons.history_edu, 'Deneyimler', const ExperienceScreen()),
        _navChip(context, Icons.alt_route, 'Davranış', const BehavioralScreen()),
        _navChip(context, Icons.troubleshoot, 'Zayıflık', const WeaknessScreen()),
        _navChip(context, Icons.science_outlined, 'Lab', const ImprovementLabScreen()),
        _navChip(context, Icons.verified_outlined, 'Doğrulama', const ValidationScreen()),
        _navChip(context, Icons.hub_outlined, 'Evrim', const EvolutionScreen()),
        _navChip(context, Icons.inventory_2_outlined, 'Sürüm', const VersionScreen()),
        _navChip(context, Icons.radar, 'Radar', const OracleRadarScreen()),
        _navChip(context, Icons.center_focus_strong, 'Odak', const OracleFocusScreen()),
        _navChip(context, Icons.flag_outlined, 'Missions', const OracleMissionsScreen()),
        _navChip(context, Icons.calculate_outlined, 'Simülatör', const OracleSimulatorScreen()),
        _navChip(context, Icons.school_outlined, 'Learning', const OracleLearningScreen()),
      ])),
      const SizedBox(height: 12),
      // YOUR NEXT BEST MOVE
      Card(color: accent.withValues(alpha: 0.1), child: Padding(padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('EN İYİ HAMLE', style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: accent, letterSpacing: 1)),
          const SizedBox(height: 6),
          Text(bm['title']?.toString() ?? '—', style: const TextStyle(fontSize: 15, fontWeight: FontWeight.bold)),
          if (bm['why'] != null) Padding(padding: const EdgeInsets.only(top: 6), child: Text('Neden: ${bm['why']}', style: const TextStyle(fontSize: 12.5))),
          if (bm['benefit'] != null) Text('Beklenen: ${bm['benefit']}', style: const TextStyle(fontSize: 12.5, color: Colors.white70)),
          if (bm['opportunity_cost'] != null) Padding(padding: const EdgeInsets.only(top: 4),
              child: Text('Fırsat maliyeti: ${bm['opportunity_cost']}', style: const TextStyle(fontSize: 11, color: Colors.white38))),
          const SizedBox(height: 6),
          Row(children: [
            if (bm['confidence'] != null) StatusBadge('güven: ${bm['confidence']}'),
            const SizedBox(width: 6),
            if (bm['source_type'] != null) _srcBadge(bm['source_type'].toString()),
          ]),
          if (bm['next_step'] != null) Padding(padding: const EdgeInsets.only(top: 8),
              child: Text('→ ${bm['next_step']}', style: const TextStyle(fontSize: 12.5, color: accent))),
        ]))),
      const SizedBox(height: 12),
      // DAILY BRIEF
      Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('GÜNÜN INTELLIGENCE BRIEF\'İ', style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: Colors.white54, letterSpacing: 1)),
        const SizedBox(height: 6),
        Text(b['headline']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
      ]))),
      const SizedBox(height: 10),
      _section('Ne değişti?', b['what_changed']),
      _section('Dikkat gerektiren', b['needs_attention']),
      _section('Yeni fırsatlar', b['new_opportunities']),
      _section('Hedef ilerleme', b['goal_progress']),
      const SizedBox(height: 8),
      Text('Veri kalitesi: ${(b['data_quality'] ?? {})['note'] ?? ''}', style: const TextStyle(fontSize: 11, color: Colors.white38)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _section(String title, dynamic insights) {
    final list = (insights as List? ?? []);
    if (list.isEmpty) return const SizedBox.shrink();
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: SectionCard(title, [
      for (final i in list)
        Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(_catIcon[i['category']] ?? Icons.circle, size: 15, color: Colors.white54),
          const SizedBox(width: 8),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(i['statement']?.toString() ?? '', style: const TextStyle(fontSize: 12.5)),
            const SizedBox(height: 3),
            Row(children: [
              _srcBadge(i['source_type']?.toString() ?? 'inferred'),
              const SizedBox(width: 6),
              Text('güven: ${i['confidence']}', style: const TextStyle(fontSize: 10, color: Colors.white38)),
            ]),
          ])),
        ])),
    ]));
  }

  Widget _navChip(BuildContext context, IconData icon, String label, Widget screen) => Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4),
        child: ActionChip(
          avatar: Icon(icon, size: 16, color: accent),
          label: Text(label, style: const TextStyle(fontSize: 12)),
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => screen)),
        ),
      );

  Widget _srcBadge(String src) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(color: (_srcColor[src] ?? Colors.white38).withValues(alpha: 0.18), borderRadius: BorderRadius.circular(4)),
        child: Text(src, style: TextStyle(fontSize: 9.5, color: _srcColor[src] ?? Colors.white54, fontWeight: FontWeight.w600)),
      );
}
