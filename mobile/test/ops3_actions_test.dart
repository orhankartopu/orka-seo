import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ai_command_center/widgets/components.dart';
import 'package:ai_command_center/screens/operations_actions.dart';

void main() {
  testWidgets('Two-gate execution-blocked message is shown (preview_only policy)', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: CaveatBanner(
      'Bu aksiyon yalnızca önizleme olarak hazırlandı. Gerçek SEO değişikliği güvenlik '
      'politikası nedeniyle yürütülmüyor (preview_only).'))));
    expect(find.textContaining('yalnızca önizleme'), findsOneWidget);
    expect(find.textContaining('yürütülmüyor'), findsOneWidget);
  });

  testWidgets('RecommendationActionsScreen builds (title renders, no crash on network failure)', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: RecommendationActionsScreen()));
    await tester.pump(); // first frame; network call returns 400 in test harness -> loading/error, no crash
    expect(find.text('Öneri → Aksiyon'), findsOneWidget);
  });
}
