// Live UI test: the WHOLE app (router, screens, real Api* repositories)
// rendered by the Flutter test runner and talking to a RUNNING local backend,
// which proxies the AI chat to the AI service and the local model.
//
// Not part of the offline suite. Same environment as live_backend_test.dart:
//   IMEDORA_LIVE_EMAIL / IMEDORA_LIVE_PASSWORD (synthetic integration user)
//   flutter test test_live/live_ui_test.dart
// No database writes: sign-in, reads and AI chat only.
@Tags(['live'])
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/ai_assistant/data/api_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/presentation/ai_assistant_screen.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/auth/presentation/login_screen.dart';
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

final _env = Platform.environment;
final _base = _env['IMEDORA_LIVE_BASE_URL'] ?? 'http://127.0.0.1:8000/api/v1';
final _email = _env['IMEDORA_LIVE_EMAIL'];
final _password = _env['IMEDORA_LIVE_PASSWORD'];

void _log(String s) => stdout.writeln('LIVE-UI | $s');

void main() {
  final skip = (_email == null || _password == null)
      ? 'IMEDORA_LIVE_EMAIL / IMEDORA_LIVE_PASSWORD not set'
      : null;

  for (final lang in [AppLanguage.en, AppLanguage.ar]) {
    testWidgets('sign in through the UI, open screens, ask the AI (${lang.name})',
        skip: skip != null, (tester) async {
      HttpOverrides.global = null; // real network (the test binding blocks it)
      tester.view.physicalSize = const Size(412, 915);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);

      final storage = MemoryTokenStorage();
      final api = ApiClient(baseUrl: _base, tokenStorage: storage);
      final auth = AuthController(ApiAuthRepository(api), storage,
          sessionEnded: api.sessionEnded);
      final settings = SettingsController(MemorySettingsRepository());
      await settings.setLanguage(lang);
      final tickets = ApiTicketRepository(api);
      await tester.pumpWidget(ImedoraApp(
        authController: auth,
        deviceRepository: ApiDeviceRepository(api),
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

      /// Lets real network I/O complete, then draws frames, until [done].
      Future<Duration> waitFor(bool Function() done, {int seconds = 30}) async {
        final sw = Stopwatch()..start();
        while (!done() && sw.elapsed.inSeconds < seconds) {
          await tester.runAsync(
              () => Future<void>.delayed(const Duration(milliseconds: 100)));
          await tester.pump();
        }
        await tester.pump();
        return sw.elapsed;
      }

      expect(find.byType(LoginScreen), findsOneWidget);
      await tester.enterText(find.byType(TextFormField).at(0), _email!);
      await tester.enterText(find.byType(TextFormField).at(1), _password!);
      await tester.tap(find.byType(FilledButton).first);
      final signIn = await waitFor(() => auth.isAuthenticated);
      _log('[${lang.name}] signed in through the login screen in '
          '${signIn.inMilliseconds} ms');
      expect(auth.isAuthenticated, isTrue);
      expect(storage.token, isNotNull);

      // Every screen this role can reach renders against the real backend
      // (empty data, or the server's refusal) without throwing.
      final router = GoRouter.of(tester.element(find.byType(Scaffold).first));
      for (final loc in ['/home', '/tickets', '/devices', '/notifications', '/profile', '/report']) {
        router.go(loc);
        await waitFor(() => false, seconds: 2);
        final texts = tester
            .widgetList<Text>(find.byType(Text))
            .map((t) => t.data ?? '')
            .where((s) => s.trim().isNotEmpty)
            .take(6)
            .join(' | ');
        final ex = tester.takeException();
        _log('[${lang.name}] $loc -> exception=${ex ?? 'none'} '
            'texts: ${texts.length > 160 ? texts.substring(0, 160) : texts}');
        expect(ex, isNull, reason: loc);
        // Nothing invented: no demo record codes on a real backend.
        expect(find.textContaining('DEV-00'), findsNothing, reason: loc);
      }

      router.go('/ai');
      await waitFor(() => false, seconds: 1);
      expect(find.byType(AiAssistantScreen), findsOneWidget);
      expect(find.textContaining('DEV-001'), findsNothing,
          reason: 'no demo-only suggestion on the real assistant');

      final question = lang == AppLanguage.ar
          ? 'حسب دليل الاستخدام، كيف يتم تنظيف جهاز التخدير؟'
          : 'According to the manual, how should an anesthesia machine be cleaned?';
      final before = find.byType(Text).evaluate().length;
      await tester.enterText(find.byType(TextField).last, question);
      await tester.testTextInput.receiveAction(TextInputAction.send);
      final took = await waitFor(
        () =>
            find.textContaining('reference documents').evaluate().isNotEmpty ||
            find.textContaining('الوثائق المرجعية').evaluate().isNotEmpty ||
            find.textContaining('Not verified').evaluate().isNotEmpty ||
            find.textContaining('لم يتم التحقق').evaluate().isNotEmpty ||
            find.textContaining('withheld').evaluate().isNotEmpty ||
            find.textContaining('حجب').evaluate().isNotEmpty ||
            find.textContaining('unavailable').evaluate().isNotEmpty,
        seconds: 60,
      );
      final notices = [
        'reference documents', 'الوثائق المرجعية', 'Not verified',
        'لم يتم التحقق', 'withheld', 'حجب', 'not available', 'غير متاحة',
      ].where((s) => find.textContaining(s).evaluate().isNotEmpty).toList();
      final rtlTexts = tester
          .widgetList<Text>(find.byType(Text))
          .where((t) => t.textDirection == TextDirection.rtl)
          .length;
      _log('[${lang.name}] AI answer rendered after ${took.inMilliseconds} ms; '
          'texts before=$before after=${find.byType(Text).evaluate().length}; '
          'notes shown=$notices; rtl-laid-out texts=$rtlTexts');
      expect(notices, isNotEmpty, reason: 'the answer bubble and its trust note are on screen');
      if (lang == AppLanguage.ar) expect(rtlTexts, greaterThan(0));

      // Sign out from the profile screen's controller: token removed.
      await tester.runAsync(auth.logout);
      await waitFor(() => find.byType(LoginScreen).evaluate().isNotEmpty, seconds: 5);
      expect(find.byType(LoginScreen), findsOneWidget);
      expect(storage.token, isNull);
      // Unmount, then run the test clock past every pending timer (request
      // timeouts, debounces) started while real network time was passing.
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(minutes: 3));
      auth.dispose();
    });
  }
}
