import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/core/storage/draft_store.dart';
import 'package:imedora_mobile/features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/notifications/data/mock_notification_repository.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';

/// Unsent forms are kept on the device until they are submitted (§10).
void main() {
  test('DraftSaver: empty forms delete the draft; discard stops saving',
      () async {
    final store = MemoryDraftStore();
    final saver = DraftSaver(store, 'k', delay: Duration.zero);
    saver.flush(() => {'a': 1});
    expect(await store.read('k'), {'a': 1});
    saver.flush(() => null);
    expect(await store.read('k'), isNull);
    saver.flush(() => {'a': 2});
    await saver.discard();
    saver.flush(() => {'a': 3});
    expect(await store.read('k'), isNull);
  });

  testWidgets('a problem report survives leaving the screen, per user',
      (tester) async {
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final drafts = MemoryDraftStore();
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    final devices = MockDeviceRepository();
    final tickets = MockTicketRepository(devices);
    tickets.currentReporter = () {
      final u = auth.user!;
      return TicketPerson(id: u.id, name: u.fullName, role: u.role);
    };
    devices.currentRole = () => auth.user?.role ?? '';
    final inventory = MockInventoryRepository();
    await tester.pumpWidget(ImedoraApp(
      authController: auth,
      deviceRepository: devices,
      ticketRepository: tickets,
      notificationRepository: MockNotificationRepository(),
      aiAssistantService: MockAiAssistantService(devices, tickets),
      settingsController: SettingsController(MemorySettingsRepository()),
      ticketWorkflowRepository: tickets,
      maintenanceRepository:
          MockMaintenanceRepository(devices, tickets, inventory),
      inventoryRepository: inventory,
      qualityRepository: MockQualityRepository(),
      draftStore: drafts,
    ));
    Future<void> settle() async {
      for (var i = 0; i < 3; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
    }

    void go(String loc) =>
        GoRouter.of(tester.element(find.byType(Scaffold).first)).go(loc);

    await tester.runAsync(() => auth.login('demo', 'Demo123!'));
    await settle();

    // Type a report and leave the screen.
    go('/report?deviceId=$_dev1');
    await settle();
    await tester.enterText(
        find.widgetWithText(TextFormField, 'What happened? Mention any alarm or error message.'),
        'The alarm keeps ringing');
    await settle();
    go('/home');
    await settle();

    // Back: the text is restored.
    go('/report?deviceId=$_dev1');
    await settle();
    expect(find.text('Draft restored'), findsOneWidget);
    expect(find.text('The alarm keeps ringing'), findsOneWidget);

    // Another user on the same phone sees nothing.
    go('/home');
    await settle();
    await tester.runAsync(() => auth.logout());
    await settle();
    await tester.runAsync(() => auth.login('tech@imedora.local', 'Demo123!'));
    await settle();
    go('/report?deviceId=$_dev1');
    await settle();
    expect(find.text('Draft restored'), findsNothing);
    expect(find.text('The alarm keeps ringing'), findsNothing);

    // Discard on the first user's draft deletes it.
    go('/home');
    await settle();
    await tester.runAsync(() => auth.logout());
    await settle();
    await tester.runAsync(() => auth.login('demo', 'Demo123!'));
    await settle();
    go('/report?deviceId=$_dev1');
    await settle();
    await tester.tap(find.text('Discard'));
    await settle();
    expect(find.text('The alarm keeps ringing'), findsNothing);
    expect(
        await drafts.read('report.${auth.user!.id}.$_dev1'), isNull);
    expect(tester.takeException(), isNull);
  });
}
