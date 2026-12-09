import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';

/// Oracle'a Sor — yerel RAG tabanlı, kaynaklı/kanıtlı soru-cevap.
/// `/rag/ask` (Ollama qwen2.5:3b + bge-m3) kullanır; yanıtla birlikte grounding durumu,
/// niyet, kaynaklar (gerçek marka/blog/sektör belgeleri) ve dürüst çekimserlik gösterilir.
/// Harici/ücretli AI yok. Yanıt uydurmaz; kaynak yoksa açıkça çekimser kalır.
class LaccScreen extends StatefulWidget {
  const LaccScreen({super.key});
  @override
  State<LaccScreen> createState() => _LaccScreenState();
}

class _LaccScreenState extends State<LaccScreen> {
  final _ctrl = TextEditingController();
  final _scroll = ScrollController();
  final List<_Exchange> _items = [];
  bool _busy = false;

  static const _examples = [
    'Hangi hizmetleri sunuyorum?',
    'WordPress site kurulumu sayfamı değerlendir',
    'Bu hafta hangi işleri yapmalıyım?',
    'Kasım 2026 sektör gelişmelerinde önemli olanlar neler?',
  ];

  Future<void> _ask([String? preset]) async {
    final q = (preset ?? _ctrl.text).trim();
    if (q.isEmpty || _busy) return;
    setState(() {
      _items.add(_Exchange(question: q));
      _ctrl.clear();
      _busy = true;
    });
    _jump();
    final ex = _items.last;
    final sw = Stopwatch()..start();
    try {
      final r = await laccApi.ragAsk(q);
      sw.stop();
      final m = (r is Map) ? r : <String, dynamic>{};
      ex.answer = (m['answer'] ?? '—').toString();
      ex.grounded = m['grounded'] == true;
      ex.abstained = m['abstained'] == true;
      ex.refused = m['refused'] == true;
      ex.intent = m['intent']?.toString();
      ex.evidenceMode = m['evidence_mode']?.toString();
      ex.caveat = m['caveat'] == true;
      ex.note = m['note']?.toString();
      ex.latencyMs = sw.elapsedMilliseconds;
      final gc = m['grounding_check'];
      if (gc is Map && gc['cited'] is List) {
        ex.cited = (gc['cited'] as List).map((e) => e.toString()).toList();
      }
      final src = m['sources'];
      if (src is List) {
        ex.sources = src.map<_Src>((s) {
          final sm = (s is Map) ? s : {};
          return _Src(
            document: (sm['document'] ?? '—').toString(),
            section: sm['section']?.toString(),
            collection: sm['collection']?.toString(),
            score: (sm['score'] is num) ? (sm['score'] as num).toDouble() : null,
            date: sm['date']?.toString(),
            preview: sm['preview']?.toString(),
          );
        }).toList();
      }
    } catch (e) {
      ex.error = '$e';
    } finally {
      if (mounted) setState(() => _busy = false);
      _jump();
    }
  }

  void _jump() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) {
          _scroll.animateTo(_scroll.position.maxScrollExtent,
              duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
        }
      });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Oracle\'a Sor')),
      body: Column(children: [
        _banner(),
        Expanded(
          child: _items.isEmpty
              ? _empty()
              : ListView.builder(
                  controller: _scroll,
                  padding: const EdgeInsets.fromLTRB(12, 4, 12, 12),
                  itemCount: _items.length,
                  itemBuilder: (_, i) => _exchangeCard(_items[i]),
                ),
        ),
        if (_busy) const LinearProgressIndicator(minHeight: 2, color: OracleColors.lime),
        _composer(),
      ]),
    );
  }

  Widget _banner() => Container(
        width: double.infinity,
        color: OracleColors.bg2,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        child: Text(
          'Yerel RAG · Ollama qwen2.5:3b. Yanıtlar gerçek marka/blog/sektör belgelerine dayanır; kaynak yoksa Oracle çekimser kalır (uydurmaz).',
          style: const TextStyle(fontSize: 11, color: OracleColors.textMuted),
        ),
      );

  Widget _empty() => SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const SizedBox(height: 24),
          const Icon(Icons.auto_awesome, color: OracleColors.lime, size: 40),
          const SizedBox(height: 12),
          const Text('Oracle\'a doğal Türkçe ile sor.',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: OracleColors.text)),
          const SizedBox(height: 4),
          const Text('Markan, içeriklerin ve sektör bilgisi üzerine; her yanıt kaynaklı.',
              style: TextStyle(fontSize: 13, color: OracleColors.textDim)),
          const SizedBox(height: 18),
          const Text('ÖRNEKLER', style: TextStyle(fontSize: 11, color: OracleColors.textMuted, letterSpacing: 1)),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final e in _examples)
              ActionChip(
                label: Text(e, style: const TextStyle(fontSize: 12)),
                onPressed: () => _ask(e),
                backgroundColor: OracleColors.card2,
                side: const BorderSide(color: OracleColors.border),
              ),
          ]),
        ]),
      );

  Widget _exchangeCard(_Exchange ex) {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      // Soru
      Align(
        alignment: Alignment.centerRight,
        child: Container(
          margin: const EdgeInsets.only(top: 12, bottom: 6, left: 40),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
          decoration: BoxDecoration(
            color: OracleColors.lime.withValues(alpha: 0.14),
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: OracleColors.lime.withValues(alpha: 0.35)),
          ),
          child: Text(ex.question, style: const TextStyle(color: OracleColors.text, fontWeight: FontWeight.w600)),
        ),
      ),
      // Yanıt
      if (ex.pending)
        const Padding(padding: EdgeInsets.all(10), child: Row(children: [
          SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2, color: OracleColors.lime)),
          SizedBox(width: 10), Text('Oracle düşünüyor…', style: TextStyle(color: OracleColors.textDim, fontSize: 13)),
        ]))
      else if (ex.error != null)
        _answerShell(child: Text('Bağlantı/hata: ${ex.error}', style: const TextStyle(color: OracleColors.red)))
      else
        _answerShell(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            _statusRow(ex),
            if (ex.caveat) ...[
              const SizedBox(height: 6),
              Row(children: const [
                Icon(Icons.info_outline, size: 14, color: OracleColors.orange),
                SizedBox(width: 6),
                Expanded(child: Text('Güçlü tek eşleşme yok; yanıt birden çok dolaylı kaynağın sentezi.',
                    style: TextStyle(fontSize: 11, color: OracleColors.orange))),
              ]),
            ],
            const SizedBox(height: 8),
            SelectableText(ex.answer ?? '—', style: const TextStyle(color: OracleColors.text, height: 1.35)),
            if (ex.sources.isNotEmpty) _sources(ex),
            if ((ex.note ?? '').isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(ex.note!, style: const TextStyle(fontSize: 11, color: OracleColors.textMuted, fontStyle: FontStyle.italic)),
            ],
            if (ex.taskable) _taskArea(ex),
          ]),
        ),
    ]);
  }

  /// AI yanıtını göreve dönüştürme alanı. Her yanıt OTOMATİK göreve dönüşmez; kullanıcı onayı şart.
  /// Oluşturulduktan sonra buton kaybolur (yinelenen görev önlenir).
  Widget _taskArea(_Exchange ex) {
    if (ex.taskId != null) {
      return Container(
        margin: const EdgeInsets.only(top: 10),
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: OracleColors.green.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: OracleColors.green.withValues(alpha: 0.35)),
        ),
        child: Row(children: [
          const Icon(Icons.task_alt, size: 16, color: OracleColors.green),
          const SizedBox(width: 8),
          Expanded(child: Text('Görev oluşturuldu · #${ex.taskId}  (${ex.taskStatus ?? 'backlog'})\nOperations → görevler\'de takip et.',
              style: const TextStyle(fontSize: 11.5, color: OracleColors.green))),
        ]),
      );
    }
    return Padding(
      padding: const EdgeInsets.only(top: 10),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        OutlinedButton.icon(
          onPressed: ex.creatingTask ? null : () => _convertToTask(ex),
          icon: ex.creatingTask
              ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2))
              : const Icon(Icons.add_task, size: 18),
          label: Text(ex.creatingTask ? 'Oluşturuluyor…' : 'Bunu göreve dönüştür'),
          style: OutlinedButton.styleFrom(
            foregroundColor: OracleColors.lime,
            side: const BorderSide(color: OracleColors.border),
          ),
        ),
        if (ex.taskError != null) ...[
          const SizedBox(height: 6),
          Text('Görev oluşturulamadı: ${ex.taskError}', style: const TextStyle(fontSize: 11, color: OracleColors.red)),
        ],
      ]),
    );
  }

  String _buildTaskDescription(_Exchange ex) {
    final b = StringBuffer();
    b.writeln('Oracle\'a Sor (yerel RAG) yanıtından üretildi.');
    b.writeln();
    b.writeln('Soru: ${ex.question}');
    b.writeln();
    final ans = (ex.answer ?? '').trim();
    b.writeln('Oracle yanıtı: ${ans.length > 600 ? '${ans.substring(0, 600)}…' : ans}');
    if (ex.sources.isNotEmpty) {
      b.writeln();
      b.writeln('Kaynaklar:');
      for (var i = 0; i < ex.sources.length; i++) {
        final s = ex.sources[i];
        b.writeln('- [Kaynak ${i + 1}] ${s.document}${(s.section ?? '').isNotEmpty ? ' — ${s.section}' : ''}'
            '${s.collection != null ? ' (${s.collection})' : ''}');
      }
    }
    b.writeln();
    b.writeln('Gerekçe: Kullanıcı sorusu + grounded RAG yanıtı · niyet: ${ex.intent ?? '—'} · mod: ${ex.evidenceMode ?? '—'}'
        '${ex.cited.isNotEmpty ? ' · atıf: ${ex.cited.join(',')}' : ''}.');
    return b.toString();
  }

  Future<void> _convertToTask(_Exchange ex) async {
    final titleCtrl = TextEditingController(
        text: ex.question.length > 70 ? '${ex.question.substring(0, 70)}…' : ex.question);
    final desc = _buildTaskDescription(ex);
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: OracleColors.surface,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(18))),
      builder: (sheetCtx) => StatefulBuilder(
        builder: (sheetCtx, setSheet) => Padding(
          padding: EdgeInsets.fromLTRB(16, 16, 16, 16 + MediaQuery.of(sheetCtx).viewInsets.bottom + MediaQuery.of(sheetCtx).padding.bottom),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: const [
              Icon(Icons.add_task, color: OracleColors.lime, size: 18),
              SizedBox(width: 8),
              Text('Görev önizlemesi', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: OracleColors.text)),
            ]),
            const SizedBox(height: 4),
            const Text('Oracle\'ın önerdiği görevi onayla. Onaylamadan görev oluşmaz.',
                style: TextStyle(fontSize: 11.5, color: OracleColors.textMuted)),
            const SizedBox(height: 12),
            const Text('BAŞLIK', style: TextStyle(fontSize: 10.5, color: OracleColors.textMuted, letterSpacing: 1)),
            const SizedBox(height: 4),
            TextField(controller: titleCtrl, maxLines: 2, style: const TextStyle(fontSize: 14)),
            const SizedBox(height: 12),
            const Text('AÇIKLAMA / GEREKÇE / KAYNAKLAR', style: TextStyle(fontSize: 10.5, color: OracleColors.textMuted, letterSpacing: 1)),
            const SizedBox(height: 4),
            Container(
              constraints: const BoxConstraints(maxHeight: 220),
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(color: OracleColors.card2, borderRadius: BorderRadius.circular(10)),
              child: SingleChildScrollView(child: Text(desc, style: const TextStyle(fontSize: 12, color: OracleColors.textDim, height: 1.35))),
            ),
            const SizedBox(height: 14),
            Row(children: [
              Expanded(child: OutlinedButton(onPressed: () => Navigator.pop(sheetCtx), child: const Text('Vazgeç'))),
              const SizedBox(width: 10),
              Expanded(
                child: FilledButton(
                  onPressed: () async {
                    final title = titleCtrl.text.trim();
                    if (title.length < 2) return;
                    Navigator.pop(sheetCtx);
                    await _submitTask(ex, title, desc);
                  },
                  child: const Text('Görevi oluştur'),
                ),
              ),
            ]),
          ]),
        ),
      ),
    );
    titleCtrl.dispose();
  }

  Future<void> _submitTask(_Exchange ex, String title, String desc) async {
    if (ex.creatingTask || ex.taskId != null) return; // yinelenen görevi engelle
    setState(() { ex.creatingTask = true; ex.taskError = null; });
    try {
      final r = await seoApi.createTask(title: title, description: desc);
      final m = (r is Map) ? r : {};
      final id = m['id']?.toString();
      if (id == null || id.isEmpty) throw Exception('Görev ID dönmedi');
      setState(() { ex.taskId = id; ex.taskStatus = m['status']?.toString() ?? 'backlog'; });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Görev oluşturuldu: #$id'), backgroundColor: OracleColors.card3));
      }
    } catch (e) {
      setState(() => ex.taskError = '$e');
    } finally {
      if (mounted) setState(() => ex.creatingTask = false);
    }
  }

  Widget _answerShell({required Widget child}) => Container(
        margin: const EdgeInsets.only(right: 40, bottom: 4),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: OracleColors.surface,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: OracleColors.border),
        ),
        child: child,
      );

  Widget _statusRow(_Exchange ex) {
    final chips = <Widget>[];
    if (ex.refused) {
      chips.add(_badge('Reddedildi', OracleColors.red));
    } else if (ex.abstained) {
      chips.add(_badge('Çekimser', OracleColors.orange));
    } else if (ex.grounded) {
      chips.add(_badge(ex.evidenceMode == 'synthesis' ? 'Sentez' : 'Kaynaklı', OracleColors.green));
    }
    if ((ex.intent ?? '').isNotEmpty) chips.add(_badge('niyet: ${ex.intent}', OracleColors.cyan));
    if (ex.cited.isNotEmpty) chips.add(_badge('atıf: ${ex.cited.map((c) => '[$c]').join(' ')}', OracleColors.limeMuted));
    if (ex.latencyMs != null) chips.add(_badge('${(ex.latencyMs! / 1000).toStringAsFixed(1)}s', OracleColors.textMuted));
    return Wrap(spacing: 6, runSpacing: 6, children: chips);
  }

  Widget _badge(String t, Color c) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
        decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(6)),
        child: Text(t, style: TextStyle(color: c, fontSize: 10.5, fontWeight: FontWeight.w600)),
      );

  Widget _sources(_Exchange ex) => Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: Padding(
          padding: const EdgeInsets.only(top: 6),
          child: ExpansionTile(
            tilePadding: EdgeInsets.zero,
            childrenPadding: const EdgeInsets.only(bottom: 4),
            title: Text('Kaynaklar (${ex.sources.length})',
                style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: OracleColors.lime)),
            children: [
              for (var i = 0; i < ex.sources.length; i++) _sourceRow(i + 1, ex.sources[i]),
            ],
          ),
        ),
      );

  Widget _sourceRow(int n, _Src s) {
    final meta = [
      if ((s.collection ?? '').isNotEmpty) s.collection!,
      if (s.score != null) 'skor ${s.score!.toStringAsFixed(2)}',
      if ((s.date ?? '').isNotEmpty) s.date!,
    ].join(' · ');
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('[Kaynak $n] ${s.document}${(s.section ?? '').isNotEmpty ? ' — ${s.section}' : ''}',
            style: const TextStyle(fontSize: 12, color: OracleColors.text, fontWeight: FontWeight.w600)),
        if (meta.isNotEmpty) Text(meta, style: const TextStyle(fontSize: 10.5, color: OracleColors.textMuted)),
        if ((s.preview ?? '').isNotEmpty)
          Text(s.preview!, maxLines: 2, overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
      ]),
    );
  }

  Widget _composer() => SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(10, 6, 10, 8),
          child: Row(children: [
            Expanded(
              child: TextField(
                controller: _ctrl,
                enabled: !_busy,
                minLines: 1,
                maxLines: 4,
                textInputAction: TextInputAction.send,
                decoration: const InputDecoration(hintText: 'Oracle\'a sor…'),
                onSubmitted: (_) => _ask(),
              ),
            ),
            const SizedBox(width: 8),
            FloatingActionButton.small(
              onPressed: _busy ? null : () => _ask(),
              backgroundColor: _busy ? OracleColors.card3 : OracleColors.lime,
              foregroundColor: OracleColors.onLime,
              elevation: 0,
              child: const Icon(Icons.send),
            ),
          ]),
        ),
      );

  @override
  void dispose() {
    _ctrl.dispose();
    _scroll.dispose();
    super.dispose();
  }
}

class _Exchange {
  final String question;
  String? answer;
  String? error;
  bool grounded = false;
  bool abstained = false;
  bool refused = false;
  bool caveat = false;
  String? intent;
  String? evidenceMode;
  String? note;
  int? latencyMs;
  List<String> cited = [];
  List<_Src> sources = [];
  // Sprint 02 — AI → görev
  String? taskId;
  String? taskStatus;
  bool creatingTask = false;
  String? taskError;
  _Exchange({required this.question});
  bool get pending => answer == null && error == null;
  // Yalnız anlamlı grounded yanıtlar göreve dönüştürülebilir (çekimser/red/hata değil).
  bool get taskable => error == null && grounded && !abstained && !refused;
}

class _Src {
  final String document;
  final String? section;
  final String? collection;
  final double? score;
  final String? date;
  final String? preview;
  _Src({required this.document, this.section, this.collection, this.score, this.date, this.preview});
}
