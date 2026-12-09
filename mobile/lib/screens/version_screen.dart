import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 22 Sürüm ve Yayın Merkezi — sürüm yönetimi, manifest/hash, kontrollü YEREL release,
/// backup ve güvenli rollback. Validation BLOCKED aday YAYINLANAMAZ (yalnız inceleme). Gerçek
/// production deployment YOK. İnsan onayı zorunlu; manifest/payload değişirse onay geçersiz.
class VersionScreen extends StatefulWidget {
  const VersionScreen({super.key});
  @override
  State<VersionScreen> createState() => _VersionScreenState();
}

const _candKind = {
  'RELEASED': 'success', 'APPROVED': 'success', 'REJECTED': 'error', 'EXPIRED': 'muted',
  'SUPERSEDED': 'muted', 'REVIEW_REQUIRED': 'warning', 'READY_FOR_REVIEW': 'warning',
};

class _VersionScreenState extends State<VersionScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _versions = [], _candidates = [], _backups = [], _cycles = [];
  Map<String, dynamic>? _rollbackOv;
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.releasesOverview();
      final v = await seoApi.versionsList();
      final c = await seoApi.releaseCandidates();
      final b = await seoApi.releaseBackups();
      final ro = await seoApi.rollbackOverview();
      final cy = await seoApi.evolutionCycles();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _versions = (v['versions'] as List? ?? []);
          _candidates = (c['candidates'] as List? ?? []);
          _backups = (b['backups'] as List? ?? []);
          _rollbackOv = Map<String, dynamic>.from(ro);
          _cycles = (cy['cycles'] as List? ?? []).where((x) =>
              (x['validation_id'] != null) && !{'CANCELLED', 'REJECTED'}.contains(x['status'])).toList();
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _act(Future<dynamic> Function() fn, {String? ok}) async {
    setState(() => _busy = true);
    try {
      final r = await fn();
      await _load();
      if (mounted) {
        final m = (r is Map) ? r : {};
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(
            ok ?? m['note']?.toString() ?? m['status']?.toString() ?? 'Tamam')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Sürüm & Yayın'), actions: [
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
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        const Icon(Icons.inventory_2_outlined, color: OracleColors.purple, size: 18),
        const SizedBox(width: 8),
        const Text('Version & Release', style: TextStyle(fontWeight: FontWeight.bold, color: OracleColors.purple)),
        const Spacer(),
        OracleBadge('v${ov['current_version'] ?? '—'}', kind: ov['current_version'] != null ? 'success' : 'muted'),
      ]),
      const SizedBox(height: 12),
      GridView.count(
        crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10,
        children: [
          OracleMetricCard('Toplam sürüm', ov['total_versions'] as num?, icon: Icons.history),
          OracleMetricCard('Yayınlanabilir', ov['releasable_candidates'] as num?, icon: Icons.verified, accentColor: OracleColors.green),
          OracleMetricCard('Yalnız inceleme', ov['inspection_only'] as num?, icon: Icons.visibility_outlined, accentColor: OracleColors.orange),
          OracleMetricCard('Yedek', ov['backups'] as num?, icon: Icons.backup_outlined, accentColor: OracleColors.cyan),
        ],
      ),
      const SizedBox(height: 14),
      Row(children: [
        _tabChip('Sürümler', 0), const SizedBox(width: 6),
        _tabChip('Adaylar', 1), const SizedBox(width: 6),
        _tabChip('Yedek/Geri al', 2),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._versionList() else if (_tab == 1) ..._candidateList() else ..._backupRollback(),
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
          child: Text(label, style: TextStyle(fontSize: 12,
              color: _tab == i ? OracleColors.purple : OracleColors.textDim,
              fontWeight: _tab == i ? FontWeight.bold : FontWeight.normal)),
        ),
      ));

  List<Widget> _versionList() {
    if (_versions.isEmpty) {
      return [_empty('Henüz yayınlanmış sürüm yok.', 'Yayınlanabilir bir aday onaylanıp release edildiğinde burada görünür.')];
    }
    return [for (final v in _versions) Padding(padding: const EdgeInsets.only(bottom: 10),
      child: OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('v${v['version_number']}', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15))),
          OracleBadge(v['status']?.toString() ?? '', kind: v['status'] == 'RELEASED' ? 'success' : 'muted'),
        ]),
        const SizedBox(height: 4),
        Text('commit ${(v['source_commit'] ?? '').toString().substring(0, (v['source_commit'] ?? '').toString().length.clamp(0, 10))} · şema ${v['schema_version']}',
            style: const TextStyle(fontSize: 11.5, fontFamily: 'monospace', color: OracleColors.textMuted)),
        Text(v['change_summary']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
      ])))];
  }

  List<Widget> _candidateList() {
    final w = <Widget>[];
    // Phase 21 döngülerinden sürüm adayı hazırlama
    if (_cycles.isNotEmpty) {
      w.add(const OracleSectionHeader('Döngüden aday hazırla', icon: Icons.add_box_outlined));
      w.add(const SizedBox(height: 6));
      for (final c in _cycles.take(4)) {
        w.add(Padding(padding: const EdgeInsets.only(bottom: 8), child: OracleGlassCard(
          child: Row(children: [
            Expanded(child: Text(Map<String, dynamic>.from(c)['title']?.toString() ?? '', style: const TextStyle(fontSize: 12.5))),
            TextButton(onPressed: _busy ? null : () => _act(() => seoApi.releasePrepare(c['id']), ok: 'Aday hazırlandı'),
                child: const Text('Hazırla')),
          ]),
        )));
      }
      w.add(const SizedBox(height: 12));
    }
    if (_candidates.isEmpty) {
      w.add(_empty('Sürüm adayı yok.', 'Bir evolution döngüsünden aday hazırlayın.'));
      return w;
    }
    for (final c in _candidates) {
      w.add(_candCard(Map<String, dynamic>.from(c)));
    }
    return w;
  }

  Widget _candCard(Map<String, dynamic> c) {
    final st = c['status']?.toString() ?? '';
    final releasable = c['releasable'] == 1 || c['releasable'] == true;
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(
      onTap: () => Navigator.push(context, MaterialPageRoute(
          builder: (_) => ReleaseCandidateScreen(candidateId: c['id']))).then((_) => _load()),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('v${c['version_number']}', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14))),
          OracleBadge(st, kind: _candKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 6),
        OracleBadge(releasable ? 'YAYINLANABİLİR' : 'YALNIZ İNCELEME', kind: releasable ? 'success' : 'warning'),
        const SizedBox(height: 4),
        Text(c['reason']?.toString() ?? '', maxLines: 2, overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      ]),
    ));
  }

  List<Widget> _backupRollback() {
    final ro = _rollbackOv ?? {};
    final w = <Widget>[
      OracleGradientButton('Yedek oluştur', icon: Icons.backup_outlined, busy: _busy,
          onPressed: _busy ? null : () => _act(() => seoApi.releaseBackupCreate(note: 'manuel'), ok: 'Yedek oluşturuldu')),
      const SizedBox(height: 12),
      OracleGlassCard(child: Row(children: [
        const Icon(Icons.restore, color: OracleColors.cyan, size: 18),
        const SizedBox(width: 10),
        Expanded(child: Text('Rollback: ${ro['rollback_available'] == true ? 'kullanılabilir' : 'yedek yok'} · '
            'doğrulanmış yedek ${ro['verified_backups'] ?? 0}',
            style: const TextStyle(fontSize: 12, color: OracleColors.textDim))),
      ])),
      const SizedBox(height: 12),
      const OracleSectionHeader('Yedekler', icon: Icons.backup_outlined),
      const SizedBox(height: 6),
    ];
    if (_backups.isEmpty) {
      w.add(_empty('Yedek yok.', 'Yedek oluşturun.'));
      return w;
    }
    for (final b in _backups) {
      w.add(_backupCard(Map<String, dynamic>.from(b)));
    }
    return w;
  }

  Widget _backupCard(Map<String, dynamic> b) => Padding(padding: const EdgeInsets.only(bottom: 8),
      child: OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('Yedek ${b['id']}', style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600))),
          OracleBadge(b['status']?.toString() ?? '', kind: b['status'] == 'ok' ? 'success' : 'error'),
        ]),
        const SizedBox(height: 4),
        Text('${(b['files'] as List? ?? []).length} dosya · ${b['total_bytes'] ?? 0} B · ${b['purpose'] ?? 'manual'}',
            style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
        const SizedBox(height: 6),
        Row(children: [
          TextButton(onPressed: _busy ? null : () => _act(() => seoApi.releaseBackupVerify(b['id']), ok: 'Doğrulandı'),
              child: const Text('Doğrula', style: TextStyle(fontSize: 12))),
          const SizedBox(width: 8),
          TextButton(onPressed: _busy ? null : () => _act(() => seoApi.rollbackVerifyIsolated(b['id']), ok: 'İzole restore doğrulandı'),
              child: const Text('İzole geri-al testi', style: TextStyle(fontSize: 12, color: OracleColors.cyan))),
        ]),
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

// ============ CANDIDATE DETAIL / RELEASE REVIEW ============
class ReleaseCandidateScreen extends StatefulWidget {
  final String candidateId;
  const ReleaseCandidateScreen({super.key, required this.candidateId});
  @override
  State<ReleaseCandidateScreen> createState() => _ReleaseCandidateScreenState();
}

class _ReleaseCandidateScreenState extends State<ReleaseCandidateScreen> {
  Map<String, dynamic>? _c, _changelog;
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.releaseCandidate(widget.candidateId);
      final cl = await seoApi.releaseChangelog(widget.candidateId);
      if (mounted) {
        setState(() {
          _c = Map<String, dynamic>.from(r);
          _changelog = Map<String, dynamic>.from(cl);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _act(Future<dynamic> Function() fn) async {
    setState(() => _busy = true);
    try {
      final r = await fn();
      await _load();
      if (mounted) {
        final m = (r is Map) ? r : {};
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(
            m['note']?.toString() ?? m['status']?.toString() ?? 'Tamam')));
      }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Yayın İncelemesi'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _c == null
          ? const Center(child: CircularProgressIndicator())
          : _c == null ? Center(child: Text(_error ?? 'Bulunamadı'))
              : RefreshIndicator(onRefresh: _load, child: _bodyC()),
    );
  }

  Widget _bodyC() {
    final c = _c!;
    final st = c['status']?.toString() ?? '';
    final releasable = c['releasable'] == 1 || c['releasable'] == true;
    final manifest = (c['manifest'] as Map?) ?? {};
    final artifacts = (c['artifacts'] as List? ?? []);
    final approvals = (c['approvals'] as List? ?? []);
    return ListView(padding: const EdgeInsets.all(16), children: [
      OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text('v${c['version_number']}', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 17))),
          OracleBadge(st, kind: _candKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 8),
        OracleBadge(releasable ? 'YAYINLANABİLİR' : 'YALNIZ İNCELEME (validation PASSED değil)',
            kind: releasable ? 'success' : 'warning'),
        const SizedBox(height: 8),
        _kv('Source commit', manifest['source_commit']?.toString(), mono: true),
        _kv('Parent', manifest['parent_version']?.toString()),
        _kv('Validation', (manifest['validation'] as Map?)?['status']?.toString()),
        _kv('Manifest hash', c['manifest_hash']?.toString(), mono: true),
        _kv('Dosya', '${(manifest['files'] as List? ?? []).length}'),
      ])),
      const SizedBox(height: 12),
      if (artifacts.isNotEmpty) ...[
        const OracleSectionHeader('Artifact', icon: Icons.inventory_2_outlined),
        const SizedBox(height: 6),
        for (final a in artifacts) OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text(a['artifact_type']?.toString() ?? '', style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600))),
            OracleBadge(a['integrity']?.toString() ?? '', kind: a['integrity'] == 'ok' ? 'success' : 'error'),
          ]),
          Text('sha256 ${(a['sha256'] ?? '').toString().substring(0, (a['sha256'] ?? '').toString().length.clamp(0, 16))}… · ${a['size_bytes']} B',
              style: const TextStyle(fontSize: 10.5, fontFamily: 'monospace', color: OracleColors.textMuted)),
        ])),
        const SizedBox(height: 8),
        TextButton.icon(onPressed: _busy ? null : () => _act(() => seoApi.releaseVerify(widget.candidateId)),
            icon: const Icon(Icons.fingerprint, size: 16), label: const Text('Manifest + artifact bütünlüğünü doğrula')),
        const SizedBox(height: 8),
      ],
      if (_changelog != null) ...[
        const OracleSectionHeader('Changelog', icon: Icons.notes),
        const SizedBox(height: 6),
        OracleGlassCard(child: Text(_changelog!['text']?.toString() ?? '',
            style: const TextStyle(fontSize: 11.5, fontFamily: 'monospace', color: OracleColors.textDim))),
        const SizedBox(height: 12),
      ],
      if (approvals.isNotEmpty) ...[
        const OracleSectionHeader('Onaylar', icon: Icons.how_to_reg),
        const SizedBox(height: 6),
        for (final a in approvals.take(5)) Padding(padding: const EdgeInsets.only(bottom: 4),
          child: Row(children: [
            Icon(a['decision'] == 'approved' ? Icons.check_circle : Icons.cancel, size: 14,
                color: a['decision'] == 'approved' ? OracleColors.green : OracleColors.red),
            const SizedBox(width: 6),
            Expanded(child: Text(a['decision']?.toString() ?? '', style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim))),
            Text(timeAgo(a['created_at']?.toString() ?? ''), style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
          ])),
        const SizedBox(height: 12),
      ],
      _actions(st, releasable, c),
      const SizedBox(height: 10),
      const Text('Kontrollü YEREL release — ana branch\'e yazmaz, deploy etmez. Validation BLOCKED aday '
          'yayınlanamaz. İnsan onayı manifest+payload hash\'e bağlı; değişirse geçersiz. Production deployment YOK.',
          style: TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _kv(String k, String? v, {bool mono = false}) {
    if (v == null || v.isEmpty) { return const SizedBox.shrink(); }
    return Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SizedBox(width: 108, child: Text(k, style: const TextStyle(fontSize: 11.5, color: OracleColors.textMuted))),
      Expanded(child: Text(v, style: TextStyle(fontSize: 11.5, fontFamily: mono ? 'monospace' : null, color: OracleColors.textDim))),
    ]));
  }

  Widget _actions(String st, bool releasable, Map<String, dynamic> c) {
    if (!releasable) {
      return const OracleGlassCard(
        borderColor: OracleColors.orange,
        child: Text('Bu aday YAYINLANAMAZ — validation PASSED değil. Yalnız inceleme paketi hazırlandı; '
            'onay/release butonu etkin değil.', style: TextStyle(fontSize: 12, color: OracleColors.orange)));
    }
    final terminal = {'RELEASED', 'REJECTED', 'EXPIRED', 'SUPERSEDED'};
    if (terminal.contains(st)) {
      return OracleGlassCard(child: Text('Aday sonlandı ($st).', style: const TextStyle(fontSize: 12, color: OracleColors.textMuted)));
    }
    final ph = c['payload_hash']?.toString() ?? '';
    final mh = c['manifest_hash']?.toString() ?? '';
    final rows = <Widget>[];
    if (st != 'APPROVED') {
      rows.add(OracleGradientButton('Yayını onayla', icon: Icons.verified, busy: _busy,
          onPressed: _busy ? null : () => _act(() => seoApi.releaseApprove(widget.candidateId, ph, mh, reason: 'onay'))));
      rows.add(const SizedBox(height: 8));
    }
    if (st == 'APPROVED') {
      rows.add(OracleGradientButton('Yerel release çalıştır', icon: Icons.rocket_launch, busy: _busy,
          onPressed: _busy ? null : () => _act(() => seoApi.releaseExecute(widget.candidateId))));
      rows.add(const SizedBox(height: 8));
    }
    rows.add(OutlinedButton.icon(onPressed: _busy ? null : () => _act(() => seoApi.releaseReject(widget.candidateId)),
        icon: const Icon(Icons.block, size: 16), label: const Text('Reddet'),
        style: OutlinedButton.styleFrom(foregroundColor: OracleColors.red)));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
  }
}
