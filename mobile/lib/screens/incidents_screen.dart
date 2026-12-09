import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';

/// Incident / arıza geçmişi — gözlenen gerçek olaylar (servis kapalı, bağlantı,
/// Ollama, DB). Sır tutulmaz. Açık/çözülmüş durum + süre.
class IncidentsScreen extends StatefulWidget {
  const IncidentsScreen({super.key});
  @override
  State<IncidentsScreen> createState() => _IncidentsScreenState();
}

class _IncidentsScreenState extends State<IncidentsScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final d = await seoApi.incidents();
      if (mounted) setState(() { _data = Map<String, dynamic>.from(d); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  static const _srcNames = {
    'lacc': 'Control Center', 'ollama': 'Ollama', 'database': 'Veritabanı', 'disk': 'Disk',
    'auth': 'Kimlik', 'workflow': 'Workflow', 'agent': 'Agent', 'backup': 'Yedek', 'network': 'Ağ',
  };
  static const _evNames = {
    'service_unavailable': 'Servis erişilemiyor', 'integrity_error': 'Bütünlük hatası',
    'low_disk': 'Disk düşük', 'connection_restored': 'Bağlantı geri geldi',
  };

  @override
  Widget build(BuildContext context) {
    final items = (_data?['incidents'] as List? ?? []);
    final s = _data?['summary'] ?? {};
    return Scaffold(
      appBar: AppBar(title: const Text('Olay Geçmişi'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
      body: _loading && _data == null
          ? const LoadingView()
          : _data == null
              ? ErrorView(_error ?? 'Bağlantı yok', _load)
              : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
                  Row(children: [
                    Expanded(child: MetricCard('Açık olay', '${s['open'] ?? 0}', valueColor: (s['open'] ?? 0) > 0 ? Colors.orangeAccent : null)),
                    const SizedBox(width: 10),
                    Expanded(child: MetricCard('Kritik', '${s['open_critical'] ?? 0}', valueColor: (s['open_critical'] ?? 0) > 0 ? Colors.redAccent : null)),
                    const SizedBox(width: 10),
                    Expanded(child: MetricCard('Toplam', '${s['total'] ?? 0}')),
                  ]),
                  const SizedBox(height: 12),
                  if (items.isEmpty) const EmptyState('Olay kaydı yok', subtitle: 'Servis sorunları burada otomatik kaydedilir.', icon: Icons.history),
                  for (final i in items) _card(Map<String, dynamic>.from(i)),
                ])),
    );
  }

  Widget _card(Map<String, dynamic> i) {
    final resolved = i['status'] == 'resolved';
    final dur = i['duration_sec'];
    return Card(child: ListTile(
      leading: Icon(resolved ? Icons.check_circle_outline : Icons.error_outline,
          color: resolved ? accent : statusColor(i['severity']?.toString())),
      title: Text('${_srcNames[i['source']] ?? i['source']} · ${_evNames[i['event']] ?? i['event']}',
          style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (i['detail'] != null && i['detail'].toString().isNotEmpty)
          Text(i['detail'].toString(), style: const TextStyle(fontSize: 11.5), maxLines: 2, overflow: TextOverflow.ellipsis),
        const SizedBox(height: 4),
        Row(children: [
          StatusBadge(resolved ? 'çözüldü' : 'açık', kind: resolved ? 'ok' : i['severity']?.toString()),
          const SizedBox(width: 8),
          Text('${timeAgo(i['opened_at']?.toString())} önce${dur != null ? ' · ${dur}s sürdü' : ''}',
              style: const TextStyle(fontSize: 11, color: Colors.white38)),
        ]),
      ]),
    ));
  }
}
