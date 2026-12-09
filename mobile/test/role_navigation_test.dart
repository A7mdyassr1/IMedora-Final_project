import 'dart:ui' show Size;

import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/core/auth/user_role.dart';
import 'package:imedora_mobile/core/routing/role_navigation.dart';
import 'package:imedora_mobile/features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/notifications/data/mock_notification_repository.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';

import 'test_fakes.dart';

List<String> _labels(UserRole r) => [
  for (final d in destinationsFor(r)) d.label,
];

void main() {
  group('UserRole', () {
    test('parses backend roles; unknown gets the least rights', () {
      expect(UserRole.fromApi('department_user'), UserRole.departmentUser);
      expect(UserRole.fromApi('technician'), UserRole.technician);
      expect(
        UserRole.fromApi('biomedical_engineer'),
        UserRole.biomedicalEngineer,
      );
      expect(UserRole.fromApi('admin'), UserRole.admin);
      expect(UserRole.fromApi('superuser'), UserRole.unknown);
      expect(UserRole.fromApi(null), UserRole.unknown);
      expect(UserRole.unknown.isTechnicalStaff, isFalse);
      expect(UserRole.technician.canManage, isFalse);
      expect(UserRole.biomedicalEngineer.canManage, isTrue);
      expect(UserRole.admin.canManage, isTrue);
    });
  });

  group('destinations', () {
    test('clinical staff keep the original bar', () {
      expect(_labels(UserRole.departmentUser), [
        'Home',
        'Scan',
        'Tickets',
        'AI',
        'Profile',
      ]);
      expect(_labels(UserRole.unknown), [
        'Home',
        'Scan',
        'Tickets',
        'AI',
        'Profile',
      ]);
    });

    test('technical staff get Devices', () {
      for (final r in [
        UserRole.technician,
        UserRole.biomedicalEngineer,
        UserRole.admin,
      ]) {
        expect(_labels(r), ['Home', 'Scan', 'Tickets', 'Devices', 'Profile']);
      }
    });

    test('staff-only routes are closed to clinical staff', () {
      expect(canOpenLocation(UserRole.departmentUser, '/work/queue'), isFalse);
      expect(canOpenLocation(UserRole.departmentUser, '/maintenance'), isFalse);
      expect(canOpenLocation(UserRole.unknown, '/qa/due'), isFalse);
      expect(canOpenLocation(UserRole.departmentUser, '/tickets'), isTrue);
      expect(canOpenLocation(UserRole.departmentUser, '/qaz'), isTrue);
      expect(canOpenLocation(UserRole.technician, '/work/queue'), isTrue);
    });
  });

  group('shell', () {
    Future<void> pumpAs(WidgetTester tester, String email) async {
      // A typical phone (the bottom bar layout).
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
      await tester.runAsync(() => auth.login(email, 'Demo123!'));
      final devices = MockDeviceRepository();
      final tickets = MockTicketRepository(devices);
      final inventory = MockInventoryRepository();
      await tester.pumpWidget(
        ImedoraApp(
          authController: auth,
          deviceRepository: devices,
          ticketRepository: tickets,
          notificationRepository: MockNotificationRepository(),
          aiAssistantService: MockAiAssistantService(devices, tickets),
          settingsController: SettingsController(MemorySettingsRepository()),
          ticketWorkflowRepository: tickets,
          maintenanceRepository: MockMaintenanceRepository(
            devices,
            tickets,
            inventory,
          ),
          inventoryRepository: inventory,
          qualityRepository: MockQualityRepository(),
        ),
      );
      // Let the mock repositories' simulated latency finish.
      await tester.pump(const Duration(seconds: 1));
      await tester.pump(const Duration(seconds: 1));
    }

    testWidgets('department user: AI tab, no Devices', (tester) async {
      await pumpAs(tester, 'demo@imedora.local');
      expect(find.text('AI'), findsOneWidget);
      expect(find.text('Devices'), findsNothing);
      expect(find.text('My tickets'), findsOneWidget); // quick action
    });

    testWidgets('technician: Devices tab, no AI tab', (tester) async {
      await pumpAs(tester, 'tech@imedora.local');
      expect(find.text('AI'), findsNothing);
      expect(find.text('Devices'), findsWidgets);
      expect(find.text('Assigned to me'), findsOneWidget);
      expect(find.text('Due work'), findsOneWidget); // quick action
      // No department for technical staff: no " - null" in the header.
      expect(find.textContaining('null'), findsNothing);
    });

    testWidgets('engineer and admin share the staff bar', (tester) async {
      for (final email in ['engineer@imedora.local', 'admin@imedora.local']) {
        await pumpAs(tester, email);
        expect(find.text('AI'), findsNothing);
        expect(find.text('Devices'), findsWidgets);
      }
    });
  });
}
