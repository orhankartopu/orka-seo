import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 15 Deneyim Merkezi — gerçek görev sonuçlarından episode + doğrulanmış ders.
/// Değerler gerçek kayıtlardan; eksik outcome başarı sayılmaz; yetersiz/çelişkili ders
/// doğrulanmış gösterilmez. Premium Dark Intelligence OS stili.
class ExperienceScreen extends StatefulWidget {
  const ExperienceScreen({super.key});
  @override
  State<ExperienceScreen> createState() => _ExperienceScreenState();
}

const _lessonLabel = {
  'new': 'Yeni', 'reviewing': 'İnceleniyor', 'validated': 'Doğrulandı',
  'insufficient_data': 'Yetersiz veri', 'contradictory': 'Çelişkili kanıt', 'archived': 'Arşivlendi',
};
const _outcomeLabel = {
  'success': 'Başarılı', 'failure': 'Başarısız', 'partial': 'Kısmi', 'unknown': 'Belirsiz', 'pending': 'Bekliyor',
};

class _ExperienceScreenState extends State<ExperienceScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _episodes = [], _lessons = [];
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.experienceOverview();
      final e = await seoApi.experienceEpisodes();
      final l = await seoApi.experienceLessons();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _episodes = (e['episodes'] as List? ?? []);
          _lessons = (l['lessons'] as List? ?? []);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _extract() async {
    setState(() => _busy = true);
    try {
      final r = await seoApi.experienceExtract();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Çıkarım: ${r['lessons_created']} yeni + ${r['lessons_updated']} güncel ders')));
      }
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _validate(String id) async {
    try {
      await seoApi.experienceValidate(id);
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Ders doğrulandı → Hafıza\'ya eklendi')));
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Doğrulanamadı: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Deneyim Merkezi'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ov == null
          ? const Center(child: CircularProgressIndicator())
          : _ov == null
              ? _errorView()
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _errorView() => Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
    const Icon(Icons.wifi_off, color: OracleColors.red, size: 34), const SizedBox(height: 10),
    Text(_error ?? 'Ulaşılamadı', textAlign: TextAlign.center), const SizedBox(height: 14),
    OracleGradientButton('Tekrar dene', icon: Icons.refresh, onPressed: _load),
  ])));

  Widget _body() {
    final ov = _ov!;
    return ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
      // Dashboard
      GridView.count(crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10, children: [
          OracleMetricCard('Toplam deneyim', ov['total_episodes'], icon: Icons.history),
          OracleMetricCard('Başarılı', ov['successful'], icon: Icons.check_circle, accentColor: OracleColors.green),
          OracleMetricCard('Başarısız', ov['failed'], icon: Icons.cancel, accentColor: OracleColors.red),
          OracleMetricCard('Doğrulanmış ders', ov['validated_lessons'], icon: Icons.verified, accentColor: OracleColors.cyan),
        ]),
      const SizedBox(height: 12),
      OracleGlassCard(child: Row(children: [
        const Expanded(child: Text('Gerçek sonuçları episode + derse çevir', style: TextStyle(fontSize: 12.5, color: OracleColors.textDim))),
        OracleGradientButton('Çıkarım', icon: Icons.auto_awesome, busy: _busy, onPressed: _busy ? null : _extract),
      ])),
      const SizedBox(height: 6),
      Text('Bekleyen doğrulama: ${ov['pending_validation']} · son: ${timeAgo(ov['last_validated'])}',
          style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 14),
      // Tabs
      Row(children: [
        _tabChip('Dersler (${_lessons.length})', 0),
        const SizedBox(width: 8),
        _tabChip('Episode (${_episodes.length})', 1),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._lessonList() else ..._episodeList(),
      const SizedBox(height: 24),
    ]);
  }

  Widget _tabChip(String label, int i) => ChoiceChip(
    label: Text(label, style: const TextStyle(fontSize: 12)),
    selected: _tab == i, onSelected: (_) => setState(() => _tab = i),
    selectedColor: OracleColors.purple.withValues(alpha: 0.25));

  List<Widget> _lessonList() {
    if (_lessons.isEmpty) {
      return [const OracleGlassCard(child: Padding(padding: EdgeInsets.all(16), child: Center(child: Text(
        'Henüz ders yok. "Çıkarım" ile gerçek sonuçlardan ders üret.', style: TextStyle(color: OracleColors.textMuted), textAlign: TextAlign.center))))];
    }
    return [for (final l in _lessons) _lessonCard(Map<String, dynamic>.from(l))];
  }

  Widget _lessonCard(Map<String, dynamic> l) {
    final status = l['validation_status']?.toString() ?? 'new';
    final ev = Map<String, dynamic>.from(l['evidence'] ?? {});
    final canValidate = status == 'reviewing' || status == 'new';
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(l['lesson']?.toString() ?? '', style: const TextStyle(fontSize: 13, color: OracleColors.text, fontWeight: FontWeight.w600))),
          const SizedBox(width: 8),
          OracleBadge(_lessonLabel[status] ?? status, kind: status),
        ]),
        const SizedBox(height: 8),
        Row(children: [
          Text('örneklem: ${l['sample_size']}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
          const SizedBox(width: 12),
          if (ev['success_rate'] != null) Text('başarı %${((ev['success_rate'] as num) * 100).round()}',
              style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
          const Spacer(),
          if (l['memory_node_id'] != null) const Icon(Icons.hub, size: 14, color: OracleColors.cyan),
        ]),
        if ((l['contradicting_evidence'] as List? ?? []).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6),
          child: Text('⚠ ${(l['contradicting_evidence'] as List).join('; ')}', style: const TextStyle(fontSize: 10.5, color: OracleColors.orange))),
        if (canValidate) Padding(padding: const EdgeInsets.only(top: 10), child: Align(alignment: Alignment.centerRight,
          child: OutlinedButton.icon(onPressed: () => _validate(l['id'].toString()),
            icon: const Icon(Icons.verified_outlined, size: 16), label: const Text('Doğrula')))),
      ])));
  }

  List<Widget> _episodeList() {
    if (_episodes.isEmpty) {
      return [const OracleGlassCard(child: Padding(padding: EdgeInsets.all(16), child: Center(child: Text(
        'Henüz episode yok. "Çıkarım" gerçek görevleri senkronlar.', style: TextStyle(color: OracleColors.textMuted)))))];
    }
    return [for (final e in _episodes) _episodeCard(Map<String, dynamic>.from(e))];
  }

  Widget _episodeCard(Map<String, dynamic> e) {
    final outcome = e['outcome']?.toString() ?? 'unknown';
    return Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
      padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(e['task']?.toString() ?? '', style: const TextStyle(fontSize: 12.5, color: OracleColors.text), maxLines: 1, overflow: TextOverflow.ellipsis)),
          OracleBadge(_outcomeLabel[outcome] ?? outcome, kind: outcome),
        ]),
        const SizedBox(height: 4),
        Text('${e['source']} · strateji: ${e['strategy']?.toString().isEmpty ?? true ? '—' : e['strategy']} · ${timeAgo(e['created_at'])}',
            style: const TextStyle(fontSize: 10.5, color: OracleColors.textMuted)),
      ])));
  }
}
