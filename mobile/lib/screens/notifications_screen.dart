import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';

/// Notification & Event Center — gerçek backend event'leri. Kategori filtresi,
/// okundu işaretleme, deep-link. UI'da sahte bildirim üretilmez.
class NotificationsScreen extends StatefulWidget {
  final void Function(String section)? onNavigate;
  const NotificationsScreen({super.key, this.onNavigate});
  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

const _catNames = {
  'system': 'Sistem', 'ai': 'AI', 'seo': 'SEO', 'growth': 'Growth', 'workflow': 'Workflow',
  'bridge': 'Köprü', 'approval': 'Onay', 'security': 'Güvenlik', 'backup': 'Yedek', 'error': 'Hata',
};
const _refToSection = {
  'workflow': 'workflows', 'cross_task': 'operations', 'review': 'approvals',
  'opportunity': 'growth', 'experiment': 'growth', 'seo_task': 'approvals',
};

class _NotificationsScreenState extends State<NotificationsScreen> {
  List<dynamic>? _items;
  bool _loading = true;
  String? _error;
  String _filter = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.notifications();
      final items = r is Map ? (r['items'] ?? r['notifications'] ?? []) : (r ?? []);
      if (mounted) setState(() { _items = items as List; _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _read(String id) async {
    try { await seoApi.markNotifRead(id); _load(); } catch (_) {}
  }

  Future<void> _readAll() async {
    try { await seoApi.markAllRead(); _load(); } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final items = (_items ?? []).where((n) => _filter.isEmpty || n['category'] == _filter).toList();
    final cats = {for (final n in (_items ?? [])) n['category']?.toString() ?? 'system'}.toList()..sort();
    final unread = (_items ?? []).where((n) => n['read'] == 0 || n['read'] == false).length;
    return Scaffold(
      appBar: AppBar(
        title: Text('Bildirimler${unread > 0 ? ' ($unread)' : ''}'),
        actions: [
          if (unread > 0) TextButton(onPressed: _readAll, child: const Text('Tümünü oku')),
          IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
        ],
      ),
      body: _loading && _items == null
          ? const LoadingView()
          : _items == null
              ? ErrorView(_error ?? 'Bağlantı yok', _load)
              : Column(children: [
                  SizedBox(
                    height: 48,
                    child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 8), children: [
                      Padding(padding: const EdgeInsets.all(6),
                          child: ChoiceChip(label: const Text('Tümü'), selected: _filter == '', onSelected: (_) => setState(() => _filter = ''))),
                      for (final c in cats)
                        Padding(padding: const EdgeInsets.all(6),
                            child: ChoiceChip(label: Text(_catNames[c] ?? c), selected: _filter == c, onSelected: (_) => setState(() => _filter = c))),
                    ]),
                  ),
                  Expanded(
                    child: RefreshIndicator(
                      onRefresh: _load,
                      child: items.isEmpty
                          ? ListView(children: const [SizedBox(height: 120), EmptyState('Bildirim yok', icon: Icons.notifications_none)])
                          : ListView.builder(
                              padding: const EdgeInsets.all(8),
                              itemCount: items.length,
                              itemBuilder: (_, i) => _card(Map<String, dynamic>.from(items[i])),
                            ),
                    ),
                  ),
                ]),
    );
  }

  Widget _card(Map<String, dynamic> n) {
    final unread = n['read'] == 0 || n['read'] == false;
    final section = _refToSection[n['ref_type']?.toString()];
    return Card(
      color: unread ? null : cardBg.withValues(alpha: 0.5),
      child: ListTile(
        leading: Icon(Icons.circle, size: 10, color: statusColor(n['priority']?.toString())),
        title: Text(n['title']?.toString() ?? '', style: TextStyle(fontSize: 13.5, fontWeight: unread ? FontWeight.w600 : FontWeight.normal)),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (n['detail'] != null) Text(n['detail'].toString(), style: const TextStyle(fontSize: 12), maxLines: 2, overflow: TextOverflow.ellipsis),
          const SizedBox(height: 4),
          Row(children: [
            StatusBadge(_catNames[n['category']] ?? n['category']?.toString() ?? '', kind: n['priority']?.toString()),
            const SizedBox(width: 8),
            Text(timeAgo(n['created_at']?.toString()), style: const TextStyle(fontSize: 11, color: Colors.white38)),
          ]),
        ]),
        trailing: section != null && widget.onNavigate != null
            ? IconButton(icon: const Icon(Icons.open_in_new, size: 18), onPressed: () => widget.onNavigate!(section))
            : null,
        onTap: () { if (unread) _read(n['id'].toString()); },
      ),
    );
  }
}
