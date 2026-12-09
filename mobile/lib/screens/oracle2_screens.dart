import 'package:flutter/material.dart';
import '../api/services.dart';
import '../widgets/components.dart';

/// Phase 12.1 Oracle 2.0 ekranları: Radar, Focus, Missions, Simulator, Learning.
/// Hepsi gerçek backend'e bağlı; fake data yok.

// ---------------- RADAR ----------------
class OracleRadarScreen extends StatefulWidget {
  const OracleRadarScreen({super.key});
  @override
  State<OracleRadarScreen> createState() => _OracleRadarScreenState();
}

class _OracleRadarScreenState extends State<OracleRadarScreen> {
  Map<String, dynamic>? _d; bool _loading = true, _busy = false; String? _err;
  @override
  void initState() { super.initState(); _load(); }
  Future<void> _load() async {
    setState(() => _loading = true);
    try { final r = await seoApi.oracleRadar(); if (mounted) setState(() { _d = Map<String, dynamic>.from(r); _err = null; _loading = false; }); }
    catch (e) { if (mounted) setState(() { _err = '$e'; _loading = false; }); }
  }
  Future<void> _refresh() async {
    setState(() => _busy = true);
    try { final r = await seoApi.oracleRadarRefresh(); if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Üretilen ${r['generated']['created']}, doğrulanan ${r['validated']['validated']}'))); await _load(); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
    finally { if (mounted) setState(() => _busy = false); }
  }
  @override
  Widget build(BuildContext context) {
    final s = _d?['summary'] ?? {}; final acc = s['accuracy'] ?? {};
    final preds = (_d?['predictions'] as List? ?? []);
    return Scaffold(appBar: AppBar(title: const Text('Future Radar'), actions: [
      IconButton(onPressed: _busy ? null : _refresh, icon: const Icon(Icons.radar), tooltip: 'Üret + doğrula'),
      IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
    ]),
    body: _loading && _d == null ? const LoadingView() : _d == null ? ErrorView(_err ?? 'Bağlantı yok', _load)
      : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
        Row(children: [
          Expanded(child: MetricCard('Aktif tahmin', '${s['active'] ?? 0}')),
          const SizedBox(width: 8),
          Expanded(child: MetricCard('Doğrulanan', '${s['validated'] ?? 0}', valueColor: accent)),
          const SizedBox(width: 8),
          Expanded(child: MetricCard('Doğruluk', acc['status'] == 'ok' ? '${((acc['accuracy'] ?? 0) * 100).round()}%' : 'örneklem az')),
        ]),
        const SizedBox(height: 6),
        Text('Doğruluk yalnız doğrulanmış tahminlerden; örneklem <5 ise gösterilmez.', style: const TextStyle(fontSize: 11, color: Colors.white38)),
        const SizedBox(height: 10),
        if (preds.isEmpty) const EmptyState('Tahmin yok', subtitle: 'Radar (üret) ile gerçek veriden tahmin oluştur.', icon: Icons.radar),
        for (final p in preds) _predCard(Map<String, dynamic>.from(p)),
      ])));
  }
  Widget _predCard(Map<String, dynamic> p) {
    final st = p['status']?.toString() ?? '';
    final vr = p['validation_result']?.toString();
    return Card(child: Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: Text(p['statement']?.toString() ?? '', style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600))),
        StatusBadge(st, kind: st == 'VALIDATED' ? (vr == 'confirmed' ? 'ok' : 'error') : st == 'INSUFFICIENT_DATA' ? 'neutral' : 'info'),
      ]),
      const SizedBox(height: 4),
      Text('${p['type']} · güven ${((p['confidence'] ?? 0) * 100).round()}% · ufuk ${p['horizon']} · ${p['method']}', style: const TextStyle(fontSize: 11, color: Colors.white54)),
      if (vr != null) Padding(padding: const EdgeInsets.only(top: 4), child: Text('Doğrulama: $vr${p['error'] != null ? ' (${p['error']})' : ''}', style: TextStyle(fontSize: 11.5, color: vr == 'confirmed' ? accent : Colors.orangeAccent))),
    ])));
  }
}

// ---------------- FOCUS (Strategic Prioritizer) ----------------
class OracleFocusScreen extends StatefulWidget {
  const OracleFocusScreen({super.key});
  @override
  State<OracleFocusScreen> createState() => _OracleFocusScreenState();
}

class _OracleFocusScreenState extends State<OracleFocusScreen> {
  Map<String, dynamic>? _d; bool _loading = true; String? _err;
  @override
  void initState() { super.initState(); _load(); }
  Future<void> _load() async {
    setState(() => _loading = true);
    try { final r = await seoApi.oraclePriorities(); if (mounted) setState(() { _d = Map<String, dynamic>.from(r); _err = null; _loading = false; }); }
    catch (e) { if (mounted) setState(() { _err = '$e'; _loading = false; }); }
  }
  static const _groups = [
    ('DO_NOW', 'ŞİMDİ YAP', accent), ('NEXT', 'SONRAKİ', Color(0xFF5AA9FF)),
    ('DEFER', 'ERTELE', Colors.orangeAccent), ('BLOCKED', 'ENGELLİ', Colors.redAccent),
    ('DONT_DO', 'YAPMA', Colors.white38),
  ];
  @override
  Widget build(BuildContext context) {
    final f = _d?['focus'] ?? {}; final conflicts = (_d?['conflicts'] as List? ?? []);
    return Scaffold(appBar: AppBar(title: const Text('Stratejik Odak'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
    body: _loading && _d == null ? const LoadingView() : _d == null ? ErrorView(_err ?? 'Bağlantı yok', _load)
      : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
        if (conflicts.isNotEmpty) Card(color: Colors.orange.withValues(alpha: 0.12), child: Padding(padding: const EdgeInsets.all(12),
          child: Text('⚠ ${conflicts.length} çakışma: aynı URL için birden fazla öneri.', style: const TextStyle(fontSize: 12, color: Colors.orangeAccent)))),
        for (final g in _groups) ..._group(g.$1, g.$2, g.$3, (f[g.$1] as List? ?? [])),
        Padding(padding: const EdgeInsets.all(8), child: Text(_d?['note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: Colors.white38))),
      ])));
  }
  List<Widget> _group(String key, String label, Color c, List items) {
    if (items.isEmpty) return [];
    return [
      Padding(padding: const EdgeInsets.fromLTRB(4, 10, 4, 4), child: Text(label, style: TextStyle(fontWeight: FontWeight.bold, color: c, fontSize: 12, letterSpacing: 1))),
      for (final it in items) Card(child: ListTile(
        dense: true,
        leading: Icon(Icons.circle, size: 10, color: c),
        title: Text(it['title']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
        subtitle: it['explain'] != null ? Text('${it['explain']['why_now']} · Fırsat maliyeti: ${it['explain']['opportunity_cost']}', style: const TextStyle(fontSize: 11), maxLines: 2, overflow: TextOverflow.ellipsis)
          : (it['reason'] != null ? Text(it['reason'].toString(), style: const TextStyle(fontSize: 11)) : null),
        trailing: it['score'] != null ? Text('${(it['score'] as num).round()}', style: TextStyle(color: c, fontWeight: FontWeight.bold)) : null,
      )),
    ];
  }
}

// ---------------- MISSIONS ----------------
class OracleMissionsScreen extends StatefulWidget {
  const OracleMissionsScreen({super.key});
  @override
  State<OracleMissionsScreen> createState() => _OracleMissionsScreenState();
}

class _OracleMissionsScreenState extends State<OracleMissionsScreen> {
  Map<String, dynamic>? _d; bool _loading = true; String? _err;
  @override
  void initState() { super.initState(); _load(); }
  Future<void> _load() async {
    setState(() => _loading = true);
    try { final r = await seoApi.oracleMissions(); if (mounted) setState(() { _d = Map<String, dynamic>.from(r); _err = null; _loading = false; }); }
    catch (e) { if (mounted) setState(() { _err = '$e'; _loading = false; }); }
  }
  Future<void> _propose() async {
    try { await seoApi.oracleMissionPropose(); await _load(); if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Mission önerildi (DRAFT; aktive edilmedi).'))); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }
  @override
  Widget build(BuildContext context) {
    final list = (_d?['missions'] as List? ?? []); final s = _d?['summary'] ?? {};
    return Scaffold(appBar: AppBar(title: const Text('Mission Control'), actions: [
      IconButton(onPressed: _propose, icon: const Icon(Icons.add_task), tooltip: 'Mission öner'),
      IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
    ]),
    body: _loading && _d == null ? const LoadingView() : _d == null ? ErrorView(_err ?? 'Bağlantı yok', _load)
      : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12), children: [
        Row(children: [
          Expanded(child: MetricCard('Aktif', '${s['active'] ?? 0}')),
          const SizedBox(width: 8),
          Expanded(child: MetricCard('Engelli', '${s['blocked'] ?? 0}', valueColor: (s['blocked'] ?? 0) > 0 ? Colors.redAccent : null)),
          const SizedBox(width: 8),
          Expanded(child: MetricCard('Tamam', '${s['completed'] ?? 0}', valueColor: accent)),
        ]),
        const SizedBox(height: 10),
        if (list.isEmpty) const EmptyState('Mission yok', subtitle: '+ ile hedef-odaklı mission öner.', icon: Icons.flag_outlined),
        for (final m in list) _missionCard(Map<String, dynamic>.from(m)),
      ])));
  }
  Widget _missionCard(Map<String, dynamic> m) => Card(child: ListTile(
    title: Text(m['title']?.toString() ?? '', style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
    subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const SizedBox(height: 4),
      Text('Hedef: ${m['goal']}', style: const TextStyle(fontSize: 11.5, color: Colors.white54), maxLines: 1, overflow: TextOverflow.ellipsis),
      const SizedBox(height: 4),
      LinearProgressIndicator(value: ((m['progress'] ?? 0) as num) / 100, backgroundColor: Colors.white12, color: accent, minHeight: 4),
    ]),
    trailing: StatusBadge(m['status']?.toString() ?? '', kind: m['status'] == 'COMPLETED' ? 'ok' : m['status'] == 'BLOCKED' ? 'warning' : 'info'),
    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => OracleMissionDetail(m['id'].toString()))).then((_) => _load()),
  ));
}

class OracleMissionDetail extends StatefulWidget {
  final String id;
  const OracleMissionDetail(this.id, {super.key});
  @override
  State<OracleMissionDetail> createState() => _OracleMissionDetailState();
}

class _OracleMissionDetailState extends State<OracleMissionDetail> {
  Map<String, dynamic>? _m; bool _loading = true;
  @override
  void initState() { super.initState(); _load(); }
  Future<void> _load() async {
    setState(() => _loading = true);
    try { final r = await seoApi.oracleMission(widget.id); if (mounted) setState(() { _m = Map<String, dynamic>.from(r); _loading = false; }); }
    catch (_) { if (mounted) setState(() => _loading = false); }
  }
  Future<void> _op(Future Function() f) async {
    try { await f(); await _load(); } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }
  @override
  Widget build(BuildContext context) {
    final m = _m;
    return Scaffold(appBar: AppBar(title: const Text('Mission'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
    body: _loading && m == null ? const LoadingView() : m == null ? const EmptyState('Yüklenemedi')
      : ListView(padding: const EdgeInsets.all(16), children: [
        Text(m['title']?.toString() ?? '', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
        const SizedBox(height: 6),
        Wrap(spacing: 8, children: [StatusBadge(m['status']?.toString() ?? '', kind: m['status'] == 'BLOCKED' ? 'warning' : 'info'), StatusBadge('ilerleme %${(m['progress'] ?? 0).round()}')]),
        const SizedBox(height: 8),
        Text('Hedef: ${m['goal']}', style: const TextStyle(fontSize: 13)),
        const SizedBox(height: 12),
        Wrap(spacing: 8, children: [
          if (m['status'] == 'DRAFT') FilledButton(onPressed: () => _op(() => seoApi.oracleMissionTransition(widget.id, 'READY')), child: const Text('Hazır')),
          if (m['status'] == 'READY') FilledButton(onPressed: () => _op(() => seoApi.oracleMissionTransition(widget.id, 'ACTIVE')), child: const Text('Aktive et')),
          if (!['COMPLETED', 'FAILED', 'CANCELLED'].contains(m['status']))
            OutlinedButton(style: OutlinedButton.styleFrom(foregroundColor: Colors.redAccent), onPressed: () => _op(() => seoApi.oracleMissionTransition(widget.id, 'CANCELLED')), child: const Text('İptal')),
        ]),
        const SizedBox(height: 14),
        SectionCard('Görevler (${(m['tasks'] as List? ?? []).length})', [
          for (final t in (m['tasks'] as List? ?? []))
            ListTile(dense: true, contentPadding: EdgeInsets.zero,
              leading: Icon(t['status'] == 'done' ? Icons.check_circle : t['status'] == 'blocked' ? Icons.block : Icons.radio_button_unchecked,
                color: t['status'] == 'done' ? accent : t['status'] == 'blocked' ? Colors.redAccent : Colors.white38, size: 20),
              title: Text('${t['seq']}. ${t['title']}', style: const TextStyle(fontSize: 12.5)),
              subtitle: Text('${t['kind']}${(t['depends_on'] as List? ?? []).isNotEmpty ? ' · bağımlı: ${t['depends_on']}' : ''}', style: const TextStyle(fontSize: 10.5, color: Colors.white38)),
              trailing: (m['status'] == 'ACTIVE' && t['status'] == 'pending')
                ? TextButton(onPressed: () => _op(() => seoApi.oracleMissionTaskComplete(widget.id, t['id'].toString())), child: const Text('Tamamla', style: TextStyle(fontSize: 11)))
                : null),
        ]),
      ]));
  }
}

// ---------------- SIMULATOR ----------------
class OracleSimulatorScreen extends StatefulWidget {
  const OracleSimulatorScreen({super.key});
  @override
  State<OracleSimulatorScreen> createState() => _OracleSimulatorScreenState();
}

class _OracleSimulatorScreenState extends State<OracleSimulatorScreen> {
  Map<String, dynamic>? _d; bool _loading = true;
  double _hours = 20, _count = 10, _horizon = 30;
  @override
  void initState() { super.initState(); _run(); }
  Future<void> _run() async {
    setState(() => _loading = true);
    try { final r = await seoApi.oracleSimulator({'hours': _hours.round(), 'content_count': _count.round(), 'horizon_days': _horizon.round()});
      if (mounted) setState(() { _d = Map<String, dynamic>.from(r); _loading = false; }); }
    catch (_) { if (mounted) setState(() => _loading = false); }
  }
  @override
  Widget build(BuildContext context) {
    final scen = (_d?['scenarios'] as List? ?? []);
    return Scaffold(appBar: AppBar(title: const Text('Decision Simulator')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      Text('What-if: değişkenleri ayarla, senaryolar yeniden hesaplanır (deterministik; action çalıştırmaz).', style: const TextStyle(fontSize: 12, color: Colors.white54)),
      _slider('Saat', _hours, 1, 100, (v) => _hours = v),
      _slider('İçerik sayısı', _count, 1, 50, (v) => _count = v),
      _slider('Ufuk (gün)', _horizon, 7, 120, (v) => _horizon = v),
      const SizedBox(height: 8),
      FilledButton.icon(onPressed: _run, icon: const Icon(Icons.calculate), label: const Text('Simüle et')),
      const SizedBox(height: 14),
      if (_loading) const LoadingView(),
      if (_d != null) Text('Önerilen: ${_d!['recommended']} · veri kalitesi: ${_d!['data_quality']}', style: const TextStyle(fontWeight: FontWeight.bold, color: accent)),
      const SizedBox(height: 8),
      for (final s in scen) _scenCard(Map<String, dynamic>.from(s), s['key'] == _d?['recommended']),
      if (_d != null) Padding(padding: const EdgeInsets.all(8), child: Text(_d!['note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: Colors.white38))),
    ]));
  }
  Widget _slider(String label, double v, double min, double max, void Function(double) onCh) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
    Text('$label: ${v.round()}', style: const TextStyle(fontSize: 12)),
    Slider(value: v, min: min, max: max, onChanged: (x) => setState(() => onCh(x))),
  ]);
  Widget _scenCard(Map<String, dynamic> s, bool best) => Card(
    color: best ? accent.withValues(alpha: 0.1) : null,
    child: Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [Expanded(child: Text(s['name']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13))), Text('${s['score']}', style: const TextStyle(fontWeight: FontWeight.bold, color: accent))]),
      const SizedBox(height: 4),
      Text('Etki ${s['expected_impact']} (en iyi ${s['best_case']}/en kötü ${s['worst_case']}) · efor ${s['effort_score']} · risk ${s['risk']} · güven ${((s['confidence'] ?? 0) * 100).round()}%', style: const TextStyle(fontSize: 11, color: Colors.white54)),
    ])));
}

// ---------------- LEARNING / CALIBRATION ----------------
class OracleLearningScreen extends StatefulWidget {
  const OracleLearningScreen({super.key});
  @override
  State<OracleLearningScreen> createState() => _OracleLearningScreenState();
}

class _OracleLearningScreenState extends State<OracleLearningScreen> {
  Map<String, dynamic>? _d; bool _loading = true; String? _err;
  @override
  void initState() { super.initState(); _load(); }
  Future<void> _load() async {
    setState(() => _loading = true);
    try { final r = await seoApi.oracleCalibration(); if (mounted) setState(() { _d = Map<String, dynamic>.from(r); _err = null; _loading = false; }); }
    catch (e) { if (mounted) setState(() { _err = '$e'; _loading = false; }); }
  }
  @override
  Widget build(BuildContext context) {
    final d = _d; final buckets = d?['confidence_buckets'];
    return Scaffold(appBar: AppBar(title: const Text('Learning & Calibration'), actions: [IconButton(onPressed: _load, icon: const Icon(Icons.refresh))]),
    body: _loading && d == null ? const LoadingView() : d == null ? ErrorView(_err ?? 'Bağlantı yok', _load)
      : ListView(padding: const EdgeInsets.all(16), children: [
        SectionCard('Tahmin doğruluğu', [
          Text('Durum: ${d['status']}', style: const TextStyle(fontSize: 13)),
          Text('Doğrulanmış örneklem: ${d['prediction_sample']}', style: const TextStyle(fontSize: 12.5, color: Colors.white54)),
          if (d['status'] != 'ok') const Padding(padding: EdgeInsets.only(top: 6), child: Text('Yeterli doğrulanmış tahmin yok (≥5 gerekli). Dürüstçe gösterilmiyor.', style: TextStyle(fontSize: 11.5, color: Colors.orangeAccent))),
        ]),
        const SizedBox(height: 10),
        if (buckets != null) SectionCard('Confidence kalibrasyonu', [
          const Text('Bucket · tahmin · doğru · gerçek · kalibrasyon farkı', style: TextStyle(fontSize: 10.5, color: Colors.white38)),
          const SizedBox(height: 6),
          for (final e in (buckets as Map).entries)
            Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Text(
              '%${e.key}: ${e.value['count']} · ${e.value['confirmed']}✓ · gerçek ${e.value['actual_accuracy'] ?? '—'}% · gap ${e.value['calibration_gap'] ?? '—'}',
              style: const TextStyle(fontSize: 12))),
        ]),
        const SizedBox(height: 10),
        Text(d['note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: Colors.white38)),
      ]));
  }
}
