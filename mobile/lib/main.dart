import 'package:flutter/material.dart';
import 'config.dart';
import 'api/services.dart';
import 'core/theme/oracle_colors.dart';
import 'screens/overview_dashboard.dart';
import 'screens/intelligence_hub.dart';
import 'screens/opportunities_explorer.dart';
import 'screens/operations_screen.dart';
import 'screens/growth_screen.dart';

/// Dalga 1: uygulama öne geldiğinde (resume) artan sinyal — AsyncView'ler bunu dinleyip veriyi tazeler.
final ValueNotifier<int> appResumeTick = ValueNotifier<int>(0);

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await appConfig.load(); // Keychain'den kayıtlı bağlantı + token
  runApp(const CommandCenterApp());
}

class CommandCenterApp extends StatelessWidget {
  const CommandCenterApp({super.key});

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: appConfig,
      builder: (context, _) => MaterialApp(
        title: 'Project Oracle',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(
          useMaterial3: true,
          brightness: Brightness.dark,
          scaffoldBackgroundColor: OracleColors.bg,
          colorScheme: const ColorScheme.dark(
            primary: OracleColors.purple,
            secondary: OracleColors.cyan,
            surface: OracleColors.surface,
            surfaceContainerHighest: OracleColors.bg2,
            error: OracleColors.red,
          ),
          cardTheme: CardThemeData(
            color: OracleColors.surface,
            elevation: 0,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(OracleSpace.radius),
              side: const BorderSide(color: OracleColors.border, width: 1)),
          ),
          appBarTheme: const AppBarTheme(backgroundColor: OracleColors.bg, surfaceTintColor: Colors.transparent),
          navigationBarTheme: NavigationBarThemeData(
            backgroundColor: OracleColors.bg2,
            indicatorColor: OracleColors.purple.withValues(alpha: 0.22),
            labelTextStyle: WidgetStateProperty.all(const TextStyle(fontSize: 11, fontWeight: FontWeight.w600)),
          ),
          filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
            backgroundColor: OracleColors.lime, foregroundColor: OracleColors.onLime,
            textStyle: const TextStyle(fontWeight: FontWeight.w700),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18)))),
          chipTheme: ChipThemeData(backgroundColor: OracleColors.card2,
            side: const BorderSide(color: OracleColors.border),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(OracleSpace.radiusPill))),
          inputDecorationTheme: InputDecorationTheme(
            filled: true, fillColor: OracleColors.card2,
            border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
            enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
            focusedBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: OracleColors.lime, width: 1.2))),
        ),
        home: const RootNav(),
      ),
    );
  }
}

class RootNav extends StatefulWidget {
  const RootNav({super.key});
  @override
  State<RootNav> createState() => _RootNavState();
}

class _RootNavState extends State<RootNav> with WidgetsBindingObserver {
  int _index = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    // Açılışta bağlantı durumunu doldur (self-healing motoru artık gerçekten tetikleniyor).
    // İlk frame'den SONRA çağır: aksi halde testAll() build sırasında notifyListeners tetikler.
    WidgetsBinding.instance.addPostFrameCallback((_) => netApi.testAll());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Dalga 1: uygulama öne geldiğinde otomatik yeniden bağlan + ekranları tazele.
    // Mevcut reconnect() motoru vardı ama HİÇBİR ŞEY çağırmıyordu — tetik buydu.
    if (state == AppLifecycleState.resumed) {
      netApi.reconnect().whenComplete(() => appResumeTick.value++);
    }
  }

  /// Home/bildirim deep-link'leri → ana sekme değiştir (Home/AI/Operations/Growth).
  void _navigate(String section) {
    switch (section) {
      case 'ai':
        setState(() => _index = 1);       // Zekâ (Intelligence hub → RAG/SEO/Learning/More)
        break;
      case 'opportunities':
        setState(() => _index = 2);
        break;
      case 'growth':
        setState(() => _index = 4);
        break;
      case 'operations':
      case 'workflows':
      case 'approvals':
      case 'notifications':
      case 'agents':
        setState(() => _index = 3);
        break;
      default:
        setState(() => _index = 0);
    }
  }

  @override
  Widget build(BuildContext context) {
    // WS6 Command Center 2.0 — 5 ana alan. İkincil ekranlar Zekâ hub'ı + More üzerinden erişilebilir.
    final screens = [
      const OverviewDashboard(),                // Overview (Growth Overview — redesign)
      const IntelligenceHub(),                  // Intelligence
      const OpportunitiesExplorer(),            // Opportunities
      OperationsScreen(onNavigate: _navigate),  // Operations
      const GrowthScreen(),                     // Growth
    ];
    return Scaffold(
      body: IndexedStack(index: _index, children: screens),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.dashboard_outlined), selectedIcon: Icon(Icons.dashboard), label: 'Genel Bakış'),
          NavigationDestination(icon: Icon(Icons.psychology_outlined), selectedIcon: Icon(Icons.psychology), label: 'Zekâ'),
          NavigationDestination(icon: Icon(Icons.insights_outlined), selectedIcon: Icon(Icons.insights), label: 'Fırsatlar'),
          NavigationDestination(icon: Icon(Icons.tune_outlined), selectedIcon: Icon(Icons.tune), label: 'Operasyon'),
          NavigationDestination(icon: Icon(Icons.trending_up), label: 'Büyüme'),
        ],
      ),
    );
  }
}

/// Ortak: yükleme / hata+tekrar / boş / veri durumlarını ele alan sarmalayıcı.
/// Aşağı çekerek yenileme (pull-to-refresh) ve hata ekranında "Tekrar dene" içerir.
/// Dalga 1: "ne kadar önce" etiketi (çevrimdışı/bayat veri rozeti için).
String agoLabel(DateTime t) {
  final d = DateTime.now().difference(t);
  if (d.inSeconds < 60) return 'az önce';
  if (d.inMinutes < 60) return '${d.inMinutes} dk önce';
  if (d.inHours < 24) return '${d.inHours} sa önce';
  return '${d.inDays} gün önce';
}

class AsyncView extends StatefulWidget {
  final Future<dynamic> Function() load;
  final Widget Function(dynamic data) builder;
  /// Opsiyonel boş-durum kontrolü; true dönerse boş ekran gösterilir.
  final bool Function(dynamic data)? isEmpty;
  final String emptyText;
  /// Dalga 1: verilirse yanıt önbelleğe alınır; bağlantı kopunca son veri "çevrimdışı · son güncelleme X"
  /// rozetiyle gösterilir (tam-ekran hata yerine). Verilmezse eski davranış (geriye uyumlu).
  final String? cacheKey;
  const AsyncView({super.key, required this.load, required this.builder, this.isEmpty,
      this.emptyText = 'Kayıt yok.', this.cacheKey});

  @override
  State<AsyncView> createState() => _AsyncViewState();
}

class _AsyncViewState extends State<AsyncView> {
  late Future<dynamic> _future;
  dynamic _cached;
  DateTime? _cachedAt;

  @override
  void initState() {
    super.initState();
    if (widget.cacheKey != null) {
      final hit = Cache.get(widget.cacheKey!);
      if (hit != null) { _cached = hit.$1; _cachedAt = hit.$2; }
    }
    _future = _run();
    appResumeTick.addListener(_onResume);
  }

  @override
  void dispose() {
    appResumeTick.removeListener(_onResume);
    super.dispose();
  }

  void _onResume() { if (mounted) _refresh(); }

  Future<dynamic> _run() async {
    final data = await widget.load();
    if (widget.cacheKey != null && data != null) {
      Cache.put(widget.cacheKey!, data);
      _cached = data; _cachedAt = DateTime.now();
    }
    return data;
  }

  Future<void> _refresh() async {
    setState(() => _future = _run());
    await _future.catchError((_) => null);
  }

  Widget _withBanner(Widget child, {required Widget? banner}) {
    if (banner == null) return RefreshIndicator(onRefresh: _refresh, child: child);
    return RefreshIndicator(onRefresh: _refresh,
      child: Column(children: [banner, Expanded(child: child)]));
  }

  Widget _staleBanner({required bool offline}) {
    final when = _cachedAt != null ? agoLabel(_cachedAt!) : '?';
    return Container(
      width: double.infinity,
      color: (offline ? OracleColors.orange : OracleColors.cyan).withValues(alpha: 0.14),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: Row(children: [
        Icon(offline ? Icons.wifi_off : Icons.sync, size: 13,
            color: offline ? OracleColors.orange : OracleColors.cyan),
        const SizedBox(width: 6),
        Expanded(child: Text(
          offline ? 'Çevrimdışı veri · son güncelleme $when' : 'Güncelleniyor · son güncelleme $when',
          style: const TextStyle(fontSize: 11, color: Colors.white70))),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<dynamic>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState == ConnectionState.waiting) {
          // Önbellekte veri varsa onu göster (anında ilk frame) + "güncelleniyor" rozeti.
          if (_cached != null) {
            return _withBanner(widget.builder(_cached), banner: _staleBanner(offline: false));
          }
          return const Center(child: Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()));
        }
        if (snap.hasError) {
          // Önbellekte veri varsa tam-ekran hata YERİNE bayat-ama-etiketli veriyi göster.
          if (_cached != null) {
            return _withBanner(widget.builder(_cached), banner: _staleBanner(offline: true));
          }
          return RefreshIndicator(
            onRefresh: _refresh,
            child: ListView(children: [
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 80, horizontal: 24),
                child: Column(children: [
                  const Icon(Icons.wifi_off, color: Colors.redAccent, size: 36),
                  const SizedBox(height: 10),
                  Text('Bağlantı yok: ${snap.error}', textAlign: TextAlign.center),
                  const SizedBox(height: 14),
                  FilledButton.icon(
                    onPressed: _refresh,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Tekrar dene'),
                  ),
                ]),
              ),
            ]),
          );
        }
        if (widget.isEmpty != null && widget.isEmpty!(snap.data)) {
          return RefreshIndicator(
            onRefresh: _refresh,
            child: ListView(children: [
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 90, horizontal: 24),
                child: Column(children: [
                  const Icon(Icons.inbox_outlined, color: Colors.white38, size: 36),
                  const SizedBox(height: 10),
                  Text(widget.emptyText, textAlign: TextAlign.center, style: const TextStyle(color: Colors.white54)),
                ]),
              ),
            ]),
          );
        }
        return RefreshIndicator(onRefresh: _refresh, child: widget.builder(snap.data));
      },
    );
  }
}
