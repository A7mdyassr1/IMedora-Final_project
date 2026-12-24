// Regression tests: the Retry buttons of the home ticket preview and of a
// device's documents. Their setState callback used to return the new Future,
// which Flutter reports as an error, so Retry never showed the new answer.
// `testWidgets` fails on any framework error.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/paged_result.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device_repository.dart';
import 'package:imedora_mobile/features/home/presentation/staff_home_sections.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/presentation/device_technical_screen.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/quality/domain/quality.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_workflow_repository.dart';
import 'package:imedora_mobile/features/tickets/presentation/tickets_controller.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:provider/provider.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';

/// The first [failures] document lists fail; [gate] can hold a later answer.
class _FlakyDocuments extends MockDeviceRepository {
  int failures = 1;
  int calls = 0;
  Completer<void>? gate;

  @override
  Future<List<TicketAttachment>> getDeviceDocuments(String deviceId) async {
    calls++;
    if (failures > 0) {
      failures--;
      throw const NetworkFailure();
    }
    await gate?.future;
    return super.getDeviceDocuments(deviceId);
  }
}

void main() {
  late _FlakyDocuments devices;

  Future<void> pump(WidgetTester tester, Widget child) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await tester.runAsync(
      () => auth.login('engineer@imedora.local', 'Demo123!'),
    );
    final u = auth.user!;
    final me = TicketPerson(id: u.id, name: u.fullName, role: u.role);
    devices = _FlakyDocuments()..currentRole = () => u.role;
    final tickets = MockTicketRepository(devices)..currentReporter = () => me;
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider<AuthController>.value(value: auth),
          Provider<DeviceRepository>.value(value: devices),
          Provider<TicketRepository>.value(value: tickets),
          Provider<TicketWorkflowRepository>.value(value: tickets),
          ChangeNotifierProvider(
            create: (_) => TicketsController(tickets, auth),
          ),
          Provider<MaintenanceRepository>.value(
            value: MockMaintenanceRepository(
              devices,
              tickets,
              MockInventoryRepository(),
            ),
          ),
          Provider<QualityRepository>.value(value: MockQualityRepository()),
        ],
        child: MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: child,
        ),
      ),
    );
    await _settle(tester);
  }

  group('home ticket preview', () {
    const page = PagedResult<Ticket>(items: [], total: 0, page: 1, pageSize: 3);

    testWidgets('Retry loads again and shows the answer', (tester) async {
      var calls = 0;
      await pump(
        tester,
        Scaffold(
          body: StaffTicketsPreview(
            emptyMessage: 'nothing waiting',
            load: (_) async {
              if (++calls == 1) throw const NetworkFailure();
              return page;
            },
          ),
        ),
      );
      await tester.tap(find.text('Retry'));
      await _settle(tester);
      expect(calls, 2);
      expect(find.text('nothing waiting'), findsOneWidget);
      expect(find.text('Retry'), findsNothing);
    });

    testWidgets('Retry that fails again can be used again', (tester) async {
      var calls = 0;
      await pump(
        tester,
        Scaffold(
          body: StaffTicketsPreview(
            emptyMessage: 'nothing waiting',
            load: (_) async {
              if (++calls < 3) throw const NetworkFailure();
              return page;
            },
          ),
        ),
      );
      await tester.tap(find.text('Retry'));
      await _settle(tester);
      expect(find.text('Retry'), findsOneWidget);
      await tester.tap(find.text('Retry'));
      await _settle(tester);
      expect(find.text('nothing waiting'), findsOneWidget);
    });

    testWidgets('leaving while Retry is loading is safe', (tester) async {
      final gate = Completer<PagedResult<Ticket>>();
      var calls = 0;
      await pump(
        tester,
        Scaffold(
          body: StaffTicketsPreview(
            emptyMessage: 'nothing waiting',
            load: (_) {
              if (++calls == 1) return Future.error(const NetworkFailure());
              return gate.future;
            },
          ),
        ),
      );
      await tester.tap(find.text('Retry'));
      await tester.pump();
      await tester.pumpWidget(const SizedBox());
      gate.complete(page);
      await _settle(tester);
      expect(calls, 2);
    });
  });

  group('device documents', () {
    Future<void> openDocuments(WidgetTester tester) async {
      await pump(tester, const DeviceTechnicalScreen(deviceId: _dev1));
      await tester.ensureVisible(find.text('Documents'));
      await tester.pump();
      await tester.tap(find.text('Documents'));
      await _settle(tester);
      expect(find.text('Try again'), findsOneWidget);
    }

    testWidgets('Retry loads again and shows the list', (tester) async {
      await openDocuments(tester);
      await tester.tap(find.text('Try again'));
      await _settle(tester);
      expect(devices.calls, 2);
      expect(find.text('Try again'), findsNothing);
      expect(find.text('Take a photo'), findsOneWidget);
    });

    testWidgets('leaving while Retry is loading is safe', (tester) async {
      await openDocuments(tester);
      final gate = devices.gate = Completer<void>();
      await tester.tap(find.text('Try again'));
      await tester.pump();
      await tester.pumpWidget(const SizedBox());
      gate.complete();
      await _settle(tester);
      expect(devices.calls, 2);
    });
  });
}

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}
