import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 20 Doğrulama & Benchmark Merkezi — Phase 19 kod adaylarını bağımsız statik + güvenlik
/// taramasından geçirir. Bu ortamda güvenli OS sandbox YOK → dinamik testler dürüstçe BLOCKED;
/// "çalışıyor" kanıtlanmaz. Uydurma metrik/başarı oranı gösterilmez. VALIDATION_PASSED ≠ merge.
class ValidationScreen extends StatefulWidget {
  const ValidationScreen({super.key});
  @override
  State<ValidationScreen> createState() => _ValidationScreenState();
}

const _vStatusLabel = {
  'QUEUED': 'Sırada', 'PRECHECK': 'Önkontrol', 'SECURITY_CHECK': 'Güvenlik', 'ENVIRONMENT_CHECK': 'Ortam',
  'TEST_PLAN': 'Test planı', 'BASELINE_CAPTURE': 'Baseline', 'TEST_EXECUTION': 'Test', 'REGRESSION_CHECK': 'Regresyon',
  'BENCHMARK': 'Benchmark', 'RESULT_ANALYSIS': 'Analiz', 'VALIDATION_PASSED': 'Geçti',
  'VALIDATION_FAILED': 'Başarısız', 'VALIDATION_BLOCKED': 'Bloke', 'VALIDATION_INCONCLUSIVE': 'Yetersiz', 'CANCELLED': 'İptal',
};
const _vStatusKind = {
  'VALIDATION_PASSED': 'success', 'VALIDATION_FAILED': 'error', 'VALIDATION_BLOCKED': 'warning',
  'VALIDATION_INCONCLUSIVE': 'muted', 'CANCELLED': 'muted',
};
const _eligible = {'GENERATED', 'STATIC_REVIEW', 'REVIEW_REQUIRED', 'ACCEPTED_FOR_VALIDATION'};

class _ValidationScreenState extends State<ValidationScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _runs = [], _candidates = [];
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.validationOverview();
      final r = await seoApi.validationRuns();
      final s = await seoApi.labSessions();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _runs = (r['validations'] as List? ?? []);
          _candidates = (s['sessions'] as List? ?? []).where((x) => _eligible.contains(x['status'])).toList();
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _startValidation(String sessionId) async {
    setState(() => _busy = true);
    try {
      final c = Map<String, dynamic>.from(await seoApi.validationCreate(sessionId));
      await seoApi.validationRun(c['id']);  // tüm hattı çalıştır
      await _load();
      if (mounted) { setState(() => _tab = 0); _goDetail(c['id']); }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _goDetail(String vid) {
    Navigator.push(context, MaterialPageRoute(builder: (_) => ValidationDetailScreen(validationId: vid)))
        .then((_) => _load());
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Doğrulama & Benchmark'), actions: [
        IconButton(onPressed: _loading ? null : _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ov == null
          ? const Center(child: CircularProgressIndicator())
          : _ov == null
              ? ListView(padding: const EdgeInsets.all(16), children: [
                  const SizedBox(height: 80),
                  Icon(Icons.error_outline, color: OracleColors.red, size: 40),
                  const SizedBox(height: 12),
                  Center(child: Text(_error ?? 'Ulaşılamadı', textAlign: TextAlign.center)),
                  const SizedBox(height: 12),
                  OracleGradientButton('Tekrar dene', icon: Icons.refresh, onPressed: _load),
                ])
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final ov = _ov!;
    final sandboxOk = ov['sandbox_available'] == true;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        const Icon(Icons.verified_outlined, color: OracleColors.purple, size: 18),
        const SizedBox(width: 8),
        const Text('Validation & Benchmark', style: TextStyle(fontWeight: FontWeight.bold, color: OracleColors.purple)),
        const Spacer(),
        OracleBadge(sandboxOk ? 'Sandbox: ${ov['sandbox_mechanism']}' : 'Sandbox YOK', kind: sandboxOk ? 'success' : 'warning'),
      ]),
      const SizedBox(height: 12),
      GridView.count(
        crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10,
        children: [
          OracleMetricCard('Geçti', ov['passed'] as num?, icon: Icons.check_circle_outline, accentColor: OracleColors.green),
          OracleMetricCard('Başarısız', ov['failed'] as num?, icon: Icons.cancel_outlined, accentColor: OracleColors.red),
          OracleMetricCard('Bloke', ov['blocked'] as num?, icon: Icons.block, accentColor: OracleColors.orange),
          OracleMetricCard('Toplam', ov['total_validations'] as num?, icon: Icons.fact_check_outlined),
        ],
      ),
      if (!sandboxOk) Padding(padding: const EdgeInsets.only(top: 10), child: OracleGlassCard(
        borderColor: OracleColors.orange.withValues(alpha: 0.4),
        child: Row(children: [
          const Icon(Icons.shield_outlined, color: OracleColors.orange, size: 18),
          const SizedBox(width: 10),
          const Expanded(child: Text('Doğrulanabilir OS sandbox yok (container yok; sandbox-exec deny-default süreçleri '
              'öldürüyor). Dinamik aday testleri BLOCKED — kod "çalışıyor" olarak KANITLANMAZ. Statik + güvenlik gerçekten yapılır.',
              style: TextStyle(fontSize: 12, color: OracleColors.textDim))),
        ]),
      )),
      const SizedBox(height: 14),
      Row(children: [
        _tabChip('Doğrulamalar (${_runs.length})', 0),
        const SizedBox(width: 8),
        _tabChip('Adaylar (${_candidates.length})', 1),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._runList() else ..._candidateList(),
      const SizedBox(height: 8),
      Text(ov['note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _tabChip(String label, int i) => Expanded(child: GestureDetector(
        onTap: () => setState(() => _tab = i),
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 9), alignment: Alignment.center,
          decoration: BoxDecoration(
            color: _tab == i ? OracleColors.purple.withValues(alpha: 0.18) : OracleColors.surface,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: _tab == i ? OracleColors.purple : OracleColors.border)),
          child: Text(label, style: TextStyle(fontSize: 12.5,
              color: _tab == i ? OracleColors.purple : OracleColors.textDim,
              fontWeight: _tab == i ? FontWeight.bold : FontWeight.normal)),
        ),
      ));

  List<Widget> _runList() {
    if (_runs.isEmpty) return [_empty('Henüz doğrulama yok.', 'Bir adaydan doğrulama başlatın.')];
    return [for (final r in _runs) _runCard(Map<String, dynamic>.from(r))];
  }

  Widget _runCard(Map<String, dynamic> r) {
    final st = r['status']?.toString() ?? '';
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(
      onTap: () => _goDetail(r['id']),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('Doğrulama ${r['id']}', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13))),
          OracleBadge(_vStatusLabel[st] ?? st, kind: _vStatusKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 6),
        if (r['result_class'] != null)
          Text('Sonuç: ${r['result_class']}', style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim)),
        Row(children: [
          const Icon(Icons.schedule, size: 12, color: OracleColors.textMuted),
          const SizedBox(width: 4),
          Text(timeAgo(r['created_at']?.toString() ?? ''), style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
        ]),
      ]),
    ));
  }

  List<Widget> _candidateList() {
    if (_candidates.isEmpty) return [_empty('Doğrulanabilir aday yok.', 'Improvement Lab\'de kod adayı üretin.')];
    return [for (final c in _candidates) _candidateCard(Map<String, dynamic>.from(c))];
  }

  Widget _candidateCard(Map<String, dynamic> c) => Padding(padding: const EdgeInsets.only(bottom: 10),
      child: OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(c['title']?.toString() ?? c['id'], style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5)),
        const SizedBox(height: 4),
        Text('${c['generated_files_count'] ?? 0} dosya · ${c['status']}',
            style: const TextStyle(fontSize: 11.5, color: OracleColors.textMuted)),
        const SizedBox(height: 10),
        OracleGradientButton('Doğrula + benchmark', icon: Icons.play_circle_outline,
            busy: _busy, onPressed: _busy ? null : () => _startValidation(c['id'])),
      ])));

  Widget _empty(String t, String s) => Padding(padding: const EdgeInsets.symmetric(vertical: 28),
      child: Column(children: [
        const Icon(Icons.inbox_outlined, color: OracleColors.textMuted, size: 36),
        const SizedBox(height: 10),
        Text(t, style: const TextStyle(fontWeight: FontWeight.w600)),
        const SizedBox(height: 4),
        Text(s, textAlign: TextAlign.center, style: const TextStyle(fontSize: 12, color: OracleColors.textMuted)),
      ]));
}

// ============ DETAIL ============
class ValidationDetailScreen extends StatefulWidget {
  final String validationId;
  const ValidationDetailScreen({super.key, required this.validationId});
  @override
  State<ValidationDetailScreen> createState() => _ValidationDetailScreenState();
}

class _ValidationDetailScreenState extends State<ValidationDetailScreen> {
  Map<String, dynamic>? _v;
  bool _loading = true;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.validationGet(widget.validationId);
      if (mounted) setState(() { _v = Map<String, dynamic>.from(r); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Doğrulama Raporu'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _v == null
          ? const Center(child: CircularProgressIndicator())
          : _v == null
              ? Center(child: Text(_error ?? 'Bulunamadı'))
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final v = _v!;
    final st = v['status']?.toString() ?? '';
    final report = (v['report'] as Map?) ?? {};
    final checks = (v['checks'] as List? ?? []);
    final tr = (v['test_results'] as List? ?? []);
    final sf = (v['security_findings'] as List? ?? []);
    final bl = (v['baselines'] as List? ?? []);
    final bm = (v['benchmarks'] as List? ?? []);
    return ListView(padding: const EdgeInsets.all(16), children: [
      OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('Genel karar', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15))),
          OracleBadge(_vStatusLabel[st] ?? st, kind: _vStatusKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 8),
        _kv('Sonuç sınıfı', v['result_class']?.toString()),
        _kv('Yürütme modu', v['execution_mode']?.toString()),
        _kv('Sandbox', v['sandbox_mechanism']?.toString()),
        _kv('Kaynak HEAD', v['source_head']?.toString(), mono: true),
        if (report['host_unchanged'] != null)
          _kv('Host değişmedi', report['host_unchanged'] == true ? 'EVET ✓' : 'HAYIR ✗'),
        if ((report['final_note']?.toString() ?? '').isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 6),
              child: Text(report['final_note'].toString(), style: const TextStyle(fontSize: 12, color: OracleColors.textDim))),
      ])),
      const SizedBox(height: 12),
      if (checks.isNotEmpty) ...[
        const OracleSectionHeader('Kontroller', icon: Icons.checklist),
        const SizedBox(height: 6),
        for (final c in checks) _checkRow(Map<String, dynamic>.from(c)),
        const SizedBox(height: 12),
      ],
      if (tr.isNotEmpty) ...[
        OracleSectionHeader('Test sonuçları (${tr.length})', icon: Icons.science_outlined),
        const SizedBox(height: 6),
        for (final t in tr) _testRow(Map<String, dynamic>.from(t)),
        const SizedBox(height: 12),
      ],
      if (sf.isNotEmpty) ...[
        OracleSectionHeader('Güvenlik bulguları (${sf.length})', icon: Icons.security),
        const SizedBox(height: 6),
        for (final f in sf) _findingRow(Map<String, dynamic>.from(f)),
        const SizedBox(height: 12),
      ],
      if (bl.isNotEmpty) ...[
        const OracleSectionHeader('Baseline', icon: Icons.straighten),
        const SizedBox(height: 6),
        for (final b in bl) _metricRow(Map<String, dynamic>.from(b)),
        const SizedBox(height: 12),
      ],
      if (bm.isNotEmpty) ...[
        const OracleSectionHeader('Benchmark', icon: Icons.speed),
        const SizedBox(height: 6),
        for (final b in bm) _benchRow(Map<String, dynamic>.from(b)),
        const SizedBox(height: 12),
      ],
      const Text('VALIDATION_PASSED ≠ otomatik merge/yayın. Ölçülemeyen değerler NOT_MEASURED; yeterli örneklem '
          'yoksa INSUFFICIENT_SAMPLE. Dinamik testler güvenli sandbox olmadan BLOCKED.',
          style: TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _kv(String k, String? v, {bool mono = false}) {
    if (v == null || v.isEmpty) return const SizedBox.shrink();
    return Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SizedBox(width: 120, child: Text(k, style: const TextStyle(fontSize: 11.5, color: OracleColors.textMuted))),
      Expanded(child: Text(v, style: TextStyle(fontSize: 11.5, fontFamily: mono ? 'monospace' : null, color: OracleColors.textDim))),
    ]));
  }

  Color _statusColor(String s) {
    switch (s) {
      case 'PASS': case 'PASSED': return OracleColors.green;
      case 'FAIL': case 'FAILED': case 'ERROR': return OracleColors.red;
      case 'BLOCKED': case 'WARN': return OracleColors.orange;
      default: return OracleColors.textMuted;
    }
  }

  Widget _checkRow(Map<String, dynamic> c) => Padding(padding: const EdgeInsets.only(bottom: 5),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Container(margin: const EdgeInsets.only(top: 3, right: 8), width: 8, height: 8,
            decoration: BoxDecoration(color: _statusColor(c['status']?.toString() ?? ''), shape: BoxShape.circle)),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${c['phase']} · ${c['check_id']}', style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600)),
          if ((c['failure_reason']?.toString() ?? '').isNotEmpty)
            Text(c['failure_reason'].toString(), style: const TextStyle(fontSize: 10.5, color: OracleColors.red)),
        ])),
        OracleBadge(c['status']?.toString() ?? '', kind: c['status'] == 'PASS' ? 'success' : c['status'] == 'FAIL' ? 'error' : 'warning'),
      ]));

  Widget _testRow(Map<String, dynamic> t) => Padding(padding: const EdgeInsets.only(bottom: 5),
      child: Row(children: [
        SizedBox(width: 92, child: Text('${t['test_type']}', style: const TextStyle(fontSize: 10.5, color: OracleColors.textDim))),
        Expanded(child: Text(t['actual']?.toString() ?? '', maxLines: 2, overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 11))),
        OracleBadge(t['status']?.toString() ?? '',
            kind: t['status'] == 'PASSED' ? 'success' : t['status'] == 'FAILED' ? 'error' : t['status'] == 'BLOCKED' ? 'warning' : 'muted'),
      ]));

  Widget _findingRow(Map<String, dynamic> f) {
    final sev = f['severity']?.toString() ?? 'LOW';
    final c = sev == 'CRITICAL' || sev == 'HIGH' ? OracleColors.red : sev == 'MEDIUM' ? OracleColors.orange : OracleColors.cyan;
    return Padding(padding: const EdgeInsets.only(bottom: 6), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Container(margin: const EdgeInsets.only(top: 3, right: 8), width: 8, height: 8, decoration: BoxDecoration(color: c, shape: BoxShape.circle)),
      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('[$sev] ${f['finding_type']}', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: c)),
        Text(f['description']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
        if ((f['file_path']?.toString() ?? '').isNotEmpty)
          Text('${f['file_path']}${f['line_number'] != null ? ':${f['line_number']}' : ''}',
              style: const TextStyle(fontSize: 10, fontFamily: 'monospace', color: OracleColors.textMuted)),
      ])),
    ]));
  }

  Widget _metricRow(Map<String, dynamic> b) {
    final measured = b['value'] != null;
    return Padding(padding: const EdgeInsets.only(bottom: 4), child: Row(children: [
      Expanded(child: Text(b['metric']?.toString() ?? '', style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim))),
      Text(measured ? '${b['value']} ${b['unit']}' : 'NOT_MEASURED',
          style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600,
              color: measured ? OracleColors.text : OracleColors.textMuted)),
    ]));
  }

  Widget _benchRow(Map<String, dynamic> b) {
    final v = b['verdict']?.toString() ?? '';
    final notMeasured = v == 'NOT_MEASURED' || v == 'INSUFFICIENT_SAMPLE';
    return Padding(padding: const EdgeInsets.only(bottom: 4), child: Row(children: [
      Expanded(child: Text('${b['category']} · ${b['metric']}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim))),
      Text(notMeasured ? v : '${b['candidate_value']} ${b['unit']}',
          style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600,
              color: notMeasured ? OracleColors.textMuted : OracleColors.cyan)),
    ]));
  }
}
