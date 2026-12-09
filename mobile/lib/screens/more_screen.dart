import 'package:flutter/material.dart';
import '../config.dart';
import '../widgets/components.dart';
import 'seo_screen.dart';
import 'settings_screen.dart';
import 'experiment_screen.dart';
import 'growth_intelligence_screen.dart';
import 'workflow_screen.dart' show AuditTab;

/// More — ikincil modüller ve bağlantı/güvenlik.
class MoreScreen extends StatelessWidget {
  const MoreScreen({super.key});
  void _push(BuildContext c, Widget w) => Navigator.push(c, MaterialPageRoute(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('More')),
      body: AnimatedBuilder(
        animation: appConfig,
        builder: (context, _) => ListView(padding: const EdgeInsets.all(12), children: [
          _tile(context, Icons.hub_outlined, 'Bağlantı & Güvenlik',
              appConfig.paired ? 'Eşleşmiş: ${appConfig.deviceName ?? 'iPhone'}' : 'Mac bağlantısı + eşleştirme',
              () => _push(context, const SettingsScreen())),
          _tile(context, Icons.insights_outlined, 'SEO Analyzer', 'Dashboard + görevler', () => _push(context, const SeoScreen())),
          _tile(context, Icons.science_outlined, 'Deney Zekâsı', 'SEO deneyleri + ölçüm + sonuç', () => _push(context, const ExperimentScreen())),
          _tile(context, Icons.trending_up_outlined, 'Büyüme Zekâsı', 'V2 fırsat skoru (4 boyut) + graph bağlam', () => _push(context, const GrowthIntelligenceScreen())),
          _tile(context, Icons.receipt_long_outlined, 'Denetim İzi', 'Audit log',
              () => _push(context, Scaffold(appBar: AppBar(title: const Text('Denetim İzi')), body: const AuditTab()))),
          const SizedBox(height: 12),
          Card(child: Padding(padding: const EdgeInsets.all(14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('ORHAN AI Command Platform', style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 6),
            Text('SEO: ${appConfig.seoBase}\nLACC: ${appConfig.laccBase}', style: const TextStyle(fontSize: 11, color: Colors.white38)),
            const SizedBox(height: 6),
            const Text('Tüm AI yereldeki Ollama ile. Dış/ücretli AI API yok. Onay gerektiren işlemler otomatik yapılmaz.',
                style: TextStyle(fontSize: 11, color: Colors.white38)),
          ]))),
        ]),
      ),
    );
  }

  Widget _tile(BuildContext c, IconData i, String t, String s, VoidCallback onTap) => Card(
        child: ListTile(
          leading: Icon(i, color: accent),
          title: Text(t, style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(s, style: const TextStyle(fontSize: 12, color: Colors.white54)),
          trailing: const Icon(Icons.chevron_right),
          onTap: onTap,
        ),
      );
}
