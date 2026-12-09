import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import 'l10n/l10n.dart';
import 'core/network/api_client.dart';
import 'core/storage/draft_store.dart';
import 'core/routing/app_router.dart';
import 'core/theme/app_theme.dart';
import 'features/ai_assistant/domain/ai_assistant_service.dart';
import 'features/auth/presentation/auth_controller.dart';
import 'features/devices/domain/device_repository.dart';
import 'features/inventory/domain/inventory.dart';
import 'features/maintenance/domain/maintenance_repository.dart';
import 'features/notifications/domain/notification_repository.dart';
import 'features/notifications/presentation/notifications_controller.dart';
import 'features/profile/presentation/settings_controller.dart';
import 'features/quality/domain/quality.dart';
import 'features/tickets/domain/ticket_repository.dart';
import 'features/tickets/domain/ticket_workflow_repository.dart';
import 'features/tickets/presentation/tickets_controller.dart';

class ImedoraApp extends StatefulWidget {
  const ImedoraApp({
    super.key,
    required this.authController,
    required this.deviceRepository,
    required this.ticketRepository,
    required this.notificationRepository,
    required this.aiAssistantService,
    required this.settingsController,
    required this.ticketWorkflowRepository,
    required this.maintenanceRepository,
    required this.inventoryRepository,
    required this.qualityRepository,
    this.apiClient,
    this.draftStore,
  });

  /// Null in demo mode and in most tests. Used to load protected images.
  final ApiClient? apiClient;
  final AuthController authController;
  final DeviceRepository deviceRepository;
  final TicketRepository ticketRepository;
  final NotificationRepository notificationRepository;
  final AiAssistantService aiAssistantService;
  final SettingsController settingsController;

  // Technical staff workflows (department users never reach them).
  final TicketWorkflowRepository ticketWorkflowRepository;
  final MaintenanceRepository maintenanceRepository;
  final InventoryRepository inventoryRepository;
  final QualityRepository qualityRepository;

  /// Unsent forms; in memory when not given (tests).
  final DraftStore? draftStore;

  @override
  State<ImedoraApp> createState() => _ImedoraAppState();
}

class _ImedoraAppState extends State<ImedoraApp> {
  late final GoRouter _router = buildRouter(widget.authController);

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider<AuthController>.value(
          value: widget.authController,
        ),
        ChangeNotifierProvider<SettingsController>.value(
          value: widget.settingsController,
        ),
        Provider<ApiClient?>.value(value: widget.apiClient),
        Provider<DraftStore?>(
          create: (_) => widget.draftStore ?? MemoryDraftStore(),
        ),
        Provider<DeviceRepository>.value(value: widget.deviceRepository),
        Provider<TicketRepository>.value(value: widget.ticketRepository),
        Provider<AiAssistantService>.value(value: widget.aiAssistantService),
        Provider<TicketWorkflowRepository>.value(
          value: widget.ticketWorkflowRepository,
        ),
        Provider<MaintenanceRepository>.value(
          value: widget.maintenanceRepository,
        ),
        Provider<InventoryRepository>.value(value: widget.inventoryRepository),
        Provider<QualityRepository>.value(value: widget.qualityRepository),
        ChangeNotifierProvider<TicketsController>(
          create: (_) =>
              TicketsController(widget.ticketRepository, widget.authController),
        ),
        ChangeNotifierProvider<NotificationsController>(
          create: (_) => NotificationsController(
            widget.notificationRepository,
            widget.authController,
          ),
        ),
      ],
      child: _LifecycleHooks(
        child: Consumer<SettingsController>(
          builder: (context, settings, _) {
            final language = resolveLanguage(settings.locale);
            return MaterialApp.router(
              onGenerateTitle: (c) => AppLocalizations.of(c).appName,
              debugShowCheckedModeBanner: false,
              theme: AppTheme.light(languageCode: language),
              darkTheme: AppTheme.dark(languageCode: language),
              themeMode: settings.themeMode,
              locale: Locale(language),
              supportedLocales: AppLocalizations.supportedLocales,
              localizationsDelegates: AppLocalizations.localizationsDelegates,
              routerConfig: _router,
            );
          },
        ),
      ),
    );
  }
}

/// Foreground / background: notifications are refreshed when the app comes
/// back and are not polled while it is in the background (no push).
class _LifecycleHooks extends StatefulWidget {
  const _LifecycleHooks({required this.child});
  final Widget child;

  @override
  State<_LifecycleHooks> createState() => _LifecycleHooksState();
}

class _LifecycleHooksState extends State<_LifecycleHooks> {
  late final AppLifecycleListener _listener = AppLifecycleListener(
    onResume: () => context.read<NotificationsController>().onResumed(),
    onPause: () => context.read<NotificationsController>().onPaused(),
  );

  @override
  void initState() {
    super.initState();
    _listener; // create it now
  }

  @override
  void dispose() {
    _listener.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
