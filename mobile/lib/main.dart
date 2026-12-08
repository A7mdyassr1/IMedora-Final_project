import 'package:flutter/material.dart';

import 'app.dart';
import 'core/constants/app_config.dart';
import 'core/network/api_client.dart';
import 'core/storage/token_storage.dart';
import 'features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'features/ai_assistant/domain/ai_assistant_service.dart';
import 'features/auth/data/api_auth_repository.dart';
import 'features/auth/data/mock_auth_repository.dart';
import 'features/auth/domain/auth_repository.dart';
import 'features/auth/presentation/auth_controller.dart';
import 'features/devices/data/api_device_repository.dart';
import 'features/devices/data/mock_device_repository.dart';
import 'features/devices/domain/device_repository.dart';
import 'features/notifications/data/mock_notification_repository.dart';
import 'features/notifications/domain/notification_repository.dart';
import 'features/profile/data/local_settings_repository.dart';
import 'features/profile/domain/settings_repository.dart';
import 'features/profile/presentation/settings_controller.dart';
import 'features/tickets/data/api_ticket_repository.dart';
import 'features/tickets/data/mock_ticket_repository.dart';
import 'features/tickets/domain/ticket.dart';
import 'features/tickets/domain/ticket_repository.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // ---- Composition root: the ONLY place that picks Mock vs real API. ----
  // USE_MOCK=true (default for now): demo data. USE_MOCK=false: backend at
  // API_BASE_URL for auth, devices and tickets; notifications and the AI
  // assistant switch over in Checkpoint 4. Settings stay local.
  final TokenStorage tokenStorage = SecureTokenStorage();
  final apiClient = ApiClient(
    baseUrl: AppConfig.apiBaseUrl,
    tokenStorage: tokenStorage,
  );
  final AuthRepository authRepo = AppConfig.useMock
      ? MockAuthRepository()
      : ApiAuthRepository(apiClient);
  final DeviceRepository deviceRepo = AppConfig.useMock
      ? MockDeviceRepository()
      : ApiDeviceRepository(apiClient);
  final mockNotifications = MockNotificationRepository();
  final NotificationRepository notificationRepo = mockNotifications;
  // Mock-only wiring: reporting a ticket creates a notification. With the real
  // backend the server does this.
  final MockTicketRepository? mockTickets = AppConfig.useMock
      ? MockTicketRepository(
          deviceRepo,
          onTicketCreated: mockNotifications.onTicketCreated,
        )
      : null;
  final TicketRepository ticketRepo =
      mockTickets ?? ApiTicketRepository(apiClient);
  final AiAssistantService aiService =
      MockAiAssistantService(deviceRepo, ticketRepo);
  final SettingsRepository settingsRepo = LocalSettingsRepository();

  final authController = AuthController(
    authRepo,
    tokenStorage,
    sessionEnded: apiClient.sessionEnded,
  );
  await authController.restoreSession();
  // Demo mode: new tickets are reported by whoever is signed in.
  mockTickets?.currentReporter = () {
    final u = authController.user;
    return u == null
        ? const TicketPerson(name: 'Unknown', role: '')
        : TicketPerson(id: u.id, name: u.fullName, role: u.role);
  };

  // Loaded before the first frame so the saved theme is used immediately.
  final settingsController = SettingsController(settingsRepo);
  await settingsController.load();

  runApp(ImedoraApp(
    authController: authController,
    deviceRepository: deviceRepo,
    ticketRepository: ticketRepo,
    notificationRepository: notificationRepo,
    aiAssistantService: aiService,
    settingsController: settingsController,
    apiClient: AppConfig.useMock ? null : apiClient,
  ));
}
