import 'package:flutter/material.dart';
import '../core/theme/oracle_colors.dart';

/// Tasarım sistemi — Premium Dark Intelligence OS (Phase 15). Token'lar tek kaynaktan
/// (OracleColors) gelir; eski ekranlar bu alias'larla otomatik yeni paleti alır.
const accent = OracleColors.purple;   // Oracle kimliği: mor
const cardBg = OracleColors.surface;
const bgDark = OracleColors.bg;

/// Durum → renk (yeşil=doğrulanmış başarı, turuncu=uyarı, kırmızı=hata). Tek kaynak: OracleColors.
Color statusColor(String? s) => OracleColors.status(s);

class StatusBadge extends StatelessWidget {
  final String text;
  final String? kind;
  const StatusBadge(this.text, {super.key, this.kind});
  @override
  Widget build(BuildContext context) {
    final c = statusColor(kind ?? text);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(6)),
      child: Text(text, style: TextStyle(color: c, fontSize: 11, fontWeight: FontWeight.w600)),
    );
  }
}

class MetricCard extends StatelessWidget {
  final String label;
  final String value;
  final Color? valueColor;
  final VoidCallback? onTap;
  const MetricCard(this.label, this.value, {super.key, this.valueColor, this.onTap});
  @override
  Widget build(BuildContext context) {
    return Card(
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(OracleSpace.radiusSm),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(label, style: const TextStyle(fontSize: 11, color: OracleColors.textDim), maxLines: 1, overflow: TextOverflow.ellipsis),
            const SizedBox(height: 4),
            Text(value, style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold, color: valueColor ?? OracleColors.text,
                fontFeatures: const [FontFeature.tabularFigures()]), maxLines: 1),
          ]),
        ),
      ),
    );
  }
}

/// WS-redesign — Premium KPI kartı (ikon + metrik adı + büyük değer + delta + durum).
/// highlighted=true → lime vurgulu ana kart (referans dili). Tabular figures.
class KpiCard extends StatelessWidget {
  final IconData icon;
  final String label;
  final String value;
  final Widget? delta;
  final bool highlighted;
  final VoidCallback? onTap;
  const KpiCard({super.key, required this.icon, required this.label, required this.value,
    this.delta, this.highlighted = false, this.onTap});
  @override
  Widget build(BuildContext context) {
    final onBg = highlighted ? OracleColors.onLime : OracleColors.text;
    final dim = highlighted ? OracleColors.onLime.withValues(alpha: 0.75) : OracleColors.textDim;
    return Container(
      decoration: BoxDecoration(
        gradient: highlighted ? OracleColors.limeGradient : null,
        color: highlighted ? null : OracleColors.surface,
        borderRadius: BorderRadius.circular(OracleSpace.radius),
        border: highlighted ? null : Border.all(color: OracleColors.border),
      ),
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          onTap: onTap, borderRadius: BorderRadius.circular(OracleSpace.radius),
          child: Padding(padding: const EdgeInsets.all(16), child: Column(
            crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              Row(children: [
                Container(padding: const EdgeInsets.all(6),
                  decoration: BoxDecoration(color: (highlighted ? OracleColors.onLime : OracleColors.lime).withValues(alpha: highlighted ? 0.12 : 0.14),
                    borderRadius: BorderRadius.circular(10)),
                  child: Icon(icon, size: 15, color: highlighted ? OracleColors.onLime : OracleColors.lime)),
                const SizedBox(width: 8),
                Expanded(child: Text(label, style: TextStyle(fontSize: 12, color: dim), maxLines: 1, overflow: TextOverflow.ellipsis)),
              ]),
              const SizedBox(height: 12),
              Text(value, style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: onBg, height: 1,
                  fontFeatures: const [FontFeature.tabularFigures()]), maxLines: 1, overflow: TextOverflow.ellipsis),
              if (delta != null) ...[const SizedBox(height: 8), delta!],
            ])),
        ),
      ),
    );
  }
}

/// Önceki döneme göre değişim rozeti; karşılaştırma verisi yoksa dürüst etiket.
class DeltaBadge extends StatelessWidget {
  final num? percent;
  final String suffix;
  const DeltaBadge(this.percent, {super.key, this.suffix = 'geçen döneme göre'});
  @override
  Widget build(BuildContext context) {
    if (percent == null) {
      return const Text('Karşılaştırma verisi yok', style: TextStyle(fontSize: 10, color: OracleColors.textMuted));
    }
    final up = percent! >= 0;
    final c = up ? OracleColors.green : OracleColors.red;
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Container(padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
        decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(999)),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Icon(up ? Icons.arrow_upward : Icons.arrow_downward, size: 10, color: c),
          const SizedBox(width: 2),
          Text('${percent!.abs().toStringAsFixed(1)}%', style: TextStyle(fontSize: 10, color: c, fontWeight: FontWeight.w700)),
        ])),
      const SizedBox(width: 6),
      Flexible(child: Text(suffix, style: const TextStyle(fontSize: 10, color: OracleColors.textMuted), maxLines: 1, overflow: TextOverflow.ellipsis)),
    ]);
  }
}

/// WS-redesign — bağımsız (paketsiz) yuvarlatılmış bar chart. Aktif seri lime, pasifler gri.
/// Her grafik bir soruya cevap verir; dekorasyon değildir. Veri yoksa EmptyState kullanılmalı.
class RoundedBarChart extends StatelessWidget {
  final List<({String label, double value})> data;
  final int? activeIndex;
  final double height;
  const RoundedBarChart(this.data, {super.key, this.activeIndex, this.height = 160});
  @override
  Widget build(BuildContext context) {
    if (data.isEmpty) {
      return SizedBox(height: height, child: const EmptyState('Zaman serisi verisi yok', icon: Icons.bar_chart_outlined));
    }
    final maxV = data.map((d) => d.value).fold<double>(0, (a, b) => b > a ? b : a);
    final active = activeIndex ?? data.indexWhere((d) => d.value == maxV);
    return Column(children: [
      SizedBox(height: height, child: CustomPaint(size: Size.infinite,
        painter: _BarPainter(data.map((d) => d.value).toList(), active, maxV == 0 ? 1 : maxV))),
      const SizedBox(height: 6),
      Row(mainAxisAlignment: MainAxisAlignment.spaceAround, children: data.map((d) =>
        Expanded(child: Text(d.label, textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 10, color: OracleColors.textMuted), maxLines: 1, overflow: TextOverflow.ellipsis))).toList()),
    ]);
  }
}

class _BarPainter extends CustomPainter {
  final List<double> values;
  final int active;
  final double maxV;
  _BarPainter(this.values, this.active, this.maxV);
  @override
  void paint(Canvas canvas, Size size) {
    final grid = Paint()..color = OracleColors.border..strokeWidth = 1;
    for (int i = 0; i <= 3; i++) {
      final y = size.height * i / 3;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }
    final n = values.length;
    final slot = size.width / n;
    final barW = slot * 0.5;
    for (int i = 0; i < n; i++) {
      final h = (values[i] / maxV) * (size.height - 8);
      final x = slot * i + (slot - barW) / 2;
      final rect = RRect.fromRectAndRadius(
        Rect.fromLTWH(x, size.height - h, barW, h), const Radius.circular(8));
      final p = Paint()..color = i == active ? OracleColors.lime : OracleColors.card3;
      canvas.drawRRect(rect, p);
    }
  }
  @override
  bool shouldRepaint(covariant _BarPainter old) => old.values != values || old.active != active;
}

class SectionCard extends StatelessWidget {
  final String title;
  final List<Widget> children;
  final Widget? trailing;
  const SectionCard(this.title, this.children, {super.key, this.trailing});
  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
            ?trailing,
          ]),
          const SizedBox(height: 8),
          ...children,
        ]),
      ),
    );
  }
}

class ActionChipButton extends StatelessWidget {
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  const ActionChipButton(this.icon, this.label, this.onTap, {super.key});
  @override
  Widget build(BuildContext context) {
    return ActionChip(
      avatar: Icon(icon, size: 16, color: accent),
      label: Text(label, style: const TextStyle(fontSize: 12)),
      onPressed: onTap,
    );
  }
}

class LoadingView extends StatelessWidget {
  const LoadingView({super.key});
  @override
  Widget build(BuildContext context) =>
      const Center(child: Padding(padding: EdgeInsets.all(28), child: CircularProgressIndicator()));
}

class ErrorView extends StatelessWidget {
  final String message;
  final VoidCallback onRetry;
  const ErrorView(this.message, this.onRetry, {super.key});
  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          const Icon(Icons.wifi_off, color: Colors.redAccent, size: 34),
          const SizedBox(height: 10),
          Text(message, textAlign: TextAlign.center),
          const SizedBox(height: 14),
          FilledButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: const Text('Tekrar dene')),
        ]),
      ),
    );
  }
}

class EmptyState extends StatelessWidget {
  final String title;
  final String? subtitle;
  final IconData icon;
  const EmptyState(this.title, {super.key, this.subtitle, this.icon = Icons.inbox_outlined});
  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(28),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Icon(icon, color: Colors.white38, size: 34),
          const SizedBox(height: 10),
          Text(title, style: const TextStyle(color: Colors.white70), textAlign: TextAlign.center),
          if (subtitle != null) ...[
            const SizedBox(height: 4),
            Text(subtitle!, style: const TextStyle(color: Colors.white38, fontSize: 12), textAlign: TextAlign.center),
          ],
        ]),
      ),
    );
  }
}

/// Onay gerektiren işlemler için confirm sheet (destructive korumalı).
Future<bool> confirmAction(BuildContext context, {required String title, required String message, String confirm = 'Onayla', bool destructive = false}) async {
  final r = await showModalBottomSheet<bool>(
    context: context,
    builder: (_) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(title, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
          const SizedBox(height: 8),
          Text(message, style: const TextStyle(color: Colors.white70)),
          const SizedBox(height: 18),
          Row(children: [
            Expanded(child: OutlinedButton(onPressed: () => Navigator.pop(context, false), child: const Text('Vazgeç'))),
            const SizedBox(width: 12),
            Expanded(child: FilledButton(
              style: destructive ? FilledButton.styleFrom(backgroundColor: Colors.redAccent) : null,
              onPressed: () => Navigator.pop(context, true), child: Text(confirm))),
          ]),
        ]),
      ),
    ),
  );
  return r ?? false;
}

/// WS6 — kanıt güveni çubuğu (0..1). Renkle BİRLİKTE sayı gösterir (renk tek başına durum iletmez).
class ConfidenceBar extends StatelessWidget {
  final double? value;
  final String label;
  const ConfidenceBar(this.value, {super.key, this.label = 'Kanıt güveni'});
  @override
  Widget build(BuildContext context) {
    final v = value;
    final c = v == null ? Colors.white38 : (v >= 0.6 ? OracleColors.green : (v >= 0.4 ? OracleColors.orange : OracleColors.red));
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
        Text(label, style: const TextStyle(fontSize: 11, color: Colors.white54)),
        Text(v == null ? 'ölçülmedi' : v.toStringAsFixed(2), style: TextStyle(fontSize: 11, color: c, fontWeight: FontWeight.w600)),
      ]),
      const SizedBox(height: 3),
      ClipRRect(borderRadius: BorderRadius.circular(3),
        child: LinearProgressIndicator(value: (v ?? 0).clamp(0, 1).toDouble(), minHeight: 5,
            backgroundColor: OracleColors.bg2, valueColor: AlwaysStoppedAnimation(c))),
    ]);
  }
}

/// WS6 — veri kalitesi uyarı bandı (örn. şişkin tarihsel SC). Görünür ve ölçülü.
class CaveatBanner extends StatelessWidget {
  final String text;
  const CaveatBanner(this.text, {super.key});
  @override
  Widget build(BuildContext context) => Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(color: OracleColors.orange.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(8), border: Border.all(color: OracleColors.orange.withValues(alpha: 0.3))),
      child: Row(children: [
        const Icon(Icons.warning_amber_outlined, color: OracleColors.orange, size: 16),
        const SizedBox(width: 8),
        Expanded(child: Text(text, style: const TextStyle(fontSize: 11, color: OracleColors.orange))),
      ]));
}

/// WS6 — "V2 — Shadow Evaluation" etiketi (production ile karışmasın).
/// Veri kaynağı/güven rozeti (Sprint 02 — veri dürüstlüğü).
/// SEEDED / VERIFIED / OBSERVED / MIXED / INFERRED / NOT_VERIFIED. Renk tek başına anlam taşımaz;
/// etiket metni her zaman görünür. Dokununca kaynak, tarih aralığı ve açıklama detayını açar.
Color dataStatusColor(String? s) {
  switch ((s ?? '').toUpperCase()) {
    case 'VERIFIED':
      return OracleColors.green;
    case 'OBSERVED':
      return OracleColors.cyan;
    case 'SEEDED':
    case 'MIXED':
      return OracleColors.orange;
    case 'INFERRED':
      return OracleColors.violet;
    default:
      return OracleColors.textMuted; // NOT_VERIFIED / UNKNOWN
  }
}

Widget _provRow(String k, String v) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(width: 112, child: Text(k, style: const TextStyle(fontSize: 12, color: OracleColors.textMuted))),
        Expanded(child: Text(v, style: const TextStyle(fontSize: 12, color: OracleColors.text))),
      ]));

void showProvenanceDetail(BuildContext context, Map? prov, String label) {
  final status = (prov?['status'] ?? 'NOT_VERIFIED').toString();
  final note = (prov?['note'] ?? '').toString();
  final provs = (prov?['provenances'] is List) ? (prov!['provenances'] as List).join(', ') : '—';
  final dr = prov?['date_range'];
  final dateRange = (dr is List && dr.length == 2) ? '${dr[0]} → ${dr[1]}' : 'yok (tarih boyutu eksik)';
  final rows = prov?['total_rows']?.toString() ?? '—';
  final lastImport = (prov?['last_import'] ?? '—').toString();
  final c = dataStatusColor(status);
  showModalBottomSheet(
    context: context,
    backgroundColor: OracleColors.surface,
    shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(18))),
    builder: (_) => Padding(
      padding: EdgeInsets.fromLTRB(18, 16, 18, 16 + MediaQuery.of(context).padding.bottom),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Icon(Icons.verified_outlined, color: c, size: 18),
          const SizedBox(width: 8),
          Expanded(child: Text('$label kaynağı: $status',
              style: TextStyle(color: c, fontWeight: FontWeight.w700, fontSize: 15))),
        ]),
        const SizedBox(height: 10),
        if (note.isNotEmpty) Text(note, style: const TextStyle(color: OracleColors.textDim, fontSize: 13, height: 1.35)),
        const SizedBox(height: 12),
        _provRow('Durum', status),
        _provRow('Provenance', provs),
        _provRow('Satır sayısı', rows),
        _provRow('Tarih aralığı', dateRange),
        _provRow('Son import', lastImport),
        const SizedBox(height: 14),
        SizedBox(width: double.infinity, child: FilledButton(onPressed: () => Navigator.pop(context), child: const Text('Kapat'))),
      ]),
    ),
  );
}

class ProvenanceBadge extends StatelessWidget {
  final Map? provenance;
  final String label;
  const ProvenanceBadge(this.provenance, {super.key, this.label = 'Veri'});
  @override
  Widget build(BuildContext context) {
    final status = (provenance?['status'] ?? 'NOT_VERIFIED').toString();
    final c = dataStatusColor(status);
    return InkWell(
      onTap: () => showProvenanceDetail(context, provenance, label),
      borderRadius: BorderRadius.circular(6),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
        decoration: BoxDecoration(
          color: c.withValues(alpha: 0.16),
          borderRadius: BorderRadius.circular(6),
          border: Border.all(color: c.withValues(alpha: 0.4)),
        ),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Icon(Icons.verified_outlined, size: 12, color: c),
          const SizedBox(width: 5),
          Text('$label: $status', style: TextStyle(color: c, fontSize: 10.5, fontWeight: FontWeight.w700)),
          const SizedBox(width: 3),
          Icon(Icons.info_outline, size: 11, color: c.withValues(alpha: 0.8)),
        ]),
      ),
    );
  }
}

class ShadowBadge extends StatelessWidget {
  const ShadowBadge({super.key});
  @override
  Widget build(BuildContext context) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: OracleColors.violet.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(6)),
      child: const Text('V2 — Shadow Evaluation', style: TextStyle(color: OracleColors.violet, fontSize: 10, fontWeight: FontWeight.w700)));
}

String timeAgo(String? iso) {
  if (iso == null || iso.isEmpty) return '—';
  final t = DateTime.tryParse(iso);
  if (t == null) return '—';
  final d = DateTime.now().toUtc().difference(t.toUtc());
  if (d.inMinutes < 1) return 'az önce';
  if (d.inMinutes < 60) return '${d.inMinutes} dk';
  if (d.inHours < 24) return '${d.inHours} sa';
  return '${d.inDays} gün';
}
