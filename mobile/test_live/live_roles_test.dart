// Live READ-ONLY check of the four synthetic demo accounts: the app's real
// data layer and screens against the RUNNING local backend, with the demo data
// of `imedora_integration_test`. No writes except the sign-ins.
//
// Not part of the offline suite. Environment (never committed or printed):
//   IMEDORA_DEMO_EMAIL_<ROLE> / IMEDORA_DEMO_PASSWORD_<ROLE>
//   flutter test test_live/live_roles_test.dart
@Tags(['live'])
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/ai_assistant/data/api_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/ai_assistant_service.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/api_device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/api_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/api_maintenance_repository.dart';
import 'package:imedora_mobile/features/notifications/data/api_notification_repository.dart';
import 'package:imedora_mobile/features/profile/domain/app_settings.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/quality/data/api_quality_repository.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/data/api_ticket_workflow_repository.dart';

import '../test/test_fakes.dart';

const _roles = ['admin', 'biomedical_engineer', 'technician', 'department_user'];
final _env = Platform.environment;
final _base = _env['IMEDORA_LIVE_BASE_URL'] ?? 'http://127.0.0.1:8000/api/v1';
String? _email(String r) => _env['IMEDORA_DEMO_EMAIL_${r.toUpperCase()}'];
String? _password(String r) => _env['IMEDORA_DEMO_PASSWORD_${r.toUpperCase()}'];

void _log(String s) => stdout.writeln('LIVE-ROLE | $s');

Future<void> _forbidden(String what, Future<Object?> Function() call) async {
  try {
    await call();
    fail('$what should be refused');
  } on Failure catch (f) {
    expect(f.statusCode, 403, reason: what);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  // google_fonts caches downloaded fonts through path_provider, which has no
  // implementation in `flutter test`: give it a temporary folder.
  final fonts = Directory.systemTemp.createTempSync('imedora_live_fonts');
  setUp(() {
    HttpOverrides.global = null; // real network, also in plain tests
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
            const MethodChannel('plugins.flutter.io/path_provider'),
            (_) async => fonts.path);
  });
  tearDownAll(() {
    try {
      fonts.deleteSync(recursive: true);
    } on FileSystemException {
      // Still in use on Windows: a temporary folder, left to the system.
    }
  });

  final skip = _roles.any((r) => _email(r) == null || _password(r) == null);

  for (final role in _roles) {
    final staff = role != 'department_user';

    test('$role: data', skip: skip, () async {
      final storage = MemoryTokenStorage();
      final api = ApiClient(baseUrl: _base, tokenStorage: storage);
      final auth = AuthController(ApiAuthRepository(api), storage,
          sessionEnded: api.sessionEnded);
      expect(await auth.login(_email(role)!, _password(role)!), isTrue);
      expect(auth.user!.role, role);

      final devices = ApiDeviceRepository(api);
      final found = (await devices.searchDevices(query: 'DEMO-MON')).items;
      expect(found.map((d) => d.deviceCode).toSet(), {'DEMO-MON-01', 'DEMO-MON-02'});
      for (final d in found) {
        final byQr = await devices.getByQrIdentifier(d.qrIdentifier);
        expect(byQr.id, d.id);
        expect(byQr.isLimited, isFalse);
      }
      final d1 = found.firstWhere((d) => d.deviceCode == 'DEMO-MON-01');
      final d2 = found.firstWhere((d) => d.deviceCode == 'DEMO-MON-02');
      final tickets = await ApiTicketRepository(api).getTicketsForDevice(d1.id);
      expect(tickets, hasLength(1));
      final ticket = await ApiTicketRepository(api).getTicketById(tickets.single.id);

      final maint = ApiMaintenanceRepository(api);
      final stock = ApiInventoryRepository(api);
      final quality = ApiQualityRepository(api);
      final notes = await ApiNotificationRepository(api).getNotifications();
      if (staff) {
        expect((await maint.getTypes()).map((t) => t.name), containsAll(['preventive', 'corrective']));
        expect((await maint.listRecords(ticketId: ticket.id)).items, isNotEmpty);
        expect((await maint.getDeviceSchedules(d2.id)).items, hasLength(1));
        final s = (await stock.searchStock(query: 'DEMO-BAT-001')).items.single;
        expect(s.quantityOnHand, inInclusiveRange(0, 10)); // 10 at first; demo workflows use some
        expect((await quality.getDeviceRiskAssessments(d1.id)).items, isNotEmpty);
        expect((await quality.getDeviceQaRecords(d2.id)).items, isNotEmpty);
      } else {
        expect((await ApiTicketRepository(api).getMyTickets()).map((t) => t.id), contains(ticket.id));
        await _forbidden('maintenance types', maint.getTypes);
        await _forbidden('stock', stock.searchStock);
        await _forbidden('risk', () => quality.getDeviceRiskAssessments(d1.id));
      }
      _log('$role: devices=${found.length} qr=ok ticket=${ticket.status.name} '
          'notifications=${notes.items.length} staffData=${staff ? 'read' : 'refused (403)'}');

      if (!staff) {
        final a = await ApiAiAssistantService(api).ask(AiRequest(
            question: 'According to the manual, how should an anesthesia machine be cleaned?',
            deviceId: d1.id));
        expect(a.text, isNotEmpty);
        _log('$role: AI chat opened from DEMO-MON-01 answered, ${a.text.length} chars');
      }
      await auth.logout();
      expect(storage.token, isNull);
      auth.dispose();
    });

    for (final lang in [AppLanguage.en, AppLanguage.ar]) {
      testWidgets('$role: screens (${lang.name})', skip: skip, (tester) async {
        tester.view.physicalSize = const Size(412, 915);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);
        final storage = MemoryTokenStorage();
        final api = ApiClient(baseUrl: _base, tokenStorage: storage);
        final auth = AuthController(ApiAuthRepository(api), storage,
            sessionEnded: api.sessionEnded);
        final settings = SettingsController(MemorySettingsRepository());
        await settings.setLanguage(lang);
        final devices = ApiDeviceRepository(api);
        final tickets = ApiTicketRepository(api);
        await tester.pumpWidget(ImedoraApp(
          authController: auth,
          deviceRepository: devices,
          ticketRepository: tickets,
          notificationRepository: ApiNotificationRepository(api),
          aiAssistantService: ApiAiAssistantService(api),
          settingsController: settings,
          ticketWorkflowRepository: ApiTicketWorkflowRepository(api),
          maintenanceRepository: ApiMaintenanceRepository(api),
          inventoryRepository: ApiInventoryRepository(api),
          qualityRepository: ApiQualityRepository(api),
        ));
        await tester.pump();
        Future<void> settle(bool Function() done, {int ms = 4000}) async {
          final sw = Stopwatch()..start();
          while (!done() && sw.elapsedMilliseconds < ms) {
            await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 60)));
            await tester.pump();
          }
          await tester.pump(const Duration(milliseconds: 400));
        }

        await tester.enterText(find.byType(TextFormField).at(0), _email(role)!);
        await tester.enterText(find.byType(TextFormField).at(1), _password(role)!);
        await tester.tap(find.byType(FilledButton).first);
        await settle(() => auth.isAuthenticated);
        expect(auth.isAuthenticated, isTrue);
        final ids = (await tester.runAsync(() async {
          final d = (await devices.searchDevices(query: 'DEMO-MON-01')).items.single;
          return (d.id, (await tickets.getTicketsForDevice(d.id)).single.id);
        }))!;
        await settle(() => false, ms: 500);
        final router = GoRouter.of(tester.element(find.byType(Scaffold).first));
        final shown = <String>[];
        // location -> text that must come from the database
        final screens = <String, String?>{
          '/home': null,
          '/tickets': null,
          '/devices': 'Demo Bedside Monitor 1',
          '/device/${ids.$1}': 'Demo Bedside Monitor 1',
          '/device/${ids.$1}/tickets': null,
          '/ticket/${ids.$2}': 'Demo Bedside Monitor 1',
          '/notifications': null,
          '/profile': 'Demo ',
          if (staff) '/maintenance/due': 'Demo Bedside Monitor 2',
          if (staff) '/maintenance/device/${ids.$1}': null,
        };
        for (final e in screens.entries) {
          router.go(e.key);
          await settle(() => false, ms: 300);
          await settle(() => e.value == null ? false : find.textContaining(e.value!).evaluate().isNotEmpty,
              ms: e.value == null ? 700 : 4000);
          final name = e.key.replaceAll(ids.$1, ':id').replaceAll(ids.$2, ':id');
          expect(tester.takeException(), isNull, reason: name);
          expect(router.state.uri.path, e.key, reason: '$name was redirected');
          if (e.value != null) {
            expect(find.textContaining(e.value!), findsWidgets, reason: name);
          }
          shown.add(name);
        }
        _log('$role [${lang.name}]: ${shown.length} screens rendered with live data');
        await tester.runAsync(auth.logout);
        await settle(() => false, ms: 300);
        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(minutes: 3));
        auth.dispose();
      });
    }
  }
}
