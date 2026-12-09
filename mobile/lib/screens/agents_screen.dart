import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';

/// Agent Control Center — gerçek ajanları listeler, son çalışmalarını gösterir,
/// ajan çalıştırır ve çalışma sonucunu görüntüler. Sequential (tek seferde bir ajan).
class AgentsScreen extends StatefulWidget {
  const AgentsScreen({super.key});
  @override
  State<AgentsScreen> createState() => _AgentsScreenState();
}

class _AgentsScreenState extends State<AgentsScreen> {
  List<dynamic>? _agents;
  List<dynamic> _runs = [];
  bool _loading = true;
  String? _error;
  String? _running; // şu an çalışan ajan key'i (sequential)

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final a = await seoApi.agents();
      final r = await seoApi.agentRuns();
      if (mounted) {
        setState(() {
          _agents = a as List;
          _runs = r as List;
          _error = null;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Map<String, dynamic>? _lastRun(String key) {
    for (final r in _runs) {
      if (r['agent_key'] == key) return Map<String, dynamic>.from(r);
    }
    return null;
  }

  Future<void> _run(String key, String name) async {
    if (_running != null) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Bir ajan zaten çalışıyor (sequential).')));
      return;
    }
    final ctrl = TextEditingController();
    final task = await showDialog<String>(
      context: context,
      builder: (_) => AlertDialog(
        title: Text('$name çalıştır'),
        content: TextField(controller: ctrl, autofocus: true, decoration: const InputDecoration(hintText: 'Görev / talimat')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Vazgeç')),
          FilledButton(onPressed: () => Navigator.pop(context, ctrl.text.trim()), child: const Text('Çalıştır')),
        ],
      ),
    );
    if (task == null || task.isEmpty) return;
    setState(() => _running = key);
    try {
      final r = await seoApi.runAgent(key, task);
      if (mounted) {
        _showResult(name, Map<String, dynamic>.from(r));
        await _load();
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _running = null);
    }
  }

  void _showResult(String name, Map<String, dynamic> r) {
    showModalBottomSheet(
      context: context, isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(
        expand: false, initialChildSize: 0.6, maxChildSize: 0.9,
        builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(16), children: [
          Text(name, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          if (r['routed_to'] != null) StatusBadge('yönlendirildi: ${r['routed_to']}', kind: 'ok'),
          const SizedBox(height: 12),
          const Text('Çıktı', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 6),
          SelectableText((r['output'] ?? r['result'] ?? r['error'] ?? 'Sonuç yok').toString(),
              style: const TextStyle(fontSize: 13, height: 1.4)),
          const SizedBox(height: 24),
        ]),
      ),
    );
  }

  void _openRun(Map<String, dynamic> run) {
    showModalBottomSheet(
      context: context, isScrollControlled: true,
      builder: (_) => DraggableScrollableSheet(
        expand: false, initialChildSize: 0.55, maxChildSize: 0.9,
        builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(16), children: [
          Text(run['agent_key']?.toString() ?? 'Çalışma', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
          Text(run['id']?.toString() ?? '', style: const TextStyle(color: Colors.white38, fontFamily: 'monospace', fontSize: 11)),
          const SizedBox(height: 10),
          Wrap(spacing: 8, children: [
            StatusBadge(run['status']?.toString() ?? '', kind: run['status']?.toString()),
            if (run['model'] != null) StatusBadge(run['model'].toString()),
            if (run['duration_ms'] != null) StatusBadge('${run['duration_ms']} ms'),
          ]),
          const SizedBox(height: 12),
          _detail('Görev', run['task']?.toString()),
          _detail('Başlangıç', run['created_at']?.toString()),
          if (run['error'] != null) _detail('Hata', run['error']?.toString()),
          const SizedBox(height: 8),
          const Text('Çıktı', style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 6),
          SelectableText((run['output'] ?? 'Çıktı yok').toString(), style: const TextStyle(fontSize: 13, height: 1.4)),
          const SizedBox(height: 24),
        ]),
      ),
    );
  }

  Widget _detail(String k, String? v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(k, style: const TextStyle(color: Colors.white54, fontSize: 11)),
          Text(v ?? '—', style: const TextStyle(fontSize: 13)),
        ]),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Agent Control Center'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _agents == null
          ? const LoadingView()
          : _agents == null
              ? ErrorView(_error ?? 'Bağlantı yok', _load)
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(padding: const EdgeInsets.all(12), children: [
                    if (_running != null)
                      Padding(padding: const EdgeInsets.all(8),
                          child: Row(children: [
                            const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                            const SizedBox(width: 10),
                            Text('$_running çalışıyor…', style: const TextStyle(color: accent)),
                          ])),
                    for (final a in _agents!) _agentCard(Map<String, dynamic>.from(a)),
                    const SizedBox(height: 12),
                    const Padding(padding: EdgeInsets.all(8),
                        child: Text('Çalışma geçmişi', style: TextStyle(fontWeight: FontWeight.bold))),
                    for (final r in _runs.take(20))
                      Card(child: ListTile(
                        dense: true,
                        title: Text(r['agent_key']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
                        subtitle: Text((r['task'] ?? '').toString(), maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 11)),
                        trailing: StatusBadge(r['status']?.toString() ?? '', kind: r['status']?.toString()),
                        onTap: () => _openRun(Map<String, dynamic>.from(r)),
                      )),
                  ]),
                ),
    );
  }

  Widget _agentCard(Map<String, dynamic> a) {
    final key = a['key']?.toString() ?? '';
    final name = a['name']?.toString() ?? key;
    final last = _lastRun(key);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const Icon(Icons.smart_toy_outlined, size: 18, color: accent),
            const SizedBox(width: 8),
            Expanded(child: Text(name, style: const TextStyle(fontWeight: FontWeight.bold))),
            FilledButton(
              style: FilledButton.styleFrom(visualDensity: VisualDensity.compact),
              onPressed: _running == null ? () => _run(key, name) : null,
              child: const Text('Çalıştır'),
            ),
          ]),
          if (a['role'] != null)
            Padding(padding: const EdgeInsets.only(top: 4),
                child: Text(a['role'].toString(), style: const TextStyle(fontSize: 11.5, color: Colors.white54))),
          if (last != null)
            Padding(padding: const EdgeInsets.only(top: 6),
                child: Row(children: [
                  StatusBadge('son: ${last['status']}', kind: last['status']?.toString()),
                  const SizedBox(width: 8),
                  Text(timeAgo(last['created_at']?.toString()), style: const TextStyle(fontSize: 11, color: Colors.white38)),
                ])),
        ]),
      ),
    );
  }
}
