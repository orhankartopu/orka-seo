import 'package:flutter_test/flutter_test.dart';
import 'package:ai_command_center/main.dart';

void main() {
  testWidgets('App builds and shows 5-tab bottom navigation (Türkçe)', (tester) async {
    await tester.pumpWidget(const CommandCenterApp());
    await tester.pump(); // ilk frame (ağ çağrıları hata durumuna düşer, nav yine render olur)
    // WS6 Command Center 2.0 — 5 alan: Genel Bakış / Zekâ / Fırsatlar / Operasyon / Büyüme
    expect(find.text('Genel Bakış'), findsWidgets); // nav etiketi + AppBar başlığı
    expect(find.text('Zekâ'), findsWidgets);
    expect(find.text('Fırsatlar'), findsOneWidget);
    expect(find.text('Operasyon'), findsOneWidget);
    expect(find.text('Büyüme'), findsOneWidget);
  });
}
