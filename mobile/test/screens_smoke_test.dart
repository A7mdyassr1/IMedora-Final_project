import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/notifications/data/mock_notification_repository.dart';
import 'package:imedora_mobile/features/profile/domain/app_settings.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';

/// Signs in from a cold start (like the real app), opens every screen the
/// role can reach at phone size (also with 200 % text), checks the
/// accessibility guidelines on each, and signs out. Any exception (overflow,
/// provider error...) fails the test with the screen's location.
void main() {
  const staffScreens = [
    '/tickets',
    '/devices',
    '/profile',
    '/maintenance/due',
    '/device/$_dev1',
    '/maintenance/device/$_dev1',
    '/ticket/ticket-1002',
    '/maintenance/record?deviceId=$_dev1&ticketId=ticket-1002',
    '/maintenance/records/rec-1',
    '/notifications',
    '/report',
    '/settings/password',
    '/home',
  ];
  const clinicalScreens = [
    '/tickets',
    '/devices',
    '/ai',
    '/profile',
    '/device/$_dev1',
    '/ticket/ticket-1002',
    '/notifications',
    '/report',
    '/home',
  ];

  // Accessibility: the same screens with a large text size (200 %) on a
  // small phone must not overflow. Also in Arabic (right to left) and in
  // the dark theme.
  const en = AppLanguage.en, ar = AppLanguage.ar;
  const light = AppThemeMode.light, dark = AppThemeMode.dark;
  for (final (email, screens, scale, lang, theme) in [
    ('demo@imedora.local', clinicalScreens, 1.0, en, light),
    ('tech@imedora.local', staffScreens, 1.0, en, light),
    ('engineer@imedora.local', staffScreens, 1.0, en, light),
    ('admin@imedora.local', staffScreens, 1.0, en, light),
    ('demo@imedora.local', clinicalScreens, 2.0, en, light),
    ('engineer@imedora.local', staffScreens, 2.0, en, light),
    ('demo@imedora.local', clinicalScreens, 1.0, ar, light),
    ('engineer@imedora.local', staffScreens, 1.0, ar, light),
    ('engineer@imedora.local', staffScreens, 2.0, ar, light),
    ('demo@imedora.local', clinicalScreens, 1.0, en, dark),
    ('engineer@imedora.local', staffScreens, 1.0, ar, dark),
  ]) {
    testWidgets(
      'every screen opens for $email at text x$scale, ${lang.name}, ${theme.name}',
      (tester) async {
        tester.view.physicalSize = scale > 1
            ? const Size(360, 780)
            : const Size(412, 915);
        tester.view.devicePixelRatio = 1.0;
        tester.platformDispatcher.textScaleFactorTestValue = scale;
        addTearDown(tester.view.reset);
        addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

        final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
        final devices = MockDeviceRepository();
        final tickets = MockTicketRepository(devices);
        tickets.currentReporter = () {
          final u = auth.user;
          return u == null
              ? const TicketPerson(name: 'Unknown', role: '')
              : TicketPerson(id: u.id, name: u.fullName, role: u.role);
        };
        devices.currentRole = () => auth.user?.role ?? '';
        final inventory = MockInventoryRepository();
        final settings = SettingsController(MemorySettingsRepository());
        await settings.setLanguage(lang);
        await settings.setThemeMode(theme);
        await tester.pumpWidget(
          ImedoraApp(
            authController: auth,
            deviceRepository: devices,
            ticketRepository: tickets,
            notificationRepository: MockNotificationRepository(),
            aiAssistantService: MockAiAssistantService(devices, tickets),
            settingsController: settings,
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
        await tester.pump();
        await tester.runAsync(() => auth.login(email, 'Demo123!'));

        Future<void> settle() async {
          for (var i = 0; i < 3; i++) {
            await tester.pump(const Duration(seconds: 1));
          }
        }

        await settle();
        for (final loc in screens) {
          GoRouter.of(tester.element(find.byType(Scaffold).first)).go(loc);
          await settle();
          expect(tester.takeException(), isNull, reason: 'while opening $loc');
          // Accessibility guidelines: 48 dp touch targets, labelled buttons,
          // readable text contrast.
          for (final g in [
            androidTapTargetGuideline,
            labeledTapTargetGuideline,
            textContrastGuideline,
          ]) {
            final r = await g.evaluate(tester);
            expect(
              r.passed,
              isTrue,
              reason: '$loc: ${g.description}\n${r.reason}',
            );
          }
        }
        await tester.runAsync(() => auth.logout());
        await settle();
        expect(tester.takeException(), isNull, reason: 'after signing out');
        expect(
          find.text(lang == ar ? 'تسجيل الدخول' : 'Sign in'),
          findsWidgets,
        );
        if (lang == ar) {
          expect(
            Directionality.of(tester.element(find.byType(Scaffold).first)),
            TextDirection.rtl,
          );
        }
      },
    );
  }
}
