import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 19 Geliştirme Laboratuvarı — Oracle, Phase 18'de KABUL EDİLMİŞ fırsatlar için izole
/// workspace'te yerel AI ile KOD ADAYI üretir. Ana koda yazmaz, merge etmez, çalıştırmaz.
/// STATIC_REVIEW_PASSED ≠ VALIDATED. Yalnız backend verisi; uydurma yok.
class ImprovementLabScreen extends StatefulWidget {
  const ImprovementLabScreen({super.key});
  @override
  State<ImprovementLabScreen> createState() => _ImprovementLabScreenState();
}

const _statusLabel = {
  'DISCOVERED': 'Oluşturuldu', 'ANALYZING': 'Analiz', 'PLANNING': 'Planlama',
  'READY_FOR_GENERATION': 'Üretime hazır', 'GENERATING': 'Üretiliyor', 'GENERATED': 'Üretildi',
  'STATIC_REVIEW': 'Statik inceleme', 'REVIEW_REQUIRED': 'İnceleme bekliyor',
  'ACCEPTED_FOR_VALIDATION': 'Doğrulamaya kabul', 'REJECTED': 'Reddedildi',
  'FAILED': 'Başarısız', 'CANCELLED': 'İptal', 'EXPIRED': 'Süre doldu',
};
const _statusKind = {
  'GENERATED': 'success', 'ACCEPTED_FOR_VALIDATION': 'success', 'REVIEW_REQUIRED': 'warning',
  'FAILED': 'error', 'REJECTED': 'error', 'CANCELLED': 'muted', 'EXPIRED': 'muted',
};

class _ImprovementLabScreenState extends State<ImprovementLabScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _sessions = [], _accepted = [];
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.labOverview();
      final s = await seoApi.labSessions();
      final a = await seoApi.labAcceptedOpportunities();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _sessions = (s['sessions'] as List? ?? []);
          _accepted = (a['opportunities'] as List? ?? []);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _openSession(String oid) async {
    setState(() => _busy = true);
    try {
      final r = await seoApi.labCreateSession(oid);
      await _load();
      if (mounted) {
        setState(() => _tab = 0);
        _goDetail(Map<String, dynamic>.from(r)['id']);
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _goDetail(String sid) {
    Navigator.push(context, MaterialPageRoute(builder: (_) => LabSessionScreen(sessionId: sid)))
        .then((_) => _load());
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Geliştirme Laboratuvarı'), actions: [
        IconButton(onPressed: _loading ? null : _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ov == null
          ? const Center(child: CircularProgressIndicator())
          : _ov == null
              ? _errView()
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _errView() => ListView(padding: const EdgeInsets.all(16), children: [
        const SizedBox(height: 80),
        Icon(Icons.error_outline, color: OracleColors.red, size: 40),
        const SizedBox(height: 12),
        Center(child: Text(_error ?? 'Lab\'a ulaşılamadı', textAlign: TextAlign.center)),
        const SizedBox(height: 12),
        OracleGradientButton('Tekrar dene', icon: Icons.refresh, onPressed: _load),
      ]);

  Widget _body() {
    final ov = _ov!;
    final aiOn = ov['ai_development_enabled'] == true;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        const Icon(Icons.science_outlined, color: OracleColors.purple, size: 18),
        const SizedBox(width: 8),
        const Text('Improvement Lab', style: TextStyle(fontWeight: FontWeight.bold, color: OracleColors.purple)),
        const Spacer(),
        OracleBadge(aiOn ? 'AI geliştirme AÇIK' : 'AI geliştirme KAPALI', kind: aiOn ? 'success' : 'muted'),
      ]),
      const SizedBox(height: 12),
      GridView.count(
        crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10,
        children: [
          OracleMetricCard('Aktif workspace', ov['active_workspaces'] as num?, icon: Icons.folder_outlined),
          OracleMetricCard('Geliştirme adayı', ov['improvement_candidates'] as num?, icon: Icons.inventory_2_outlined, accentColor: OracleColors.cyan),
          OracleMetricCard('İnceleme bekleyen', ov['review_required'] as num?, icon: Icons.rate_review_outlined, accentColor: OracleColors.orange),
          OracleMetricCard('Başarısız', ov['failed'] as num?, icon: Icons.error_outline, accentColor: OracleColors.red),
        ],
      ),
      if (!aiOn) Padding(padding: const EdgeInsets.only(top: 10), child: OracleGlassCard(
        borderColor: OracleColors.orange.withValues(alpha: 0.4),
        child: Row(children: [
          const Icon(Icons.info_outline, color: OracleColors.orange, size: 18),
          const SizedBox(width: 10),
          const Expanded(child: Text('Kod üretimi için Autonomy ekranından "AI geliştirme" açılmalıdır. '
              'Kill-switch her zaman üstündür; üretilen kod ana koda uygulanmaz.',
              style: TextStyle(fontSize: 12, color: OracleColors.textDim))),
        ]),
      )),
      const SizedBox(height: 14),
      Row(children: [
        _tabChip('Oturumlar (${_sessions.length})', 0),
        const SizedBox(width: 8),
        _tabChip('Kabul edilmiş fırsatlar (${_accepted.length})', 1),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._sessionList() else ..._acceptedList(),
      const SizedBox(height: 8),
      Text(ov['note']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _tabChip(String label, int i) => Expanded(child: GestureDetector(
        onTap: () => setState(() => _tab = i),
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 9),
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: _tab == i ? OracleColors.purple.withValues(alpha: 0.18) : OracleColors.surface,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: _tab == i ? OracleColors.purple : OracleColors.border),
          ),
          child: Text(label, style: TextStyle(fontSize: 12.5,
              color: _tab == i ? OracleColors.purple : OracleColors.textDim,
              fontWeight: _tab == i ? FontWeight.bold : FontWeight.normal)),
        ),
      ));

  List<Widget> _sessionList() {
    if (_sessions.isEmpty) {
      return [_empty('Henüz geliştirme oturumu yok.', 'Kabul edilmiş bir fırsattan oturum açın.')];
    }
    return [for (final s in _sessions) _sessionCard(Map<String, dynamic>.from(s))];
  }

  Widget _sessionCard(Map<String, dynamic> s) {
    final st = s['status']?.toString() ?? '';
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(
      onTap: () => _goDetail(s['id']),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(s['title']?.toString() ?? s['id'], style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5))),
          OracleBadge(_statusLabel[st] ?? st, kind: _statusKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 6),
        Row(children: [
          const Icon(Icons.memory, size: 13, color: OracleColors.textMuted),
          const SizedBox(width: 4),
          Text(s['model_name']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
          const SizedBox(width: 10),
          const Icon(Icons.description_outlined, size: 13, color: OracleColors.textMuted),
          const SizedBox(width: 4),
          Text('${s['generated_files_count'] ?? 0} dosya', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
          const Spacer(),
          Text(timeAgo(s['created_at']?.toString() ?? ''), style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
        ]),
      ]),
    ));
  }

  List<Widget> _acceptedList() {
    if (_accepted.isEmpty) {
      return [_empty('Kabul edilmiş fırsat yok.', 'Phase 18 Zayıflık & Gelişim Merkezi\'nde bir fırsatı "Kabul et" ile işaretleyin.')];
    }
    return [for (final o in _accepted) _acceptedCard(Map<String, dynamic>.from(o))];
  }

  Widget _acceptedCard(Map<String, dynamic> o) {
    final ranked = o['ranked'] == true && o['priority_score'] != null;
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(o['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5))),
          OracleBadge(ranked ? 'öncelik ${o['priority_score']}' : 'UNRANKED', kind: ranked ? 'info' : 'muted'),
        ]),
        const SizedBox(height: 6),
        Text(o['expected_benefit']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
        const SizedBox(height: 6),
        Text('Başarı kriteri: ${o['measurable_success_criteria'] ?? '—'}',
            style: const TextStyle(fontSize: 11.5, color: OracleColors.textMuted)),
        const SizedBox(height: 10),
        OracleGradientButton('Geliştirme oturumu aç', icon: Icons.add_circle_outline,
            busy: _busy, onPressed: _busy ? null : () => _openSession(o['id'])),
      ]),
    ));
  }

  Widget _empty(String title, String sub) => Padding(padding: const EdgeInsets.symmetric(vertical: 28),
      child: Column(children: [
        const Icon(Icons.inbox_outlined, color: OracleColors.textMuted, size: 36),
        const SizedBox(height: 10),
        Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
        const SizedBox(height: 4),
        Text(sub, textAlign: TextAlign.center, style: const TextStyle(fontSize: 12, color: OracleColors.textMuted)),
      ]));
}

// ============ SESSION DETAIL ============
class LabSessionScreen extends StatefulWidget {
  final String sessionId;
  const LabSessionScreen({super.key, required this.sessionId});
  @override
  State<LabSessionScreen> createState() => _LabSessionScreenState();
}

class _LabSessionScreenState extends State<LabSessionScreen> {
  Map<String, dynamic>? _s;
  bool _loading = true, _busy = false;
  String? _error, _busyLabel;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.labSession(widget.sessionId);
      if (mounted) setState(() { _s = Map<String, dynamic>.from(r); _error = null; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _act(String label, Future<dynamic> Function() fn) async {
    setState(() { _busy = true; _busyLabel = label; });
    try {
      final r = await fn();
      await _load();
      if (mounted) {
        final m = (r is Map) ? r : {};
        final msg = m['error']?.toString() ?? m['result']?.toString() ?? m['note']?.toString() ?? '$label tamam';
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() { _busy = false; _busyLabel = null; });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Geliştirme Oturumu'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _s == null
          ? const Center(child: CircularProgressIndicator())
          : _s == null
              ? Center(child: Text(_error ?? 'Oturum bulunamadı'))
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final s = _s!;
    final st = s['status']?.toString() ?? '';
    final ctx = (s['context_summary'] as Map?) ?? {};
    final plan = (ctx['plan'] as Map?) ?? {};
    final files = (s['generated_files'] as List? ?? []);
    final findings = (s['findings'] as List? ?? []);
    final ws = (s['workspace'] as Map?) ?? {};
    return ListView(padding: const EdgeInsets.all(16), children: [
      OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(s['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15))),
          OracleBadge(_statusLabel[st] ?? st, kind: _statusKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 8),
        _kv('Model', s['model_name']?.toString()),
        _kv('Kaynak branch', s['source_branch']?.toString()),
        _kv('Aday branch', s['workspace_branch']?.toString()),
        _kv('Workspace', ws['path']?.toString(), mono: true),
        _kv('Üretim denemesi', '${s['generation_attempts'] ?? 0}'),
        if (s['static_review_result'] != null) _kv('Statik inceleme', s['static_review_result']?.toString()),
        if ((s['error_details']?.toString() ?? '').isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 4),
              child: Text('Hata: ${s['error_details']}', style: const TextStyle(fontSize: 11.5, color: OracleColors.red))),
      ])),
      const SizedBox(height: 12),
      if (plan.isNotEmpty) ...[
        const OracleSectionHeader('Geliştirme planı', icon: Icons.checklist),
        const SizedBox(height: 6),
        OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          _kv('Kapsam', plan['scope']?.toString()),
          _kv('Başarı kriteri', plan['success_criteria']?.toString()),
          if ((plan['target_files'] as List?)?.isNotEmpty ?? false)
            _kv('Hedef dosyalar', (plan['target_files'] as List).join(', ')),
          const SizedBox(height: 4),
          const Text('Mimari kurallar:', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: OracleColors.textDim)),
          for (final r in (plan['architecture_rules'] as List? ?? []))
            Padding(padding: const EdgeInsets.only(top: 2),
                child: Text('• $r', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted))),
        ])),
        const SizedBox(height: 12),
      ],
      if (files.isNotEmpty) ...[
        OracleSectionHeader('Üretilen dosyalar (${files.length})', icon: Icons.code),
        const SizedBox(height: 6),
        for (final f in files) _fileCard(Map<String, dynamic>.from(f)),
        const SizedBox(height: 12),
      ],
      if (findings.isNotEmpty) ...[
        OracleSectionHeader('Güvenlik / statik bulgular (${findings.length})', icon: Icons.security),
        const SizedBox(height: 6),
        for (final f in findings) _findingRow(Map<String, dynamic>.from(f)),
        const SizedBox(height: 12),
      ],
      _actions(st),
      const SizedBox(height: 10),
      const Text('Üretilen kod YALNIZ izole workspace\'tedir. Ana koda uygulanmaz/merge edilmez, çalıştırılmaz. '
          'STATIC_REVIEW_PASSED, kodun doğru veya güvenli olduğunu KANITLAMAZ (gerçek doğrulama Phase 20).',
          style: TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _kv(String k, String? v, {bool mono = false}) {
    if (v == null || v.isEmpty) return const SizedBox.shrink();
    return Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(width: 110, child: Text(k, style: const TextStyle(fontSize: 11.5, color: OracleColors.textMuted))),
        Expanded(child: Text(v, style: TextStyle(fontSize: 11.5,
            fontFamily: mono ? 'monospace' : null, color: OracleColors.textDim))),
      ],
    ));
  }

  Widget _fileCard(Map<String, dynamic> f) => Padding(padding: const EdgeInsets.only(bottom: 8),
      child: OracleGlassCard(
        onTap: () => _showDiff(f['id']),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(Icons.insert_drive_file_outlined, size: 15, color: OracleColors.cyan),
            const SizedBox(width: 6),
            Expanded(child: Text(f['file_path']?.toString() ?? '', style: const TextStyle(fontSize: 12.5, fontFamily: 'monospace'))),
            OracleBadge(f['operation']?.toString() ?? '', kind: 'info'),
          ]),
          if ((f['rationale']?.toString() ?? '').isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 4),
                child: Text(f['rationale'].toString(), style: const TextStyle(fontSize: 11, color: OracleColors.textMuted))),
          const SizedBox(height: 4),
          Row(children: [
            Text('${f['size_bytes'] ?? 0} B', style: const TextStyle(fontSize: 10.5, color: OracleColors.textMuted)),
            const SizedBox(width: 10),
            const Text('diff için dokun →', style: TextStyle(fontSize: 10.5, color: OracleColors.purple)),
          ]),
        ]),
      ));

  Future<void> _showDiff(String fid) async {
    try {
      final d = Map<String, dynamic>.from(await seoApi.labFileDiff(widget.sessionId, fid));
      if (!mounted) return;
      showModalBottomSheet(context: context, backgroundColor: OracleColors.surface, isScrollControlled: true,
        shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(16))),
        builder: (_) => DraggableScrollableSheet(expand: false, initialChildSize: 0.7, maxChildSize: 0.92,
          builder: (_, sc) => ListView(controller: sc, padding: const EdgeInsets.all(16), children: [
            Text(d['path']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.bold, fontFamily: 'monospace')),
            const SizedBox(height: 4),
            Text('+${d['added_lines']} / -${d['removed_lines']} satır · ${d['operation']}',
                style: const TextStyle(fontSize: 11.5, color: OracleColors.textMuted)),
            const SizedBox(height: 10),
            Container(
              width: double.infinity, padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(color: OracleColors.bg, borderRadius: BorderRadius.circular(8)),
              child: _diffText(d['diff']?.toString() ?? ''),
            ),
          ]),
        ),
      );
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Diff hata: $e')));
    }
  }

  Widget _diffText(String diff) {
    if (diff.isEmpty) return const Text('(fark yok)', style: TextStyle(color: OracleColors.textMuted));
    final lines = diff.split('\n');
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final l in lines)
        Text(l, style: TextStyle(fontFamily: 'monospace', fontSize: 10.5, height: 1.4,
            color: l.startsWith('+') ? OracleColors.green
                : l.startsWith('-') ? OracleColors.red
                : l.startsWith('@') ? OracleColors.cyan : OracleColors.textDim)),
    ]);
  }

  Widget _findingRow(Map<String, dynamic> f) {
    final sev = f['severity']?.toString() ?? 'low';
    final c = sev == 'critical' || sev == 'high' ? OracleColors.red
        : sev == 'medium' ? OracleColors.orange : OracleColors.cyan;
    return Padding(padding: const EdgeInsets.only(bottom: 6), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Container(margin: const EdgeInsets.only(top: 3, right: 8), width: 8, height: 8,
          decoration: BoxDecoration(color: c, shape: BoxShape.circle)),
      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('[$sev] ${f['finding_type']}', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: c)),
        Text(f['description']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
        if ((f['file_path']?.toString() ?? '').isNotEmpty)
          Text('${f['file_path']}${f['line_number'] != null ? ':${f['line_number']}' : ''}',
              style: const TextStyle(fontSize: 10, fontFamily: 'monospace', color: OracleColors.textMuted)),
      ])),
    ]));
  }

  Widget _actions(String st) {
    final btns = <Widget>[];
    void add(String label, IconData icon, Future<dynamic> Function() fn) {
      btns.add(OracleGradientButton(label, icon: icon, busy: _busy && _busyLabel == label,
          onPressed: _busy ? null : () => _act(label, fn)));
    }
    if (st == 'DISCOVERED') add('Analiz et', Icons.search, () => seoApi.labAnalyze(widget.sessionId));
    if (st == 'PLANNING') add('Planı oluştur', Icons.checklist, () => seoApi.labPlan(widget.sessionId));
    if (st == 'READY_FOR_GENERATION') add('Kod üret', Icons.auto_awesome, () => seoApi.labGenerate(widget.sessionId));
    if (st == 'GENERATED') add('Statik inceleme', Icons.verified_user_outlined, () => seoApi.labStaticReview(widget.sessionId));
    if (st == 'REVIEW_REQUIRED') {
      add('Doğrulamaya kabul et', Icons.check_circle_outline, () => seoApi.labAccept(widget.sessionId));
    }
    final terminal = {'ACCEPTED_FOR_VALIDATION', 'REJECTED', 'FAILED', 'CANCELLED', 'EXPIRED'};
    final children = <Widget>[];
    for (final b in btns) { children.add(b); children.add(const SizedBox(height: 8)); }
    if (!terminal.contains(st)) {
      children.add(Row(children: [
        Expanded(child: OutlinedButton.icon(onPressed: _busy ? null : () => _act('Reddet', () => seoApi.labReject(widget.sessionId)),
            icon: const Icon(Icons.block, size: 16), label: const Text('Reddet'),
            style: OutlinedButton.styleFrom(foregroundColor: OracleColors.red))),
        const SizedBox(width: 8),
        Expanded(child: OutlinedButton.icon(onPressed: _busy ? null : () => _act('İptal', () => seoApi.labCancel(widget.sessionId)),
            icon: const Icon(Icons.close, size: 16), label: const Text('İptal'))),
      ]));
    }
    if (children.isEmpty) {
      return const OracleGlassCard(child: Text('Bu oturum sonlandı — başka işlem yok.',
          style: TextStyle(fontSize: 12, color: OracleColors.textMuted)));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children);
  }
}
