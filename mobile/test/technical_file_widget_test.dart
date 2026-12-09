import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/presentation/device_technical_screen.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/quality/domain/quality.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:provider/provider.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';

void main() {
  late MockQualityRepository quality;

  Future<void> pumpAs(WidgetTester tester, String email) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await tester.runAsync(() => auth.login(email, 'Demo123!'));
    final u = auth.user!;
    final me = TicketPerson(id: u.id, name: u.fullName, role: u.role);
    final devices = MockDeviceRepository()..currentRole = () => u.role;
    final tickets = MockTicketRepository(devices)..currentReporter = () => me;
    quality = MockQualityRepository()..currentUser = () => me;
    final router = GoRouter(
      initialLocation: '/t',
      routes: [
        GoRoute(
          path: '/t',
          builder: (_, _) => const DeviceTechnicalScreen(deviceId: _dev1),
        ),
      ],
    );
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider<AuthController>.value(value: auth),
          Provider<DeviceRepository>.value(value: devices),
          Provider<MaintenanceRepository>.value(
            value: MockMaintenanceRepository(
              devices,
              tickets,
              MockInventoryRepository(),
            ),
          ),
          Provider<QualityRepository>.value(value: quality),
        ],
        child: MaterialApp.router(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ),
    );
    await tester.pump(const Duration(seconds: 1));
  }

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 3; i++) {
      await tester.pump(const Duration(milliseconds: 500));
    }
  }

  testWidgets('engineer records a QA check, then its result', (tester) async {
    await pumpAs(tester, 'engineer@imedora.local');
    await tester.ensureVisible(find.text('QA'));
    await tester.pump();
    await tester.tap(find.text('QA'));
    await settle(tester);

    await tester.tap(find.text('New QA check'));
    await settle(tester);
    await tester.tap(find.text('Save'));
    await settle(tester);
    expect(find.text('Inspection check saved: Pending.'), findsOneWidget);
    expect(find.text('Inspection: Pending'), findsOneWidget);

    await tester.pump(const Duration(seconds: 5)); // snackbar
    await tester.tap(find.text('Inspection: Pending'));
    await settle(tester);
    expect(find.text('QA result'), findsOneWidget);
    await tester.tap(find.text('Pass').last);
    await tester.pump();
    await tester.tap(find.text('Save'));
    await settle(tester);
    expect(find.text('QA record updated: Pass.'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('technician reads the file without write buttons', (
    tester,
  ) async {
    await pumpAs(tester, 'tech@imedora.local');
    await tester.ensureVisible(find.text('QA'));
    await tester.pump();
    await tester.tap(find.text('QA'));
    await settle(tester);
    expect(find.text('New QA check'), findsNothing);
    await tester.ensureVisible(find.text('Risk'));
    await tester.pump();
    await tester.tap(find.text('Risk'));
    await settle(tester);
    expect(find.text('New risk assessment'), findsNothing);
    expect(find.text('Risk: High'), findsOneWidget);
  });
}
