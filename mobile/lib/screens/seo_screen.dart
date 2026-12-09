import 'package:flutter/material.dart';
import '../api/services.dart';
import '../main.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';

/// Phase 15.1 SEO Analitik (premium). Gerçek backend verisi; uydurma trend/grafik yok.
/// Zaman serisi verisi yoksa dürüstçe belirtilir. Turuncu=SEO riski, yeşil=iyileşme.
class SeoScreen extends StatefulWidget {
  const SeoScreen({super.key});
  @override
  State<SeoScreen> createState() => _SeoScreenState();
}

class _SeoScreenState extends State<SeoScreen> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('SEO Analitik'),
        bottom: TabBarWrapper(index: _tab, onChanged: (i) => setState(() => _tab = i), tabs: const ['Gösterge', 'Görevler']),
        actions: [IconButton(onPressed: () => setState(() {}), icon: const Icon(Icons.refresh))],
      ),
      body: _tab == 0 ? _dashboard() : _tasks(),
    );
  }

  Widget _dashboard() => AsyncView(
        load: () => seoApi.overview(),
        builder: (d) {
          final k = d['kpis'] ?? {};
          final h = d['health'] ?? {};
          final score = (h['score'] as num?)?.toDouble();
          final scoreColor = score == null ? OracleColors.textMuted
              : score >= 70 ? OracleColors.green : score >= 40 ? OracleColors.orange : OracleColors.red;
          return ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
            // SEO Sağlık Skoru — premium gauge
            OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                const Icon(Icons.health_and_safety_outlined, size: 18, color: OracleColors.violet),
                const SizedBox(width: 8),
                const Text('SEO Sağlık Skoru', style: TextStyle(fontWeight: FontWeight.w700, color: OracleColors.text)),
                const Spacer(),
                score == null ? const Text('Ölçülmedi', style: TextStyle(color: OracleColors.textMuted, fontWeight: FontWeight.w600))
                    : OracleAnimatedCounter(value: score, suffix: ' / 100', color: scoreColor, fontSize: 20),
              ]),
              const SizedBox(height: 12),
              OracleProgressBar((score ?? 0) / 100, color: scoreColor, height: 10),
            ])),
            const SizedBox(height: 12),
            // Ana metrikler (animasyonlu)
            GridView.count(crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
              childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10, children: [
                OracleMetricCard('Tıklama', k['clicks'] as num?, icon: Icons.touch_app),
                OracleMetricCard('Gösterim', k['impressions'] as num?, icon: Icons.visibility, accentColor: OracleColors.cyan),
                OracleMetricCard('Ort. konum', k['avg_position'] as num?, icon: Icons.format_list_numbered, accentColor: OracleColors.violet),
                OracleMetricCard('Taranan sayfa', k['crawled_pages'] as num?, icon: Icons.travel_explore, accentColor: OracleColors.teal),
              ]),
            const SizedBox(height: 14),
            const OracleSectionHeader('Anahtar Kelime Dağılımı', icon: Icons.bar_chart),
            _keywordChart(),
          ]);
        },
      );

  Widget _keywordChart() => AsyncView(
        load: () => seoApi.keywordsTop(),
        emptyText: 'Anahtar kelime verisi yok.',
        isEmpty: (d) => (d is List ? d : (d['queries'] ?? d['rows'] ?? [])).isEmpty,
        builder: (d) {
          final rows = (d is List ? d : (d['queries'] ?? d['rows'] ?? [])) as List;
          final items = rows.take(8).map((r) {
            final m = Map<String, dynamic>.from(r as Map);
            final label = (m['query'] ?? m['keyword'] ?? m['term'] ?? '—').toString();
            final val = (m['clicks'] ?? m['impressions'] ?? m['count'] ?? 0) as num;
            return (label, val);
          }).toList();
          final maxV = items.isEmpty ? 1 : items.map((e) => e.$2).reduce((a, b) => a > b ? a : b);
          return OracleGlassCard(child: Column(children: [
            for (final it in items) Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
              SizedBox(width: 110, child: Text(it.$1, style: const TextStyle(fontSize: 11, color: OracleColors.textDim), maxLines: 1, overflow: TextOverflow.ellipsis)),
              Expanded(child: OracleProgressBar(maxV == 0 ? 0 : it.$2 / maxV, color: OracleColors.purple, height: 8)),
              const SizedBox(width: 8),
              SizedBox(width: 44, child: Text('${it.$2}', style: const TextStyle(fontSize: 11, color: OracleColors.text), textAlign: TextAlign.right)),
            ])),
            const SizedBox(height: 6),
            const Text('Gerçek Search Console verisi (tıklama/gösterim). Zaman-serisi trend için tarih-bazlı export gerekir.',
                style: TextStyle(fontSize: 10, color: OracleColors.textMuted)),
          ]));
        },
      );

  Widget _tasks() => AsyncView(
        load: () => seoApi.tasks(),
        builder: (list) {
          final tasks = (list as List).where((t) => t['status'] != 'completed' && t['status'] != 'rejected').toList();
          if (tasks.isEmpty) return const Center(child: Text('Açık görev yok.', style: TextStyle(color: OracleColors.textMuted)));
          return ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
            for (final t in tasks) Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
              padding: const EdgeInsets.all(12), child: Row(children: [
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(t['title']?.toString() ?? '', style: const TextStyle(fontSize: 13, color: OracleColors.text)),
                  const SizedBox(height: 3),
                  Text('Öncelik ${t['priority']} · ${t['status']}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
                ])),
                IconButton(icon: const Icon(Icons.check_circle_outline, color: OracleColors.green), tooltip: 'Onayla',
                  onPressed: () => _setStatus(t['id'].toString(), 'completed')),
                IconButton(icon: const Icon(Icons.cancel_outlined, color: OracleColors.red), tooltip: 'Reddet',
                  onPressed: () => _setStatus(t['id'].toString(), 'rejected')),
              ]))),
          ]);
        },
      );

  Future<void> _setStatus(String id, String status) async {
    try {
      await seoApi.setTaskStatus(id, status);
      if (mounted) setState(() {});
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    }
  }
}

/// Basit tab başlığı (TabController gerektirmeden).
class TabBarWrapper extends StatelessWidget implements PreferredSizeWidget {
  final int index;
  final ValueChanged<int> onChanged;
  final List<String> tabs;
  const TabBarWrapper({super.key, required this.index, required this.onChanged, required this.tabs});

  @override
  Size get preferredSize => const Size.fromHeight(44);

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(children: [
        for (int i = 0; i < tabs.length; i++)
          Padding(padding: const EdgeInsets.all(6), child: ChoiceChip(
            label: Text(tabs[i]), selected: index == i,
            selectedColor: OracleColors.purple.withValues(alpha: 0.3), onSelected: (_) => onChanged(i))),
      ]),
    );
  }
}
