import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../../core/theme/oracle_colors.dart';

/// Premium cam kart — ince kenar, yumuşak yükseklik, opsiyonel gradyan/dokunma.
class OracleGlassCard extends StatelessWidget {
  final Widget child;
  final EdgeInsets padding;
  final VoidCallback? onTap;
  final Gradient? gradient;
  final Color? borderColor;
  const OracleGlassCard({super.key, required this.child, this.padding = const EdgeInsets.all(14),
    this.onTap, this.gradient, this.borderColor});
  @override
  Widget build(BuildContext context) {
    final card = Container(
      decoration: BoxDecoration(
        gradient: gradient,
        color: gradient == null ? OracleColors.surface : null,
        borderRadius: BorderRadius.circular(OracleSpace.radius),
        border: Border.all(color: borderColor ?? OracleColors.border, width: 1),
        boxShadow: const [BoxShadow(color: Color(0x33000000), blurRadius: 18, offset: Offset(0, 8))],
      ),
      padding: padding,
      child: child,
    );
    if (onTap == null) return card;
    return Material(color: Colors.transparent, child: InkWell(
      onTap: onTap, borderRadius: BorderRadius.circular(OracleSpace.radius), child: card));
  }
}

/// Bölüm başlığı — opsiyonel ikon + sağ aksiyon.
class OracleSectionHeader extends StatelessWidget {
  final String title;
  final IconData? icon;
  final Widget? trailing;
  const OracleSectionHeader(this.title, {super.key, this.icon, this.trailing});
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(4, 4, 4, 8),
    child: Row(children: [
      if (icon != null) ...[Icon(icon, size: 16, color: OracleColors.violet), const SizedBox(width: 6)],
      Expanded(child: Text(title, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: OracleColors.text, letterSpacing: 0.2))),
      ?trailing,
    ]),
  );
}

/// Yükleme sırasında gerçek değere sayan metrik kartı.
class OracleMetricCard extends StatelessWidget {
  final String label;
  final num? value;          // null → "Veri yok"
  final String? suffix;      // ör. "%"
  final IconData? icon;
  final Color accentColor;
  final VoidCallback? onTap;
  const OracleMetricCard(this.label, this.value, {super.key, this.suffix, this.icon,
    this.accentColor = OracleColors.purple, this.onTap});
  @override
  Widget build(BuildContext context) {
    return OracleGlassCard(onTap: onTap, padding: const EdgeInsets.all(12), child: Column(
      crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        Row(children: [
          if (icon != null) ...[Icon(icon, size: 14, color: accentColor), const SizedBox(width: 5)],
          Expanded(child: Text(label, style: const TextStyle(fontSize: 11, color: OracleColors.textDim),
            maxLines: 1, overflow: TextOverflow.ellipsis)),
        ]),
        const SizedBox(height: 6),
        value == null
            ? const Text('Veri yok', style: TextStyle(fontSize: 14, color: OracleColors.textMuted, fontWeight: FontWeight.w600))
            : OracleAnimatedCounter(value: value!, suffix: suffix, color: accentColor),
      ]),
    );
  }
}

/// 0'dan gerçek değere animasyonlu sayaç.
class OracleAnimatedCounter extends StatelessWidget {
  final num value;
  final String? suffix;
  final Color color;
  final double fontSize;
  const OracleAnimatedCounter({super.key, required this.value, this.suffix, this.color = OracleColors.text, this.fontSize = 22});
  @override
  Widget build(BuildContext context) {
    final isInt = value is int || value == value.roundToDouble();
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: value.toDouble()),
      duration: OracleMotion.counter, curve: OracleMotion.curve,
      builder: (_, v, _) => Text(
        '${isInt ? v.round() : v.toStringAsFixed(1)}${suffix ?? ''}',
        style: TextStyle(fontSize: fontSize, fontWeight: FontWeight.w800, color: color, letterSpacing: -0.5)),
    );
  }
}

/// Animasyonlu gradyan buton.
class OracleGradientButton extends StatelessWidget {
  final String label;
  final IconData? icon;
  final VoidCallback? onPressed;
  final bool busy;
  const OracleGradientButton(this.label, {super.key, this.icon, this.onPressed, this.busy = false});
  @override
  Widget build(BuildContext context) {
    return Material(color: Colors.transparent, child: InkWell(
      onTap: busy ? null : onPressed, borderRadius: BorderRadius.circular(OracleSpace.radius),
      child: AnimatedContainer(duration: OracleMotion.fast,
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 13),
        decoration: BoxDecoration(
          gradient: onPressed == null ? null : OracleColors.purpleGradient,
          color: onPressed == null ? OracleColors.surface : null,
          borderRadius: BorderRadius.circular(OracleSpace.radius),
          boxShadow: onPressed == null ? null : const [BoxShadow(color: Color(0x558B5CF6), blurRadius: 16, offset: Offset(0, 6))],
        ),
        child: Row(mainAxisAlignment: MainAxisAlignment.center, mainAxisSize: MainAxisSize.min, children: [
          if (busy) const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
          else if (icon != null) Icon(icon, size: 18, color: Colors.white),
          const SizedBox(width: 8),
          Text(label, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 14)),
        ]),
      ),
    ));
  }
}

/// Oracle AI aktivite göstergesi — GERÇEK backend durumunu yansıtır (sahte çalışma göstermez).
/// idle/analyzing/thinking/collecting/executing/verifying/done/error durumuna göre animasyon.
class OracleAiActivity extends StatefulWidget {
  final String state;   // idle|analyzing|thinking|collecting|executing|verifying|done|error
  final String? label;
  final double size;
  const OracleAiActivity({super.key, required this.state, this.label, this.size = 44});
  @override
  State<OracleAiActivity> createState() => _OracleAiActivityState();
}

class _OracleAiActivityState extends State<OracleAiActivity> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400))..repeat();
  @override
  void dispose() { _c.dispose(); super.dispose(); }

  bool get _active => !["idle", "done", "error"].contains(widget.state);
  Color get _color => switch (widget.state) {
    'done' => OracleColors.green, 'error' => OracleColors.red, 'idle' => OracleColors.textMuted,
    'verifying' => OracleColors.cyan, 'executing' => OracleColors.violet, _ => OracleColors.purple };

  static const _labels = {
    'idle': 'Beklemede', 'analyzing': 'Analiz ediyor', 'thinking': 'Düşünüyor',
    'collecting': 'Veri topluyor', 'executing': 'İşlem yürütüyor', 'verifying': 'Doğruluyor',
    'done': 'Tamamlandı', 'error': 'Hata oluştu'};

  @override
  Widget build(BuildContext context) {
    return Row(mainAxisSize: MainAxisSize.min, children: [
      SizedBox(width: widget.size, height: widget.size, child: AnimatedBuilder(animation: _c, builder: (_, _) =>
        CustomPaint(painter: _RingPainter(_active ? _c.value : 0, _color, _active)))),
      if (widget.label != null || _labels[widget.state] != null) ...[
        const SizedBox(width: 10),
        Text(widget.label ?? _labels[widget.state]!, style: TextStyle(color: _color, fontWeight: FontWeight.w600, fontSize: 13)),
      ],
    ]);
  }
}

class _RingPainter extends CustomPainter {
  final double t;
  final Color color;
  final bool active;
  _RingPainter(this.t, this.color, this.active);
  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final r = size.width / 2 - 3;
    canvas.drawCircle(c, r, Paint()..style = PaintingStyle.stroke..strokeWidth = 3..color = color.withValues(alpha: 0.18));
    if (!active) {
      canvas.drawCircle(c, 4, Paint()..color = color.withValues(alpha: 0.7));
      return;
    }
    final sweep = math.pi * 1.2;
    canvas.drawArc(Rect.fromCircle(center: c, radius: r), t * 2 * math.pi, sweep,
      false, Paint()..style = PaintingStyle.stroke..strokeWidth = 3..strokeCap = StrokeCap.round..color = color);
  }
  @override
  bool shouldRepaint(_RingPainter old) => old.t != t || old.color != color || old.active != active;
}

/// Doğrusal ilerleme çubuğu — gerçek değere animasyonlu.
class OracleProgressBar extends StatelessWidget {
  final double value;   // 0..1
  final Color color;
  final double height;
  const OracleProgressBar(this.value, {super.key, this.color = OracleColors.purple, this.height = 7});
  @override
  Widget build(BuildContext context) {
    return ClipRRect(borderRadius: BorderRadius.circular(height),
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: value.clamp(0, 1)), duration: OracleMotion.slow, curve: OracleMotion.curve,
        builder: (_, v, _) => Stack(children: [
          Container(height: height, color: OracleColors.glass),
          FractionallySizedBox(widthFactor: v, child: Container(height: height,
            decoration: BoxDecoration(gradient: LinearGradient(colors: [color.withValues(alpha: 0.7), color])))),
        ]),
      ),
    );
  }
}

/// Durum rozeti (premium).
class OracleBadge extends StatelessWidget {
  final String text;
  final String? kind;
  const OracleBadge(this.text, {super.key, this.kind});
  @override
  Widget build(BuildContext context) {
    final c = OracleColors.status(kind ?? text);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
      decoration: BoxDecoration(color: c.withValues(alpha: 0.16), borderRadius: BorderRadius.circular(8),
        border: Border.all(color: c.withValues(alpha: 0.35), width: 0.8)),
      child: Text(text, style: TextStyle(color: c, fontSize: 11, fontWeight: FontWeight.w700)),
    );
  }
}
