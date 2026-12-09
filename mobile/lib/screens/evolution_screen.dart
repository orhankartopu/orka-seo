import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 21 Evrim Kontrol Merkezi — Oracle'ın uçtan uca gelişim döngüsünü (Opportunity→Analysis→
/// Generation→Static Review→Validation→Human Review→Release Candidate) KOORDİNE eder. Yeni kod/
/// çalıştırma/merge/deploy yetkisi oluşturmaz. Validation BLOCKED → PASSED'a çevrilemez. Kill-switch üstün.
class EvolutionScreen extends StatefulWidget {
  const EvolutionScreen({super.key});
  @override
  State<EvolutionScreen> createState() => _EvolutionScreenState();
}

const _pipeline = ['Fırsat', 'Analiz', 'Üretim', 'Statik', 'Doğrulama', 'İnceleme', 'Aday'];
int _stageOf(String st) {
  switch (st) {
    case 'OPPORTUNITY_DETECTED': case 'OPPORTUNITY_ACCEPTED': return 0;
    case 'READY_FOR_ANALYSIS': case 'ANALYZING': case 'PLAN_READY': case 'WAITING_FOR_GENERATION_PERMISSION': return 1;
    case 'GENERATION_READY': case 'GENERATING': case 'CODE_GENERATED': return 2;
    case 'STATIC_REVIEW_PENDING': case 'STATIC_REVIEWED': return 3;
    case 'WAITING_FOR_VALIDATION': case 'VALIDATING':
    case 'VALIDATION_PASSED': case 'VALIDATION_FAILED': case 'VALIDATION_BLOCKED': case 'VALIDATION_INCONCLUSIVE': return 4;
    case 'WAITING_FOR_HUMAN_REVIEW': return 5;
    case 'APPROVED_FOR_RELEASE_CANDIDATE': case 'COMPLETED': return 6;
    default: return 0;
  }
}

const _stLabel = {
  'OPPORTUNITY_DETECTED': 'Fırsat', 'OPPORTUNITY_ACCEPTED': 'Kabul edildi', 'READY_FOR_ANALYSIS': 'Analize hazır',
  'ANALYZING': 'Analiz', 'PLAN_READY': 'Plan hazır', 'WAITING_FOR_GENERATION_PERMISSION': 'İzin bekliyor',
  'GENERATION_READY': 'Üretime hazır', 'GENERATING': 'Üretiliyor', 'CODE_GENERATED': 'Üretildi',
  'STATIC_REVIEW_PENDING': 'Statik bekliyor', 'STATIC_REVIEWED': 'Statik tamam', 'WAITING_FOR_VALIDATION': 'Doğrulamaya hazır',
  'VALIDATING': 'Doğrulanıyor', 'VALIDATION_PASSED': 'Doğrulama geçti', 'VALIDATION_FAILED': 'Doğrulama başarısız',
  'VALIDATION_BLOCKED': 'Doğrulama bloke', 'VALIDATION_INCONCLUSIVE': 'Yetersiz', 'WAITING_FOR_HUMAN_REVIEW': 'İnceleme bekliyor',
  'APPROVED_FOR_RELEASE_CANDIDATE': 'Aday onaylı', 'REJECTED': 'Reddedildi', 'DEFERRED': 'Ertelendi',
  'CANCELLED': 'İptal', 'COMPLETED': 'Tamamlandı',
};
const _stKind = {
  'COMPLETED': 'success', 'APPROVED_FOR_RELEASE_CANDIDATE': 'success', 'VALIDATION_PASSED': 'success',
  'VALIDATION_FAILED': 'error', 'REJECTED': 'error', 'VALIDATION_BLOCKED': 'warning',
  'WAITING_FOR_HUMAN_REVIEW': 'warning', 'WAITING_FOR_GENERATION_PERMISSION': 'warning',
  'CANCELLED': 'muted', 'DEFERRED': 'muted', 'VALIDATION_INCONCLUSIVE': 'muted',
};

class _EvolutionScreenState extends State<EvolutionScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _cycles = [], _accepted = [];
  bool _loading = true, _busy = false;
  String? _error;
  int _tab = 0;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.evolutionOverview();
      final c = await seoApi.evolutionCycles();
      final a = await seoApi.opportunityList(status: 'ACCEPTED');
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _cycles = (c['cycles'] as List? ?? []);
          _accepted = (a['opportunities'] as List? ?? []);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _startCycle(String oid) async {
    setState(() => _busy = true);
    try {
      final r = Map<String, dynamic>.from(await seoApi.evolutionCreate(oid));
      await _load();
      if (mounted) { setState(() => _tab = 0); _goDetail(r['id']); }
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _goDetail(String cid) {
    Navigator.push(context, MaterialPageRoute(builder: (_) => EvolutionCycleScreen(cycleId: cid)))
        .then((_) => _load());
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Evrim Kontrol Merkezi'), actions: [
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
    final ks = ov['kill_switch_active'] == true;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        const Icon(Icons.hub_outlined, color: OracleColors.purple, size: 18),
        const SizedBox(width: 8),
        const Text('Evolution Controller', style: TextStyle(fontWeight: FontWeight.bold, color: OracleColors.purple)),
        const Spacer(),
        if (ks) const OracleBadge('KILL-SWITCH', kind: 'error'),
      ]),
      const SizedBox(height: 12),
      GridView.count(
        crossAxisCount: 2, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
        childAspectRatio: 2.0, mainAxisSpacing: 10, crossAxisSpacing: 10,
        children: [
          OracleMetricCard('Aktif döngü', ov['active_cycles'] as num?, icon: Icons.sync, accentColor: OracleColors.cyan),
          OracleMetricCard('Bekleyen onay', ov['pending_approvals'] as num?, icon: Icons.how_to_reg, accentColor: OracleColors.orange),
          OracleMetricCard('Engellenen', ov['blocked_cycles'] as num?, icon: Icons.block, accentColor: OracleColors.red),
          OracleMetricCard('Release aday', ov['release_candidates'] as num?, icon: Icons.inventory_2_outlined),
        ],
      ),
      if (ks) Padding(padding: const EdgeInsets.only(top: 10), child: OracleGlassCard(
        borderColor: OracleColors.red.withValues(alpha: 0.5),
        child: const Row(children: [
          Icon(Icons.warning_amber, color: OracleColors.red, size: 18),
          SizedBox(width: 10),
          Expanded(child: Text('Kill-switch aktif — tüm gelişim işlemleri durdu. Autonomy\'den kaldırılmalı.',
              style: TextStyle(fontSize: 12, color: OracleColors.textDim))),
        ]),
      )),
      const SizedBox(height: 14),
      Row(children: [
        _tabChip('Döngüler (${_cycles.length})', 0),
        const SizedBox(width: 8),
        _tabChip('Kabul fırsatlar (${_accepted.length})', 1),
      ]),
      const SizedBox(height: 12),
      if (_tab == 0) ..._cycleList() else ..._acceptedList(),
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

  List<Widget> _cycleList() {
    if (_cycles.isEmpty) return [_empty('Henüz gelişim döngüsü yok.', 'Kabul edilmiş bir fırsattan döngü başlatın.')];
    return [for (final c in _cycles) _cycleCard(Map<String, dynamic>.from(c))];
  }

  Widget _cycleCard(Map<String, dynamic> c) {
    final st = c['status']?.toString() ?? '';
    return Padding(padding: const EdgeInsets.only(bottom: 10), child: OracleGlassCard(
      onTap: () => _goDetail(c['id']),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(c['title']?.toString() ?? c['id'], style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5))),
          OracleBadge(_stLabel[st] ?? st, kind: _stKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 8),
        _MiniPipeline(stage: _stageOf(st), failed: st == 'VALIDATION_FAILED' || st == 'REJECTED', blocked: st == 'VALIDATION_BLOCKED'),
        const SizedBox(height: 6),
        Text(timeAgo(c['created_at']?.toString() ?? ''), style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      ]),
    ));
  }

  List<Widget> _acceptedList() {
    if (_accepted.isEmpty) return [_empty('Kabul edilmiş fırsat yok.', 'Zayıflık & Gelişim Merkezi\'nde bir fırsatı kabul edin.')];
    return [for (final o in _accepted) Padding(padding: const EdgeInsets.only(bottom: 10),
      child: OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(o['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5)),
        const SizedBox(height: 10),
        OracleGradientButton('Gelişim döngüsü başlat', icon: Icons.play_arrow,
            busy: _busy, onPressed: _busy ? null : () => _startCycle(Map<String, dynamic>.from(o)['id'])),
      ])))];
  }

  Widget _empty(String t, String s) => Padding(padding: const EdgeInsets.symmetric(vertical: 28),
      child: Column(children: [
        const Icon(Icons.inbox_outlined, color: OracleColors.textMuted, size: 36),
        const SizedBox(height: 10),
        Text(t, style: const TextStyle(fontWeight: FontWeight.w600)),
        const SizedBox(height: 4),
        Text(s, textAlign: TextAlign.center, style: const TextStyle(fontSize: 12, color: OracleColors.textMuted)),
      ]));
}

class _MiniPipeline extends StatelessWidget {
  final int stage;
  final bool failed, blocked;
  const _MiniPipeline({required this.stage, this.failed = false, this.blocked = false});
  @override
  Widget build(BuildContext context) {
    return Row(children: [
      for (int i = 0; i < _pipeline.length; i++) ...[
        Container(width: 9, height: 9, decoration: BoxDecoration(shape: BoxShape.circle,
            color: i < stage ? OracleColors.green
                : i == stage ? (failed ? OracleColors.red : blocked ? OracleColors.orange : OracleColors.purple)
                : OracleColors.border)),
        if (i < _pipeline.length - 1) Expanded(child: Container(height: 2,
            color: i < stage ? OracleColors.green.withValues(alpha: 0.4) : OracleColors.border)),
      ],
    ]);
  }
}

// ============ CYCLE DETAIL ============
class EvolutionCycleScreen extends StatefulWidget {
  final String cycleId;
  const EvolutionCycleScreen({super.key, required this.cycleId});
  @override
  State<EvolutionCycleScreen> createState() => _EvolutionCycleScreenState();
}

class _EvolutionCycleScreenState extends State<EvolutionCycleScreen> {
  Map<String, dynamic>? _c;
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final r = await seoApi.evolutionCycle(widget.cycleId);
      if (mounted) setState(() { _c = Map<String, dynamic>.from(r); _error = null; _loading = false; });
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
      appBar: AppBar(title: const Text('Gelişim Döngüsü'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _c == null
          ? const Center(child: CircularProgressIndicator())
          : _c == null ? Center(child: Text(_error ?? 'Bulunamadı'))
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final c = _c!;
    final st = c['status']?.toString() ?? '';
    final nba = (c['next_best_action'] as Map?) ?? {};
    final blk = (c['blockers'] as List? ?? []).where((b) => b['status'] == 'OPEN').toList();
    final appr = (c['approvals'] as List? ?? []);
    final val = (c['validation'] as Map?);
    final ks = c['kill_switch_active'] == true;
    final ph = c['payload_hash']?.toString() ?? '';
    return ListView(padding: const EdgeInsets.all(16), children: [
      OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(c['title']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 15))),
          OracleBadge(_stLabel[st] ?? st, kind: _stKind[st] ?? 'muted'),
        ]),
        const SizedBox(height: 10),
        _MiniPipeline(stage: _stageOf(st), failed: st == 'VALIDATION_FAILED' || st == 'REJECTED', blocked: st == 'VALIDATION_BLOCKED'),
        const SizedBox(height: 8),
        Wrap(spacing: 10, runSpacing: 4, children: [
          for (int i = 0; i < _pipeline.length; i++)
            Text(_pipeline[i], style: TextStyle(fontSize: 10,
                color: i <= _stageOf(st) ? OracleColors.textDim : OracleColors.textMuted,
                fontWeight: i == _stageOf(st) ? FontWeight.bold : FontWeight.normal)),
        ]),
      ])),
      const SizedBox(height: 12),
      // Next best action
      OracleGlassCard(borderColor: OracleColors.purple.withValues(alpha: 0.35),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Row(children: [Icon(Icons.bolt, color: OracleColors.purple, size: 16), SizedBox(width: 6),
            Text('SONRAKİ GÜVENLİ İŞLEM', style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: OracleColors.purple, letterSpacing: 0.5))]),
          const SizedBox(height: 6),
          Text(nba['action']?.toString() ?? '—', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 14)),
          const SizedBox(height: 4),
          Text(nba['reason']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
          if ((nba['required_permissions'] as List? ?? []).isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 6), child: Wrap(spacing: 6, children: [
              for (final p in (nba['required_permissions'] as List)) OracleBadge('izin: $p', kind: 'warning')])),
        ])),
      const SizedBox(height: 12),
      if (val != null) ...[
        const OracleSectionHeader('Doğrulama', icon: Icons.verified_outlined),
        const SizedBox(height: 6),
        OracleGlassCard(child: Row(children: [
          Expanded(child: Text('Durum: ${val['status']}\nSonuç: ${val['result_class'] ?? '—'}',
              style: const TextStyle(fontSize: 12, color: OracleColors.textDim))),
          OracleBadge(val['status'].toString().replaceFirst('VALIDATION_', ''),
              kind: val['status'] == 'VALIDATION_PASSED' ? 'success' : val['status'] == 'VALIDATION_FAILED' ? 'error' : 'warning'),
        ])),
        const SizedBox(height: 12),
      ],
      if (blk.isNotEmpty) ...[
        OracleSectionHeader('Engeller (${blk.length})', icon: Icons.block),
        const SizedBox(height: 6),
        for (final b in blk) _blockerRow(Map<String, dynamic>.from(b)),
        const SizedBox(height: 12),
      ],
      if (appr.isNotEmpty) ...[
        OracleSectionHeader('Onaylar (${appr.length})', icon: Icons.how_to_reg),
        const SizedBox(height: 6),
        for (final a in appr.take(6)) _approvalRow(Map<String, dynamic>.from(a)),
        const SizedBox(height: 12),
      ],
      _actions(st, val, ph, ks),
      const SizedBox(height: 10),
      const Text('Evolution Controller yalnız KOORDİNE eder. Validation BLOCKED → PASSED\'a çevrilemez; release '
          'candidate yalnız VALIDATION_PASSED + insan onayıyla. Gerçek yayın/merge YOK. Kill-switch her şeyin üstünde.',
          style: TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 24),
    ]);
  }

  Widget _blockerRow(Map<String, dynamic> b) {
    final sev = b['severity']?.toString() ?? 'low';
    final c = sev == 'high' ? OracleColors.red : sev == 'medium' ? OracleColors.orange : OracleColors.cyan;
    return Padding(padding: const EdgeInsets.only(bottom: 6), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Container(margin: const EdgeInsets.only(top: 3, right: 8), width: 8, height: 8, decoration: BoxDecoration(color: c, shape: BoxShape.circle)),
      Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(b['blocker_id']?.toString() ?? '', style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: c)),
        Text(b['description']?.toString() ?? '', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
        if ((b['resolution_requirement']?.toString() ?? '').isNotEmpty)
          Text('→ ${b['resolution_requirement']}', style: const TextStyle(fontSize: 10.5, color: OracleColors.textMuted)),
      ])),
    ]));
  }

  Widget _approvalRow(Map<String, dynamic> a) => Padding(padding: const EdgeInsets.only(bottom: 4),
      child: Row(children: [
        Icon(a['decision'] == 'approved' ? Icons.check_circle : Icons.cancel, size: 14,
            color: a['decision'] == 'approved' ? OracleColors.green : OracleColors.red),
        const SizedBox(width: 6),
        Expanded(child: Text('${a['decision_type']} · ${a['decision']}'
            '${a['risk_category'] == 'exception' ? ' (istisna)' : ''}',
            style: const TextStyle(fontSize: 11.5, color: OracleColors.textDim))),
        Text(timeAgo(a['approved_at']?.toString() ?? ''), style: const TextStyle(fontSize: 10, color: OracleColors.textMuted)),
      ]));

  Widget _actions(String st, Map? val, String ph, bool ks) {
    if (ks) {
      return const OracleGlassCard(child: Text('Kill-switch aktif — işlem yapılamaz.',
          style: TextStyle(fontSize: 12, color: OracleColors.red)));
    }
    final terminal = {'REJECTED', 'CANCELLED', 'COMPLETED'};
    final rows = <Widget>[];
    void btn(String label, IconData icon, Future<dynamic> Function() fn) {
      rows.add(OracleGradientButton(label, icon: icon, busy: _busy, onPressed: _busy ? null : () => _act(fn)));
      rows.add(const SizedBox(height: 8));
    }
    if (st == 'OPPORTUNITY_DETECTED') btn('Fırsatı kabul et', Icons.check, () => seoApi.evolutionAcceptOpportunity(widget.cycleId));
    if (!terminal.contains(st) && st != 'WAITING_FOR_HUMAN_REVIEW') {
      btn('Sonraki adımı çalıştır', Icons.skip_next, () => seoApi.evolutionStep(widget.cycleId));
    }
    final passed = val != null && val['status'] == 'VALIDATION_PASSED';
    if (st == 'WAITING_FOR_HUMAN_REVIEW') {
      if (passed) {
        btn('Release candidate onayla', Icons.verified, () => seoApi.evolutionApprove(widget.cycleId, 'release_candidate', ph, reason: 'onay'));
      } else {
        rows.add(const Padding(padding: EdgeInsets.only(bottom: 8), child: Text(
            'Doğrulama PASSED değil — release candidate UYGUN DEĞİL.',
            style: TextStyle(fontSize: 12, color: OracleColors.orange))));
      }
    }
    if (st == 'APPROVED_FOR_RELEASE_CANDIDATE') {
      btn('Release candidate hazırla', Icons.inventory_2, () => seoApi.evolutionReleaseCandidate(widget.cycleId));
    }
    if (!terminal.contains(st)) {
      rows.add(Row(children: [
        Expanded(child: OutlinedButton.icon(onPressed: _busy ? null : () => _act(() => seoApi.evolutionReject(widget.cycleId)),
            icon: const Icon(Icons.block, size: 16), label: const Text('Reddet'),
            style: OutlinedButton.styleFrom(foregroundColor: OracleColors.red))),
        const SizedBox(width: 8),
        Expanded(child: OutlinedButton.icon(onPressed: _busy ? null : () => _act(() => seoApi.evolutionCancel(widget.cycleId)),
            icon: const Icon(Icons.close, size: 16), label: const Text('İptal'))),
      ]));
    }
    if (rows.isEmpty) {
      return const OracleGlassCard(child: Text('Döngü sonlandı — işlem yok.', style: TextStyle(fontSize: 12, color: OracleColors.textMuted)));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
  }
}
