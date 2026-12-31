import 'dart:async';

import 'package:flutter/material.dart';

import 'app.dart';
import 'core/constants/app_config.dart';
import 'core/network/api_client.dart';
import 'core/storage/draft_store.dart';
import 'core/storage/token_storage.dart';
import 'core/widgets/config_error_app.dart';
import 'features/ai_assistant/data/api_ai_assistant_service.dart';
import 'features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'features/ai_assistant/domain/ai_assistant_service.dart';
import 'features/auth/data/api_auth_repository.dart';
import 'features/auth/data/mock_auth_repository.dart';
import 'features/auth/domain/auth_repository.dart';
import 'features/auth/presentation/auth_controller.dart';
import 'features/devices/data/api_device_repository.dart';
import 'features/devices/data/mock_device_repository.dart';
import 'features/devices/domain/device_repository.dart';
import 'features/inventory/data/api_inventory_repository.dart';
import 'features/inventory/data/mock_inventory_repository.dart';
import 'features/inventory/domain/inventory.dart';
import 'features/maintenance/data/api_maintenance_repository.dart';
import 'features/maintenance/data/mock_maintenance_repository.dart';
import 'features/maintenance/domain/maintenance_repository.dart';
import 'features/notifications/data/api_notification_repository.dart';
import 'features/notifications/data/mock_notification_repository.dart';
import 'features/notifications/domain/notification_repository.dart';
import 'features/profile/data/local_settings_repository.dart';
import 'features/profile/domain/settings_repository.dart';
import 'features/profile/presentation/settings_controller.dart';
import 'features/quality/data/api_quality_repository.dart';
import 'features/quality/data/mock_quality_repository.dart';
import 'features/quality/domain/quality.dart';
import 'features/tickets/data/api_ticket_repository.dart';
import 'features/tickets/data/api_ticket_workflow_repository.dart';
import 'features/tickets/data/mock_ticket_repository.dart';
import 'features/tickets/domain/ticket.dart';
import 'features/tickets/domain/ticket_repository.dart';
import 'features/tickets/domain/ticket_workflow_repository.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // ---- Fail closed: an unsafe or broken configuration never starts. ----
  // Profile and release builds refuse demo data, the demo assistant, the
  // emulator default URL and plain HTTP (AppConfig.problems). Nothing else
  // is created, so no demo account or fake record can be reached.
  final problems = AppConfig.problems();
  if (problems.isNotEmpty) {
    runApp(ConfigErrorApp(problems: problems));
    return;
  }

  // ---- Composition root: the ONLY place that picks Mock vs real API. ----
  // USE_MOCK=false (default): backend at API_BASE_URL for everything (auth,
  // devices, tickets, technical work, notifications, AI assistant).
  // USE_MOCK=true (debug builds only, asked for explicitly): demo data.
  // Settings stay local.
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
  final MockNotificationRepository? mockNotifications =
      AppConfig.useMock ? MockNotificationRepository() : null;
  final NotificationRepository notificationRepo =
      mockNotifications ?? ApiNotificationRepository(apiClient);
  // Mock-only wiring: reporting a ticket creates a notification. With the real
  // backend the server does this.
  final MockTicketRepository? mockTickets = AppConfig.useMock
      ? MockTicketRepository(
          deviceRepo,
          onTicketCreated: mockNotifications!.onTicketCreated,
        )
      : null;
  final TicketRepository ticketRepo =
      mockTickets ?? ApiTicketRepository(apiClient);
  final TicketWorkflowRepository workflowRepo =
      mockTickets ?? ApiTicketWorkflowRepository(apiClient);
  final MockInventoryRepository? mockInventory =
      AppConfig.useMock ? MockInventoryRepository() : null;
  final InventoryRepository inventoryRepo =
      mockInventory ?? ApiInventoryRepository(apiClient);
  final MaintenanceRepository maintenanceRepo = mockTickets != null
      ? MockMaintenanceRepository(deviceRepo, mockTickets, mockInventory!)
      : ApiMaintenanceRepository(apiClient);
  final QualityRepository qualityRepo = AppConfig.useMock
      ? MockQualityRepository()
      : ApiQualityRepository(apiClient);
  // AI_MOCK=true keeps the demo assistant on a real backend whose AI link
  // is down (approved prompt §8).
  final AiAssistantService aiService = AppConfig.useMock || AppConfig.aiMock
      ? MockAiAssistantService(deviceRepo, ticketRepo)
      : ApiAiAssistantService(apiClient);
  final SettingsRepository settingsRepo = LocalSettingsRepository();

  final authController = AuthController(
    authRepo,
    tokenStorage,
    sessionEnded: apiClient.sessionEnded,
  );
  // NOT awaited: the first frame shows the start screen while the stored
  // session is checked (one request, at most
  // AppConfig.sessionRestoreTimeout). isRestoring is already true here, so
  // the router keeps the sign-in and signed-in screens closed until the
  // check ends.
  unawaited(authController.restoreSession());
  // Demo mode: new tickets are reported by whoever is signed in.
  TicketPerson signedIn() {
    final u = authController.user;
    return u == null
        ? const TicketPerson(name: 'Unknown', role: '')
        : TicketPerson(id: u.id, name: u.fullName, role: u.role);
  }

  mockTickets?.currentReporter = signedIn;
  if (deviceRepo is MockDeviceRepository) {
    deviceRepo.currentRole = () => signedIn().role;
  }
  if (qualityRepo is MockQualityRepository) {
    qualityRepo.currentUser = signedIn;
  }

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
    ticketWorkflowRepository: workflowRepo,
    maintenanceRepository: maintenanceRepo,
    inventoryRepository: inventoryRepo,
    qualityRepository: qualityRepo,
    apiClient: AppConfig.useMock ? null : apiClient,
    // Unsent forms survive closing the app (demo mode too).
    draftStore: SecureDraftStore(),
  ));
}
