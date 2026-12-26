import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/app.dart';
import 'package:imedora_mobile/features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/domain/auth_user.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/auth/presentation/login_screen.dart';
import 'package:imedora_mobile/features/auth/presentation/starting_screen.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/home/presentation/home_screen.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/notifications/data/mock_notification_repository.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/quality/data/mock_quality_repository.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';

import 'test_fakes.dart';

/// The server accepts the session check and never answers.
class _HangingAuthRepository extends MockAuthRepository {
  @override
  Future<AuthUser?> restoreSession(String token) =>
      Completer<AuthUser?>().future;
}

/// Secure storage that answers only when the test opens [gate] (the real
/// storage answers through a platform channel, i.e. never synchronously).
class _GatedTokenStorage extends MemoryTokenStorage {
  final gate = Completer<void>();

  @override
  Future<String?> read() async {
    await gate.future;
    return token;
  }
}

Widget _app(AuthController auth) {
  final devices = MockDeviceRepository();
  final tickets = MockTicketRepository(devices);
  final inventory = MockInventoryRepository();
  return ImedoraApp(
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
  );
}

/// Startup as `main()` does it: the session check is started, NOT awaited,
/// and the first frame is drawn at once.
Future<void> _start(WidgetTester tester, AuthController auth) async {
  unawaited(auth.restoreSession());
  await tester.pumpWidget(_app(auth));
}

void main() {
  testWidgets('valid stored session: start screen first, then Home',
      (tester) async {
    final storage = MemoryTokenStorage()..token = 'mock-session-token';
    final auth = AuthController(MockAuthRepository(), storage);
    await _start(tester, auth);

    // First frame: neither a signed-in screen nor the sign-in screen.
    expect(find.byType(StartingScreen), findsOneWidget);
    expect(find.byType(HomeScreen), findsNothing);
    expect(find.byType(LoginScreen), findsNothing);

    await tester.pump(const Duration(milliseconds: 200)); // demo check
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    expect(auth.isAuthenticated, isTrue);
    expect(find.byType(StartingScreen), findsNothing);
    expect(find.byType(HomeScreen), findsOneWidget);
  });

  testWidgets('no stored session: start screen, then sign-in; Home never '
      'shown', (tester) async {
    final storage = _GatedTokenStorage(); // no token stored
    final auth = AuthController(MockAuthRepository(), storage);
    await _start(tester, auth);
    await tester.pump(const Duration(seconds: 1));
    // Still reading the storage: start screen only.
    expect(find.byType(StartingScreen), findsOneWidget);
    expect(find.byType(HomeScreen), findsNothing);
    expect(find.byType(LoginScreen), findsNothing);

    storage.gate.complete();
    await tester.pump();
    await tester.pump();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(HomeScreen), findsNothing);
    expect(find.byType(StartingScreen), findsNothing);
  });

  testWidgets('invalid stored token: deleted, sign-in shown', (tester) async {
    final storage = MemoryTokenStorage()..token = 'expired';
    final auth = AuthController(MockAuthRepository(), storage);
    await _start(tester, auth);
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(HomeScreen), findsNothing);
    expect(storage.token, isNull);
  });

  testWidgets('server never answers: sign-in with "Try again" once the '
      'restore timeout passes (not after 90 s of retries); token kept',
      (tester) async {
    final storage = MemoryTokenStorage()..token = 'stored';
    final auth = AuthController(_HangingAuthRepository(), storage,
        restoreTimeout: const Duration(seconds: 3));
    await _start(tester, auth);

    await tester.pump(const Duration(seconds: 2));
    expect(find.byType(StartingScreen), findsOneWidget);
    expect(find.byType(HomeScreen), findsNothing);
    expect(find.byType(LoginScreen), findsNothing);

    await tester.pump(const Duration(seconds: 2)); // past the 3 s limit
    await tester.pump();
    expect(auth.isRestoring, isFalse);
    expect(auth.restoreFailed, isTrue);
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
    expect(find.byType(HomeScreen), findsNothing);
    expect(storage.token, 'stored');
  });
}
