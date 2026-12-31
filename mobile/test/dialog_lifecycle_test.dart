// Regression tests: what happens on screen right after a dialog closes.
// - Device status: setState got a callback returning a Future, so a saved
//   change was reported as "Something went wrong" with the old status shown.
// - Quantity dialogs (add a part, correct a quantity): the text controller was
//   disposed while the dialog was still closing.
// `testWidgets` fails on any framework error, e.g. "used after being disposed".
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device.dart';
import 'package:imedora_mobile/features/devices/domain/device_repository.dart';
import 'package:imedora_mobile/features/devices/presentation/device_overview_screen.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/inventory/domain/inventory.dart';
import 'package:imedora_mobile/features/inventory/presentation/part_picker_sheet.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/presentation/maintenance_record_screen.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:provider/provider.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';

/// Holds the status change until [gate] completes.
class _SlowStatusRepository extends MockDeviceRepository {
  final gate = Completer<void>();
  @override
  Future<Device> updateStatus(String deviceId, DeviceStatus status) async {
    await gate.future;
    return super.updateStatus(deviceId, status);
  }
}

/// Every device in the limited view (another department's device).
class _LimitedDeviceRepository extends MockDeviceRepository {
  @override
  Future<Device> getById(String id) async {
    final d = await super.getById(id);
    return Device(
      id: d.id,
      deviceCode: d.deviceCode,
      name: d.name,
      qrIdentifier: d.qrIdentifier,
      manufacturer: d.manufacturer,
      model: d.model,
      category: d.category,
      department: d.department,
      status: d.status,
      isLimited: true,
    );
  }
}

void main() {
  late MockMaintenanceRepository maintenance;

  /// A start page with a button that opens [open], as an engineer.
  Future<void> pump(
    WidgetTester tester, {
    MockDeviceRepository? deviceRepository,
    required void Function(BuildContext) open,
  }) async {
    tester.view.physicalSize = const Size(412, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await tester.runAsync(
      () => auth.login('engineer@imedora.local', 'Demo123!'),
    );
    final u = auth.user!;
    final me = TicketPerson(id: u.id, name: u.fullName, role: u.role);
    final devices = (deviceRepository ?? MockDeviceRepository())
      ..currentRole = () => u.role;
    final tickets = MockTicketRepository(devices)..currentReporter = () => me;
    final inventory = MockInventoryRepository();
    maintenance = MockMaintenanceRepository(devices, tickets, inventory);
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider<AuthController>.value(value: auth),
          Provider<DeviceRepository>.value(value: devices),
          Provider<InventoryRepository>.value(value: inventory),
          Provider<MaintenanceRepository>.value(value: maintenance),
        ],
        child: MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Builder(
              builder: (c) => TextButton(
                onPressed: () => open(c),
                child: const Text('open'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await _settle(tester);
  }

  void Function(BuildContext) page(Widget w) =>
      (c) => Navigator.of(c).push(MaterialPageRoute<void>(builder: (_) => w));

  group('actions of a device', () {
    testWidgets('full view: ticket history and Ask AI', (tester) async {
      await pump(
        tester,
        open: page(const DeviceOverviewScreen(deviceId: _dev1)),
      );
      expect(find.byIcon(Icons.history), findsOneWidget);
      expect(find.byIcon(Icons.smart_toy_outlined), findsOneWidget);
    });

    testWidgets('limited view: neither (the backend answers 404)', (
      tester,
    ) async {
      await pump(
        tester,
        deviceRepository: _LimitedDeviceRepository(),
        open: page(const DeviceOverviewScreen(deviceId: _dev1)),
      );
      expect(find.byType(DeviceOverviewScreen), findsOneWidget);
      expect(find.byIcon(Icons.history), findsNothing);
      expect(find.byIcon(Icons.smart_toy_outlined), findsNothing);
    });
  });

  group('device status', () {
    Future<void> pickOutOfService(WidgetTester tester) async {
      await tester.tap(find.text('Change status'));
      await _settle(tester);
      await tester.tap(
        find.descendant(
          of: find.byType(SimpleDialog),
          matching: find.text('Out of service'),
        ),
      );
      await _settle(tester);
    }

    testWidgets('a saved change is confirmed and shown', (tester) async {
      await pump(
        tester,
        open: page(const DeviceOverviewScreen(deviceId: _dev1)),
      );
      expect(find.text('Out of service'), findsNothing);
      await pickOutOfService(tester);
      expect(find.text('Status changed to Out of service.'), findsOneWidget);
      expect(find.text('Out of service'), findsOneWidget); // the status chip
      expect(find.textContaining('Something went wrong'), findsNothing);
      await tester.pump(const Duration(seconds: 5));
    });

    testWidgets('leaving the page before the answer shows no error', (
      tester,
    ) async {
      final slow = _SlowStatusRepository();
      await pump(
        tester,
        deviceRepository: slow,
        open: page(const DeviceOverviewScreen(deviceId: _dev1)),
      );
      await pickOutOfService(tester);
      await tester.pageBack();
      await _settle(tester);
      expect(find.byType(DeviceOverviewScreen), findsNothing);
      slow.gate.complete();
      await _settle(tester);
      expect(find.text('Status changed to Out of service.'), findsOneWidget);
      expect(find.textContaining('Something went wrong'), findsNothing);
      await tester.pump(const Duration(seconds: 5));
    });
  });

  group('part picker', () {
    late Future<PickedPart?> result;

    Future<void> openQuantity(WidgetTester tester) async {
      await pump(tester, open: (c) => result = showPartPicker(c));
      await tester.tap(find.text('Pressure sensor'));
      await _settle(tester);
      expect(_quantityField, findsOneWidget);
    }

    testWidgets('returns the quantity and closes without errors', (
      tester,
    ) async {
      await openQuantity(tester);
      await tester.enterText(_quantityField, '3');
      await tester.tap(find.text('Add'));
      await _settle(tester);
      expect(_quantityField, findsNothing);
      final picked = await result;
      expect(picked!.part.id, 'part-1');
      expect(picked.quantity, 3);
    });

    testWidgets('Back keeps the list open; 0 is not accepted', (tester) async {
      await openQuantity(tester);
      await tester.enterText(_quantityField, '0');
      await tester.tap(find.text('Add'));
      await _settle(tester);
      expect(_quantityField, findsOneWidget);
      await tester.tap(find.text('Back'));
      await _settle(tester);
      expect(_quantityField, findsNothing);
      expect(find.text('Pressure sensor'), findsOneWidget);
    });
  });

  group('maintenance record: change a part quantity', () {
    Future<void> openQuantity(WidgetTester tester) async {
      await pump(
        tester,
        open: page(const MaintenanceRecordScreen(recordId: 'rec-1')),
      );
      await tester.tap(find.byTooltip('Correct this part'));
      await _settle(tester);
      await tester.tap(find.text('Change quantity'));
      await _settle(tester);
      expect(tester.widget<TextField>(_quantityField).controller!.text, '1');
    }

    testWidgets('saves and closes without errors', (tester) async {
      await openQuantity(tester);
      await tester.enterText(_quantityField, '2');
      await tester.tap(find.text('Save'));
      await _settle(tester);
      expect(_quantityField, findsNothing);
      expect(find.textContaining('Quantity changed'), findsOneWidget);
      final r = await tester.runAsync(() => maintenance.getRecord('rec-1'));
      expect(r!.parts.single.quantity, 2);
      await tester.pump(const Duration(seconds: 5));
    });

    testWidgets('Back changes nothing', (tester) async {
      await openQuantity(tester);
      await tester.enterText(_quantityField, '7');
      await tester.tap(find.text('Back'));
      await _settle(tester);
      expect(_quantityField, findsNothing);
      final r = await tester.runAsync(() => maintenance.getRecord('rec-1'));
      expect(r!.parts.single.quantity, 1);
    });
  });
}

final _quantityField = find.descendant(
  of: find.byType(AlertDialog),
  matching: find.byType(TextField),
);

/// Small steps, so every frame of the opening / closing animations is built.
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 30; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}
