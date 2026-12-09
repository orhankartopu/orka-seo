import 'package:flutter/material.dart';
import '../api/services.dart';
import '../main.dart';

/// Review & Approval Center — iki sistemden gelen onayları telefondan yönet.
class ReviewScreen extends StatefulWidget {
  const ReviewScreen({super.key});
  @override
  State<ReviewScreen> createState() => _ReviewScreenState();
}

class _ReviewScreenState extends State<ReviewScreen> {
  Future<void> _act(String type, String id, String action) async {
    try {
      await seoApi.reviewAct(type, id, action);
      if (mounted) setState(() {});
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Review & Approval'),
        actions: [IconButton(onPressed: () => setState(() {}), icon: const Icon(Icons.refresh))],
      ),
      body: AsyncView(
        cacheKey: 'review_queue',
        load: () => seoApi.reviewQueue(),
        builder: (d) {
          final items = (d['items'] as List?) ?? [];
          if (items.isEmpty) {
            return const Center(child: Text('Onay bekleyen yok.', style: TextStyle(color: Colors.white38)));
          }
          return RefreshIndicator(
            onRefresh: () async => setState(() {}),
            child: ListView.builder(
              padding: const EdgeInsets.all(12),
              itemCount: items.length,
              itemBuilder: (_, i) {
                final it = items[i];
                final type = it['type']?.toString() ?? '';
                final id = it['ref_id']?.toString() ?? '';
                return Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Row(children: [
                        Chip(label: Text(type), visualDensity: VisualDensity.compact),
                        const SizedBox(width: 8),
                        Expanded(child: Text(it['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w600))),
                      ]),
                      const SizedBox(height: 4),
                      Text(it['detail']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: Colors.white54)),
                      const SizedBox(height: 8),
                      Row(children: [
                        FilledButton(onPressed: () => _act(type, id, 'approve'), child: const Text('Onayla')),
                        const SizedBox(width: 8),
                        OutlinedButton(onPressed: () => _act(type, id, 'reject'), child: const Text('Reddet')),
                        const SizedBox(width: 8),
                        TextButton(onPressed: () => _act(type, id, 'defer'), child: const Text('Ertele')),
                      ]),
                    ]),
                  ),
                );
              },
            ),
          );
        },
      ),
    );
  }
}
