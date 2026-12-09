import 'package:flutter/material.dart';
import '../api/services.dart';
import '../core/theme/oracle_colors.dart';
import '../shared/widgets/oracle_components.dart';
import '../widgets/components.dart' show timeAgo;

/// Phase 17/15.1 Otonomi Merkezi (premium). Oracle'ın otonom hareketlerinin merkezi kontrolü.
/// Kararlar deterministik policy engine'inden (AI değiştiremez). Güvenlik etkileşimleri
/// (acil durdurma, onay) görsel kolaylık için ZAYIFLATILMAZ. Backend verisi + API'ler korundu.
class AutonomyScreen extends StatefulWidget {
  const AutonomyScreen({super.key});
  @override
  State<AutonomyScreen> createState() => _AutonomyScreenState();
}

const _levels = [
  (0, 'A0', 'Gözlem', 'Yalnız izleme / salt-okuma'),
  (1, 'A1', 'Analiz', 'Teşhis, kanıt, risk analizi'),
  (2, 'A2', 'Öneri', 'Plan ve öneri üretir'),
  (3, 'A3', 'Kontrollü Yürütme', 'İzinli işlemleri onayla yürütür'),
  (4, 'A4', 'Uyarlanabilir', 'Düşük-risk önceden izinli işlemler'),
];
const _decColor = {
  'ALLOW': OracleColors.green, 'ALLOW_SANDBOX_ONLY': OracleColors.cyan, 'REQUIRE_APPROVAL': OracleColors.orange,
  'DENY': OracleColors.red, 'PAUSED': OracleColors.orange, 'BUDGET_EXCEEDED': OracleColors.red,
};

class _AutonomyScreenState extends State<AutonomyScreen> {
  Map<String, dynamic>? _ov;
  List<dynamic> _perms = [], _audit = [];
  bool _loading = true, _busy = false;
  String? _error;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final o = await seoApi.autonomyOverview();
      final p = await seoApi.autonomyPermissions();
      final a = await seoApi.autonomyAudit();
      if (mounted) {
        setState(() {
          _ov = Map<String, dynamic>.from(o);
          _perms = (p['permissions'] as List? ?? []);
          _audit = (a['audit'] as List? ?? []);
          _error = null; _loading = false;
        });
      }
    } catch (e) {
      if (mounted) setState(() { _error = '$e'; _loading = false; });
    }
  }

  Future<void> _call(Future<dynamic> Function() fn, String ok) async {
    setState(() => _busy = true);
    try {
      await fn();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(ok)));
      await _load();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Hata: $e')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _confirmEmergencyStop() async {
    final ok = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
      backgroundColor: OracleColors.surface,
      icon: const Icon(Icons.dangerous, color: OracleColors.red, size: 36),
      title: const Text('ACİL DURDURMA'),
      content: const Text('Tüm otonom işlemler durdurulacak; otonom execution, sandbox ve AI geliştirme '
          'kapatılacak. Salt-okuma izleme devam eder. Onaylıyor musun?'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Vazgeç')),
        FilledButton(style: FilledButton.styleFrom(backgroundColor: OracleColors.red),
          onPressed: () => Navigator.pop(c, true), child: const Text('DURDUR')),
      ],
    ));
    if (ok == true) await _call(seoApi.autonomyEmergencyStop, 'Acil durdurma etkin');
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Otonomi Merkezi'), actions: [
        IconButton(onPressed: _load, icon: const Icon(Icons.refresh)),
      ]),
      body: _loading && _ov == null
          ? const Center(child: CircularProgressIndicator())
          : _ov == null
              ? Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.wifi_off, color: OracleColors.red, size: 34), const SizedBox(height: 10),
                  Text(_error ?? 'Ulaşılamadı', textAlign: TextAlign.center), const SizedBox(height: 14),
                  OracleGradientButton('Tekrar dene', icon: Icons.refresh, onPressed: _load)])))
              : RefreshIndicator(onRefresh: _load, child: _body()),
    );
  }

  Widget _body() {
    final ov = _ov!;
    final estop = ov['emergency_stop'] == true;
    final level = (ov['global_level'] ?? 1) as int;
    return ListView(padding: const EdgeInsets.all(OracleSpace.lg), children: [
      if (estop) OracleGlassCard(borderColor: OracleColors.red.withValues(alpha: 0.5),
        gradient: const LinearGradient(colors: [Color(0x33F87171), Color(0x18F87171)]),
        child: Row(children: [
          const Icon(Icons.dangerous, color: OracleColors.red), const SizedBox(width: 10),
          const Expanded(child: Text('ACİL DURDURMA AKTİF — yeni execution yok', style: TextStyle(fontWeight: FontWeight.w700, color: OracleColors.text))),
          TextButton(onPressed: _busy ? null : () => _call(seoApi.autonomyResume, 'Devam edildi'), child: const Text('Devam et')),
        ])),
      if (estop) const SizedBox(height: 12),
      // A0-A4 track
      OracleGlassCard(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Icon(Icons.shield_outlined, size: 18, color: OracleColors.violet), const SizedBox(width: 8),
          Text('Seviye: ${ov['global_level_name']}', style: const TextStyle(fontWeight: FontWeight.w700, color: OracleColors.text)),
          const Spacer(),
          Text('bütçe ${ov['resource_budget']}', style: const TextStyle(fontSize: 11, color: OracleColors.textDim)),
        ]),
        const SizedBox(height: 12),
        for (final l in _levels) _levelRow(l, level),
        const SizedBox(height: 4),
        const Text('A3/A4 yalnız açık seçimle. Varsayılan A1 güvenlidir.', style: TextStyle(fontSize: 10, color: OracleColors.textMuted)),
      ])),
      const SizedBox(height: 10),
      Wrap(spacing: 6, children: [
        for (final l in _levels) ChoiceChip(label: Text(l.$2, style: const TextStyle(fontSize: 12)),
          selected: level == l.$1, selectedColor: OracleColors.purple.withValues(alpha: 0.3),
          onSelected: _busy ? null : (_) => _call(() => seoApi.autonomySettingsUpdate({'global_level': l.$1}), 'Seviye ${l.$2}')),
      ]),
      const SizedBox(height: 14),
      // Anahtarlar
      OracleGlassCard(padding: const EdgeInsets.symmetric(horizontal: 14), child: Column(children: [
        _toggle('Otonom execution', ov['autonomous_execution'] == true, (v) => _call(() => seoApi.autonomySettingsUpdate({'autonomous_execution': v}), 'Güncellendi')),
        _toggle('AI geliştirme (sandbox)', ov['ai_development'] == true, (v) => _call(() => seoApi.autonomySettingsUpdate({'ai_development': v}), 'Güncellendi')),
        _toggle('Sandbox', ov['sandbox_enabled'] == true, (v) => _call(() => seoApi.autonomySettingsUpdate({'sandbox_enabled': v}), 'Güncellendi')),
      ])),
      const SizedBox(height: 14),
      // Acil kontrol — belirgin
      OracleGlassCard(borderColor: OracleColors.red.withValues(alpha: 0.3), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Acil Kontrol', style: TextStyle(fontWeight: FontWeight.w700, color: OracleColors.text)),
        const SizedBox(height: 10),
        SizedBox(width: double.infinity, child: FilledButton.icon(
          style: FilledButton.styleFrom(backgroundColor: estop ? OracleColors.textMuted : OracleColors.red,
            padding: const EdgeInsets.symmetric(vertical: 14)),
          onPressed: _busy || estop ? null : _confirmEmergencyStop,
          icon: const Icon(Icons.dangerous), label: Text(estop ? 'Durduruldu' : 'ACİL DURDUR',
            style: const TextStyle(fontWeight: FontWeight.w800)))),
      ])),
      const SizedBox(height: 14),
      const OracleSectionHeader('Yetki Matrisi', icon: Icons.lock_outline),
      for (final p in _perms) _permTile(Map<String, dynamic>.from(p)),
      const SizedBox(height: 14),
      const OracleSectionHeader('Son policy kararları', icon: Icons.gavel),
      if (_audit.isEmpty) const OracleGlassCard(padding: EdgeInsets.all(14), child: Center(child: Text('Henüz kayıt yok', style: TextStyle(color: OracleColors.textMuted))))
      else for (final a in _audit.take(15)) Padding(padding: const EdgeInsets.only(bottom: 6), child: OracleGlassCard(
        padding: const EdgeInsets.all(11), child: Row(children: [
          Icon(Icons.circle, size: 9, color: _decColor[a['decision']] ?? OracleColors.textMuted),
          const SizedBox(width: 10),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('${a['capability_id'] ?? '—'} · ${a['action_type'] ?? ''}', style: const TextStyle(fontSize: 12, color: OracleColors.text)),
            Text('${a['reason'] ?? ''} · ${timeAgo(a['created_at'])}', style: const TextStyle(fontSize: 10, color: OracleColors.textDim), maxLines: 1, overflow: TextOverflow.ellipsis),
          ])),
          OracleBadge(a['decision']?.toString() ?? '', kind: (a['decision'] == 'ALLOW') ? 'success' : (a['decision'] == 'DENY' || a['decision'] == 'BUDGET_EXCEEDED') ? 'error' : 'warning'),
        ]))),
      const SizedBox(height: 24),
    ]);
  }

  Widget _levelRow((int, String, String, String) l, int current) {
    final active = l.$1 <= current;
    final isCurrent = l.$1 == current;
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 2),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
      decoration: BoxDecoration(
        color: isCurrent ? OracleColors.purple.withValues(alpha: 0.15) : Colors.transparent,
        borderRadius: BorderRadius.circular(8),
        border: isCurrent ? Border.all(color: OracleColors.purple.withValues(alpha: 0.4)) : null),
      child: Row(children: [
        Container(width: 28, height: 20, alignment: Alignment.center,
          decoration: BoxDecoration(color: active ? OracleColors.purple.withValues(alpha: 0.25) : OracleColors.glass, borderRadius: BorderRadius.circular(5)),
          child: Text(l.$2, style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: active ? OracleColors.violet : OracleColors.textMuted))),
        const SizedBox(width: 10),
        Text(l.$3, style: TextStyle(fontSize: 12.5, fontWeight: isCurrent ? FontWeight.w700 : FontWeight.w500, color: active ? OracleColors.text : OracleColors.textDim)),
        const SizedBox(width: 8),
        Expanded(child: Text(l.$4, style: const TextStyle(fontSize: 10, color: OracleColors.textMuted), maxLines: 1, overflow: TextOverflow.ellipsis)),
      ]),
    );
  }

  Widget _toggle(String label, bool v, void Function(bool) onChanged) =>
      SwitchListTile(dense: true, contentPadding: EdgeInsets.zero, title: Text(label, style: const TextStyle(fontSize: 13, color: OracleColors.text)),
        activeThumbColor: OracleColors.purple, value: v, onChanged: _busy ? null : onChanged);

  Widget _permTile(Map<String, dynamic> p) {
    final pol = p['execute_policy']?.toString() ?? 'none';
    final enabled = p['enabled'] == 1 || p['enabled'] == true;
    return Padding(padding: const EdgeInsets.only(bottom: 6), child: OracleGlassCard(padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: Row(children: [
        Icon(enabled ? Icons.check_circle_outline : Icons.block, size: 18, color: enabled ? OracleColors.green : OracleColors.textMuted),
        const SizedBox(width: 10),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(p['capability_id']?.toString() ?? '', style: const TextStyle(fontSize: 12.5, color: OracleColors.text)),
          Text('max A${p['max_level']} · $pol · risk ${p['risk_level']}${(p['approval_required'] == 1 || p['approval_required'] == true) ? ' · onay' : ''}',
              style: const TextStyle(fontSize: 10.5, color: OracleColors.textDim)),
        ])),
        Switch(value: enabled, activeThumbColor: OracleColors.purple, onChanged: _busy ? null : (v) =>
            _call(() => seoApi.autonomyPermissionUpdate(p['capability_id'].toString(), {'enabled': v}), 'İzin güncellendi')),
      ])));
  }
}
