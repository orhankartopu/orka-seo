import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ai_command_center/widgets/components.dart';

Widget _wrap(Widget child) => MaterialApp(home: Scaffold(body: child));

void main() {
  testWidgets('ShadowBadge shows explicit V2 shadow label', (tester) async {
    await tester.pumpWidget(_wrap(const ShadowBadge()));
    expect(find.text('V2 — Shadow Evaluation'), findsOneWidget);
  });

  testWidgets('ConfidenceBar shows numeric value, not color alone', (tester) async {
    await tester.pumpWidget(_wrap(const ConfidenceBar(0.29)));
    expect(find.text('0.29'), findsOneWidget);
  });

  testWidgets('ConfidenceBar null -> ölçülmedi (honest unmeasured)', (tester) async {
    await tester.pumpWidget(_wrap(const ConfidenceBar(null)));
    expect(find.text('ölçülmedi'), findsOneWidget);
  });

  testWidgets('CaveatBanner renders the inflated-SC warning text', (tester) async {
    await tester.pumpWidget(_wrap(const CaveatBanner('Şişkin tarihsel SC uyarısı')));
    expect(find.textContaining('Şişkin'), findsOneWidget);
  });

  testWidgets('EmptyState shows honest empty message', (tester) async {
    await tester.pumpWidget(_wrap(const EmptyState('Eşleşen fırsat yok', subtitle: 'Filtreleri değiştir.')));
    expect(find.text('Eşleşen fırsat yok'), findsOneWidget);
    expect(find.text('Filtreleri değiştir.'), findsOneWidget);
  });

  testWidgets('KpiCard renders big value + label', (tester) async {
    await tester.pumpWidget(_wrap(const KpiCard(icon: Icons.ads_click, label: 'Organik tıklama', value: '210')));
    expect(find.text('210'), findsOneWidget);
    expect(find.text('Organik tıklama'), findsOneWidget);
  });

  testWidgets('DeltaBadge null -> no fabricated percent (honest)', (tester) async {
    await tester.pumpWidget(_wrap(const DeltaBadge(null)));
    expect(find.text('Karşılaştırma verisi yok'), findsOneWidget);
  });

  testWidgets('RoundedBarChart empty -> honest empty state, no fake bars', (tester) async {
    await tester.pumpWidget(_wrap(const RoundedBarChart(<({String label, double value})>[])));
    expect(find.text('Zaman serisi verisi yok'), findsOneWidget);
  });
}
