import 'package:go_router/go_router.dart';

import '../../features/ai_assistant/presentation/ai_assistant_screen.dart';
import '../../features/auth/presentation/auth_controller.dart';
import '../../features/auth/presentation/forgot_password_screen.dart';
import '../../features/auth/presentation/login_screen.dart';
import '../../features/auth/presentation/starting_screen.dart';
import '../../features/devices/domain/device.dart';
import '../../features/devices/presentation/device_overview_screen.dart';
import '../../features/devices/presentation/devices_screen.dart';
import '../../features/home/presentation/home_screen.dart';
import '../../features/maintenance/presentation/device_technical_screen.dart';
import '../../features/maintenance/presentation/due_work_screen.dart';
import '../../features/maintenance/presentation/maintenance_record_screen.dart';
import '../../features/maintenance/presentation/record_work_screen.dart';
import '../../features/notifications/presentation/notifications_screen.dart';
import '../../features/profile/presentation/change_password_screen.dart';
import '../../features/profile/presentation/notification_settings_screen.dart';
import '../../features/profile/presentation/profile_screen.dart';
import '../../features/qr_scanner/presentation/qr_scanner_screen.dart';
import '../../features/tickets/presentation/device_tickets_screen.dart';
import '../../features/tickets/presentation/report_problem_screen.dart';
import '../../features/tickets/presentation/ticket_details_screen.dart';
import '../../features/tickets/presentation/tickets_screen.dart';
import '../auth/user_role.dart';
import '../widgets/main_scaffold.dart';
import 'role_navigation.dart';

class AppRoutes {
  AppRoutes._();
  static const login = '/login';

  /// Start screen while the stored session is checked (no data, no action).
  static const starting = '/starting';
  static const forgotPassword = '/forgot-password';
  static const home = '/home';
  static const tickets = '/tickets';
  static const devices = '/devices';
  static const ai = '/ai';
  static const profile = '/profile';

  /// Full-screen routes (outside the bottom bar), opened with push.
  static const scan = '/scan';
  static const report = '/report';
  static const notifications = '/notifications';
  static const notificationSettings = '/settings/notifications';
  static const changePassword = '/settings/password';
  static const assistant = '/assistant';
  static String assistantPath({String? deviceId}) =>
      deviceId == null ? assistant : '$assistant?deviceId=$deviceId';
  static String reportPath({String? deviceId}) =>
      deviceId == null ? report : '$report?deviceId=$deviceId';
  static const device = '/device/:id';
  static String devicePath(String id) => '/device/$id';

  static const deviceTickets = '/device/:id/tickets';
  static String deviceTicketsPath(String id) => '/device/$id/tickets';

  static const ticket = '/ticket/:id';
  static String ticketPath(String id) => '/ticket/$id';

  // Technical staff only (`/maintenance` is guarded in role_navigation.dart).
  static const recordWork = '/maintenance/record';
  static String recordWorkPath({
    required String deviceId,
    String? ticketId,
    String? scheduleId,
    String? typeId,
  }) =>
      Uri(path: recordWork, queryParameters: {
        'deviceId': deviceId,
        'ticketId': ?ticketId,
        'scheduleId': ?scheduleId,
        'typeId': ?typeId,
      }).toString();
  static const maintenanceRecord = '/maintenance/records/:id';
  static String maintenanceRecordPath(String id) => '/maintenance/records/$id';
  static const dueWork = '/maintenance/due';
  static const deviceTechnical = '/maintenance/device/:id';
  static String deviceTechnicalPath(String id) => '/maintenance/device/$id';
}

GoRouter buildRouter(AuthController auth) {
  return GoRouter(
    initialLocation: AppRoutes.home,
    refreshListenable: auth, // re-runs redirect on login/logout
    redirect: (context, state) {
      final loc = state.matchedLocation;
      // Session check running: only the start screen (never a signed-in
      // screen, nor the sign-in screen for a session that may be valid).
      if (auth.isRestoring) {
        return loc == AppRoutes.starting ? null : AppRoutes.starting;
      }
      final onAuthPage =
          loc == AppRoutes.login || loc == AppRoutes.forgotPassword;
      if (!auth.isAuthenticated) return onAuthPage ? null : AppRoutes.login;
      if (onAuthPage || loc == AppRoutes.starting) return AppRoutes.home;
      // Role guard (client-side hint; the server still decides).
      final role = auth.user?.userRole ?? UserRole.unknown;
      if (!canOpenLocation(role, loc)) return AppRoutes.home;
      return null;
    },
    routes: [
      GoRoute(
        path: AppRoutes.starting,
        builder: (_, _) => const StartingScreen(),
      ),
      GoRoute(path: AppRoutes.login, builder: (_, _) => const LoginScreen()),
      GoRoute(
        path: AppRoutes.forgotPassword,
        builder: (_, _) => const ForgotPasswordScreen(),
      ),
      GoRoute(path: AppRoutes.scan, builder: (_, _) => const QrScannerScreen()),
      GoRoute(
        path: AppRoutes.report,
        builder: (_, state) => ReportProblemScreen(
          deviceId: state.uri.queryParameters['deviceId'],
          initialDevice: state.extra is Device ? state.extra as Device : null,
        ),
      ),
      GoRoute(
        path: AppRoutes.device,
        builder: (_, state) => DeviceOverviewScreen(
          deviceId: state.pathParameters['id']!,
          initialDevice: state.extra is Device ? state.extra as Device : null,
        ),
      ),
      GoRoute(
        path: AppRoutes.notificationSettings,
        builder: (_, _) => const NotificationSettingsScreen(),
      ),
      GoRoute(
        path: AppRoutes.changePassword,
        builder: (_, _) => const ChangePasswordScreen(),
      ),
      GoRoute(
        path: AppRoutes.assistant,
        builder: (_, state) => AiAssistantScreen(
          deviceId: state.uri.queryParameters['deviceId'],
        ),
      ),
      GoRoute(
        path: AppRoutes.notifications,
        builder: (_, _) => const NotificationsScreen(),
      ),
      GoRoute(
        path: AppRoutes.deviceTickets,
        builder: (_, state) =>
            DeviceTicketsScreen(deviceId: state.pathParameters['id']!),
      ),
      GoRoute(
        path: AppRoutes.recordWork,
        builder: (_, state) {
          final q = state.uri.queryParameters;
          return RecordWorkScreen(
            deviceId: q['deviceId'] ?? '',
            ticketId: q['ticketId'],
            scheduleId: q['scheduleId'],
            typeId: q['typeId'],
          );
        },
      ),
      GoRoute(
        path: AppRoutes.maintenanceRecord,
        builder: (_, state) =>
            MaintenanceRecordScreen(recordId: state.pathParameters['id']!),
      ),
      GoRoute(
        path: AppRoutes.dueWork,
        builder: (_, _) => const DueWorkScreen(),
      ),
      GoRoute(
        path: AppRoutes.deviceTechnical,
        builder: (_, state) =>
            DeviceTechnicalScreen(deviceId: state.pathParameters['id']!),
      ),
      GoRoute(
        path: AppRoutes.ticket,
        builder: (_, state) =>
            TicketDetailsScreen(ticketId: state.pathParameters['id']!),
      ),
      // 4 tabs. "Scan" is not a tab: it opens the full-screen scanner.
      StatefulShellRoute.indexedStack(
        builder: (context, state, shell) => MainScaffold(shell: shell),
        branches: [
          StatefulShellBranch(routes: [
            GoRoute(path: AppRoutes.home, builder: (_, _) => const HomeScreen()),
          ]),
          StatefulShellBranch(routes: [
            GoRoute(path: AppRoutes.tickets, builder: (_, _) => const TicketsScreen()),
          ]),
          // Order must match ShellBranch in role_navigation.dart.
          StatefulShellBranch(routes: [
            GoRoute(
              path: AppRoutes.devices,
              builder: (_, _) => const DevicesScreen(),
            ),
          ]),
          StatefulShellBranch(routes: [
            GoRoute(path: AppRoutes.ai, builder: (_, _) => const AiAssistantScreen()),
          ]),
          StatefulShellBranch(routes: [
            GoRoute(path: AppRoutes.profile, builder: (_, _) => const ProfileScreen()),
          ]),
        ],
      ),
    ],
  );
}
