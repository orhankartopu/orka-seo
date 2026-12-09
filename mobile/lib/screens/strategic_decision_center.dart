import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../widgets/components.dart';

/// ORACLE ONE — Strategic Decision Center. GERÇEK backend verisi (mock yok).
/// Oracle'ın görüşü / varsayımı / kesin olmayan çıkarımı GÖRSEL olarak ayrılır.
/// Kullanıcı Oracle ile tartışabilir; Oracle görüşünü gerekçeyle korur veya değiştirir.
/// Execution BLOCKED; bu ekran yalnız stratejik muhakeme + karar akışıdır (canlı mutasyon yok).
class StrategicDecisionCenter extends StatelessWidget {
  const StrategicDecisionCenter({super.key});
  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 3,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Stratejik Karar Merkezi'),
          bottom: const TabBar(isScrollable: true, tabs: [
            Tab(text: 'Brief\'ler'),
            Tab(text: 'Oracle Konuşma'),
            Tab(text: 'Proaktif Gündem'),
          ]),
        ),
        body: const TabBarView(children: [
          _BriefsTab(),
          _ConversationTab(),
          _ProactiveTab(),
        ]),
      ),
    );
  }
}

const _tierColor = {
  'VERIFIED': OracleColors.green, 'USER_CONFIRMED': OracleColors.green,
  'OBSERVED': OracleColors.cyan, 'INFERRED': OracleColors.orange,
  'PROPOSED': OracleColors.violet, 'UNKNOWN': OracleColors.textMuted,
};

// ============================================================ BRIEFS
class _BriefsTab extends StatefulWidget {
  const _BriefsTab();
  @override
  State<_BriefsTab> createState() => _BriefsTabState();
}

class _BriefsTabState extends State<_BriefsTab> {
  final _q = TextEditingController();
  List<dynamic> _briefs = [];
  bool _loading = true, _analyzing = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }
  @override
  void dispose() { _q.dispose(); super.dispose(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final r = await seoApi.strategyBriefs();
      setState(() { _briefs = (r is Map && r['briefs'] is List) ? r['briefs'] : []; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _analyze() async {
    final q = _q.text.trim();
    if (q.isEmpty || _analyzing) return;
    setState(() => _analyzing = true);
    try {
      final r = await seoApi.strategyAnalyze(q);
      if (!mounted) return;
      _q.clear();
      await _load();
      if (r is Map && r['id'] != null) _openBrief(r['id'].toString());
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Analiz başarısız: $e')));
    } finally { if (mounted) setState(() => _analyzing = false); }
  }

  void _openBrief(String id) =>
      Navigator.push(context, MaterialPageRoute(builder: (_) => _BriefDetail(briefId: id)));

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(padding: const EdgeInsets.all(12), child: Row(children: [
        Expanded(child: TextField(controller: _q, onSubmitted: (_) => _analyze(),
          decoration: const InputDecoration(hintText: 'Stratejik soru (ör. marka otoritesini nasıl artırırız?)', isDense: true))),
        const SizedBox(width: 8),
        FilledButton(onPressed: _analyzing ? null : _analyze,
          child: _analyzing ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Text('Analiz')),
      ])),
      Expanded(child: _loading ? const LoadingView()
          : _error != null ? ErrorView('Yüklenemedi: $_error', _load)
          : _briefs.isEmpty ? const EmptyState('Henüz brief yok', subtitle: 'Bir stratejik soru sor.', icon: Icons.psychology_outlined)
          : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12),
              children: _briefs.map((b) => _briefCard(b as Map)).toList()))),
    ]);
  }

  Widget _briefCard(Map b) {
    final conf = (b['confidence'] as num?)?.toDouble();
    return Card(child: ListTile(
      title: Text(b['strategic_question']?.toString() ?? b['title']?.toString() ?? '—',
          maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const SizedBox(height: 4),
        Text('Öneri: ${b['recommended_strategy'] ?? '—'}', maxLines: 2, overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
        const SizedBox(height: 4),
        Row(children: [
          StatusBadge(b['status']?.toString() ?? 'draft'),
          const SizedBox(width: 8),
          if (conf != null) Text('güven ${(conf * 100).round()}%',
              style: TextStyle(fontSize: 11, color: conf >= 0.6 ? OracleColors.green : OracleColors.orange)),
        ]),
      ]),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => _openBrief(b['id'].toString()),
    ));
  }
}

// ============================================================ BRIEF DETAIL
class _BriefDetail extends StatefulWidget {
  final String briefId;
  const _BriefDetail({required this.briefId});
  @override
  State<_BriefDetail> createState() => _BriefDetailState();
}

class _BriefDetailState extends State<_BriefDetail> {
  Map? _brief;
  Map? _debate;
  bool _loading = true, _debating = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final r = await seoApi.strategyBrief(widget.briefId);
      setState(() { _brief = r is Map ? r : {}; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _runDebate() async {
    if (_debating) return;
    setState(() => _debating = true);
    try {
      final r = await seoApi.debateRun(widget.briefId);
      if (mounted) setState(() => _debate = r is Map ? r : {});
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Tartışma başarısız: $e')));
    } finally { if (mounted) setState(() => _debating = false); }
  }

  Future<void> _decide(Map h) async {
    final ok = await confirmAction(context, title: 'Karar: ${h['label']}',
        message: '"${h['description']}" seçeneğini karar olarak kaydet? (Canlı SEO değişikliği YAPILMAZ — yalnız karar + preview akışı.)');
    if (ok != true || !mounted) return;
    try {
      await seoApi.strategyDecide(widget.briefId, h['label'].toString(), 'Mobil karar');
      await _load();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Karar kaydedildi (oracle_decisions).')));
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Kaydedilemedi: $e')));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Strategic Brief')),
      body: _loading ? const LoadingView() : _error != null ? ErrorView('Yüklenemedi: $_error', _load)
          : ListView(padding: const EdgeInsets.all(12), children: _body(_brief ?? {})),
    );
  }

  List<Widget> _body(Map b) {
    final conf = (b['confidence'] as num?)?.toDouble() ?? 0;
    final hyps = (b['hypotheses'] is List) ? b['hypotheses'] as List : [];
    final unknowns = (b['unknowns'] is List) ? b['unknowns'] as List : [];
    final evidence = (b['evidence'] is List) ? b['evidence'] as List : [];
    return [
      SectionCard('Problem', [
        Text(b['strategic_question']?.toString() ?? '—', style: const TextStyle(fontWeight: FontWeight.w600)),
        const SizedBox(height: 8),
        Row(children: [
          Expanded(child: MetricCard('Durum', b['status']?.toString() ?? '—')),
          Expanded(child: MetricCard('Güven', '${(conf * 100).round()}%',
              valueColor: conf >= 0.6 ? OracleColors.green : OracleColors.orange)),
        ]),
      ]),
      if (b['status'] == 'decided')
        const CaveatBanner('Karar verildi ve oracle_decisions\'a yazıldı. Execution BLOCKED — canlı değişiklik yok.'),
      SectionCard('Oracle\'ın Önerisi (çıkarım — onay bekler)', [
        Text(b['recommended_strategy']?.toString() ?? '—'),
        const SizedBox(height: 6),
        Text(b['rationale']?.toString() ?? '', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
      ]),
      SectionCard('Kanıt (izlenebilir, güven seviyeli)', evidence.isEmpty
          ? [const Text('Doğrudan kanıt referansı yok — öneri çıkarım düzeyinde.', style: TextStyle(fontSize: 12, color: OracleColors.orange))]
          : evidence.take(8).map((e) => _evidenceRow(e as Map)).toList()),
      SectionCard('Hipotezler & Alternatifler (skorlu)', hyps.map((h) => _hypRow(h as Map, b['status'] == 'decided')).toList()),
      SectionCard('Bilinmeyenler (uydurulmaz)', unknowns.isEmpty
          ? [const Text('Belirgin eksik yok.', style: TextStyle(fontSize: 12, color: OracleColors.textMuted))]
          : unknowns.take(8).map((u) => Row(children: [
              const Icon(Icons.help_outline, size: 13, color: OracleColors.textMuted), const SizedBox(width: 6),
              Expanded(child: Text(u.toString(), style: const TextStyle(fontSize: 12, color: OracleColors.textDim))),
            ])).toList()),
      const SizedBox(height: 4),
      SizedBox(width: double.infinity, child: OutlinedButton.icon(
        onPressed: _debating ? null : _runDebate,
        icon: _debating ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.forum_outlined),
        label: const Text('Oracle kendisiyle tartışsın (6 rol)'))),
      if (_debate != null) _debateCard(_debate!),
      const SizedBox(height: 24),
    ];
  }

  Widget _evidenceRow(Map e) {
    final tier = e['tier']?.toString() ?? 'UNKNOWN';
    final c = _tierColor[tier] ?? OracleColors.textMuted;
    return Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
      Expanded(child: Text(e['claim']?.toString() ?? '—', style: const TextStyle(fontSize: 12))),
      Container(padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(6)),
        child: Text(tier, style: TextStyle(fontSize: 8, color: c, fontWeight: FontWeight.w700))),
    ]));
  }

  Widget _hypRow(Map h, bool decided) {
    final rec = h['is_recommended'] == true;
    final score = (h['score'] as num?)?.toDouble() ?? 0;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 4), padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: rec ? accent.withValues(alpha: 0.08) : OracleColors.surface,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: rec ? accent.withValues(alpha: 0.4) : OracleColors.border)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Text(h['label']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(width: 6),
          if (rec) const StatusBadge('ÖNERİLEN', kind: 'success'),
          if ((h['kind']?.toString() ?? '') == 'no_action') const StatusBadge('baseline'),
          const Spacer(),
          Text('skor ${score.toStringAsFixed(2)}', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
        ]),
        const SizedBox(height: 4),
        Text(h['description']?.toString() ?? '', style: const TextStyle(fontSize: 12)),
        if ((h['failure_condition']?.toString() ?? '').isNotEmpty && h['failure_condition'] != '—')
          Padding(padding: const EdgeInsets.only(top: 4),
              child: Text('Başarısızlık: ${h['failure_condition']}', style: const TextStyle(fontSize: 10, color: OracleColors.orange))),
        if (!decided && (h['kind']?.toString() ?? '') != 'no_action')
          Align(alignment: Alignment.centerRight, child: TextButton(onPressed: () => _decide(h), child: const Text('Bu kararı ver'))),
      ]),
    );
  }

  Widget _debateCard(Map d) {
    final turns = (d['turns'] is List) ? d['turns'] as List : [];
    final unresolved = (d['unresolved_objections'] is List) ? d['unresolved_objections'] as List : [];
    return SectionCard('Tartışma (${d['reasoning_mode']})', [
      ...turns.map((t) => Padding(padding: const EdgeInsets.symmetric(vertical: 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text((t as Map)['role']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 11, color: OracleColors.cyan)),
          Text(t['output']?.toString() ?? '', style: const TextStyle(fontSize: 12)),
        ]))),
      const Divider(color: OracleColors.border),
      Text('Nihai: ${d['final_opinion']}', style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
      if (unresolved.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6),
          child: Text('Çözülmemiş itirazlar: ${unresolved.join(" | ")}', style: const TextStyle(fontSize: 11, color: OracleColors.orange))),
    ]);
  }
}

// ============================================================ CONVERSATION
class _ConversationTab extends StatefulWidget {
  const _ConversationTab();
  @override
  State<_ConversationTab> createState() => _ConversationTabState();
}

class _ConversationTabState extends State<_ConversationTab> {
  final _input = TextEditingController();
  String? _cid;
  List<dynamic> _messages = [];
  bool _busy = false;
  bool _evidenceMode = false;

  @override
  void dispose() { _input.dispose(); super.dispose(); }

  Future<void> _ensure() async {
    if (_cid != null) return;
    final r = await seoApi.conversationStart(mode: 'STRATEGIC');
    _cid = (r is Map) ? r['conversation_id']?.toString() : null;
  }

  Future<void> _send({bool challenge = false}) async {
    final t = _input.text.trim();
    if (t.isEmpty || _busy) return;
    setState(() => _busy = true);
    try {
      await _ensure();
      if (_cid == null) return;
      if (challenge) {
        await seoApi.conversationChallenge(_cid!, t, providesEvidence: _evidenceMode);
      } else {
        await seoApi.conversationMessage(_cid!, t);
      }
      _input.clear();
      final c = await seoApi.conversationGet(_cid!);
      if (mounted) setState(() => _messages = (c is Map && c['messages'] is List) ? c['messages'] : []);
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally { if (mounted) setState(() => _busy = false); }
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      const Padding(padding: EdgeInsets.all(12),
        child: CaveatBanner('Oracle görüşünü KANITLA korur veya değiştirir — sırf memnun etmek için fikir değiştirmez. "Kanıt" açıkken itirazın kanıt olarak işlenir.')),
      Expanded(child: _messages.isEmpty
          ? const EmptyState('Oracle ile stratejik konuşma', subtitle: 'Bir mesaj yaz; "İtiraz et" ile tartış.', icon: Icons.forum_outlined)
          : ListView(padding: const EdgeInsets.all(12), children: _messages.map((m) => _msg(m as Map)).toList())),
      SwitchListTile(dense: true, value: _evidenceMode, onChanged: (v) => setState(() => _evidenceMode = v),
          title: const Text('İtirazım kanıt içeriyor', style: TextStyle(fontSize: 12))),
      Padding(padding: const EdgeInsets.all(8), child: Row(children: [
        Expanded(child: TextField(controller: _input, onSubmitted: (_) => _send(),
          decoration: const InputDecoration(hintText: 'Mesaj / itiraz', isDense: true))),
        IconButton(onPressed: _busy ? null : () => _send(), icon: const Icon(Icons.send), tooltip: 'Gönder'),
        TextButton(onPressed: _busy ? null : () => _send(challenge: true), child: const Text('İtiraz et')),
      ])),
    ]);
  }

  Widget _msg(Map m) {
    final role = m['role']?.toString() ?? '';
    final isUser = role == 'user';
    final stance = m['stance']?.toString();
    final op = m['opinion'];
    final conf = (op is Map && op['confidence'] is num) ? (op['confidence'] as num).toDouble() : null;
    return Align(alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 4), padding: const EdgeInsets.all(10),
        constraints: const BoxConstraints(maxWidth: 320),
        decoration: BoxDecoration(
          color: isUser ? accent.withValues(alpha: 0.12) : OracleColors.surface,
          borderRadius: BorderRadius.circular(12), border: Border.all(color: OracleColors.border)),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(mainAxisSize: MainAxisSize.min, children: [
            Text(isUser ? 'Sen' : 'Oracle', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700,
                color: isUser ? accent : OracleColors.cyan)),
            if (stance != null && stance != 'neutral') ...[
              const SizedBox(width: 6),
              StatusBadge(stance, kind: stance == 'disagree' ? 'warning' : 'default'),
            ],
            if (conf != null) ...[const SizedBox(width: 6),
              Text('güven ${(conf * 100).round()}%', style: const TextStyle(fontSize: 9, color: OracleColors.textMuted))],
          ]),
          const SizedBox(height: 4),
          Text(m['content']?.toString() ?? '', style: const TextStyle(fontSize: 13)),
          if (op is Map && op['change_reason'] != null)
            Padding(padding: const EdgeInsets.only(top: 4),
                child: Text('Gerekçe: ${op['change_reason']}', style: const TextStyle(fontSize: 10, color: OracleColors.textDim))),
        ]),
      ));
  }
}

// ============================================================ PROACTIVE
class _ProactiveTab extends StatefulWidget {
  const _ProactiveTab();
  @override
  State<_ProactiveTab> createState() => _ProactiveTabState();
}

class _ProactiveTabState extends State<_ProactiveTab> {
  List<dynamic> _insights = [];
  bool _loading = true, _scanning = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final r = await seoApi.proactiveInsights();
      setState(() { _insights = (r is Map && r['insights'] is List) ? r['insights'] : []; _loading = false; });
    } catch (e) { setState(() { _error = e.toString(); _loading = false; }); }
  }

  Future<void> _scan() async {
    if (_scanning) return;
    setState(() => _scanning = true);
    try { await seoApi.proactiveScan(); await _load(); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Tarama başarısız: $e'))); }
    finally { if (mounted) setState(() => _scanning = false); }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _scanning ? null : _scan,
        icon: _scanning ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.radar),
        label: const Text('Tara')),
      body: _loading ? const LoadingView() : _error != null ? ErrorView('Yüklenemedi: $_error', _load)
          : _insights.isEmpty ? const EmptyState('Gündem yok', subtitle: '"Tara" ile Oracle önemli olayları keşfetsin.', icon: Icons.radar)
          : RefreshIndicator(onRefresh: _load, child: ListView(padding: const EdgeInsets.all(12),
              children: _insights.map((i) => _card(i as Map)).toList())),
    );
  }

  Widget _card(Map i) {
    final imp = (i['importance'] as num?)?.toDouble() ?? 0;
    return Card(child: Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: Text(i['title']?.toString() ?? '—', style: const TextStyle(fontWeight: FontWeight.w700))),
        Text('önem ${(imp * 100).round()}%', style: TextStyle(fontSize: 11, color: imp >= 0.6 ? OracleColors.orange : OracleColors.textMuted)),
      ]),
      const SizedBox(height: 6),
      Text('Keşif: ${i['finding'] ?? '—'}', style: const TextStyle(fontSize: 12, color: OracleColors.textDim)),
      const SizedBox(height: 4),
      Text('Görüşüm: ${i['oracle_opinion'] ?? '—'}', style: const TextStyle(fontSize: 12)),
      Text('Alternatif: ${i['alternative_view'] ?? '—'}', style: const TextStyle(fontSize: 11, color: OracleColors.textMuted)),
      const SizedBox(height: 4),
      Text('Kararın: ${i['decision_requested'] ?? '—'}', style: const TextStyle(fontSize: 12, color: OracleColors.cyan)),
      const SizedBox(height: 8),
      Row(children: [
        TextButton(onPressed: () => _discuss(i['id'].toString()), child: const Text('Tartış')),
        TextButton(onPressed: () => _dismiss(i['id'].toString()), child: const Text('Reddet', style: TextStyle(color: OracleColors.textMuted))),
      ]),
    ])));
  }

  Future<void> _discuss(String id) async {
    try { await seoApi.proactiveDiscuss(id); await _load();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Konuşma açıldı (Oracle Konuşma sekmesi).')));
    } catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }

  Future<void> _dismiss(String id) async {
    try { await seoApi.proactiveDismiss(id); await _load(); }
    catch (e) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e'))); }
  }
}
