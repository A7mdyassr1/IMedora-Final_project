import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/profile/presentation/change_password_screen.dart';
import 'package:imedora_mobile/features/profile/presentation/profile_screen.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:provider/provider.dart';

import 'test_fakes.dart';

void main() {
  testWidgets('Profile shows the user and logs out after confirmation', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(900, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await tester.runAsync(() => auth.login('demo', 'Demo123!'));
    expect(auth.isAuthenticated, isTrue);

    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider<AuthController>.value(value: auth),
          ChangeNotifierProvider<SettingsController>(
            create: (_) => SettingsController(MemorySettingsRepository()),
          ),
        ],
        child: MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const ProfileScreen(),
        ),
      ),
    );

    expect(find.text('Dr. Sara Ahmed'), findsOneWidget);
    expect(find.text('demo@imedora.local'), findsOneWidget);
    expect(find.text('Cairo Medical Center - Main Campus'), findsOneWidget);
    expect(find.text('ICU'), findsOneWidget);
    expect(find.text('Hospital staff'), findsOneWidget);

    // Cancel keeps the session.
    await tester.tap(find.text('Log out'));
    await tester.pumpAndSettle();
    expect(find.text('Log out?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(auth.isAuthenticated, isTrue);

    // Confirm logs out.
    await tester.tap(find.text('Log out'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Log out'));
    await tester.pumpAndSettle();
    expect(auth.isAuthenticated, isFalse);
  });

  group('change password', () {
    Future<AuthController> pumpScreen(WidgetTester tester) async {
      tester.view.physicalSize = const Size(900, 2400);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
      await tester.runAsync(() => auth.login('demo', 'Demo123!'));
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthController>.value(
          value: auth,
          child: MaterialApp(
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: const ChangePasswordScreen(),
          ),
        ),
      );
      return auth;
    }

    Future<void> fill(
      WidgetTester tester,
      String cur,
      String n,
      String r,
    ) async {
      final fields = find.byType(TextFormField);
      await tester.enterText(fields.at(0), cur);
      await tester.enterText(fields.at(1), n);
      await tester.enterText(fields.at(2), r);
      await tester.tap(find.widgetWithText(FilledButton, 'Change password'));
    }

    testWidgets('checks length and the repeated password locally', (
      tester,
    ) async {
      final auth = await pumpScreen(tester);
      await fill(tester, 'Demo123!', 'short', 'other');
      await tester.pump();
      expect(find.text('At least 10 characters'), findsOneWidget);
      expect(find.text('The passwords do not match'), findsOneWidget);
      expect(auth.isAuthenticated, isTrue);
    });

    testWidgets('wrong current password shows the server message', (
      tester,
    ) async {
      final auth = await pumpScreen(tester);
      await fill(tester, 'Wrong-pass1', 'BrandNewPass1', 'BrandNewPass1');
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pump();
      expect(find.text('Current password is incorrect.'), findsOneWidget);
      expect(auth.isAuthenticated, isTrue);
    });

    testWidgets('success signs out and leaves a notice', (tester) async {
      final auth = await pumpScreen(tester);
      await fill(tester, 'Demo123!', 'BrandNewPass1', 'BrandNewPass1');
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pump();
      expect(auth.isAuthenticated, isFalse);
      expect(auth.notice, contains('sign in again'));
    });
  });

  test('demo avatar: upload, reject non-images, remove', () async {
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await auth.login('tech@imedora.local', 'Demo123!');
    expect(auth.user!.avatarUrl, isNull);
    await auth.uploadAvatar('/tmp/me.png');
    expect(auth.user!.avatarUrl, '/tmp/me.png');
    await expectLater(auth.uploadAvatar('/tmp/doc.pdf'), throwsA(anything));
    await auth.removeAvatar();
    expect(auth.user!.avatarUrl, isNull);
  });
}
