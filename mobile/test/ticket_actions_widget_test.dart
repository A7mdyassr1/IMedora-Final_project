import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance_repository.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_workflow_repository.dart';
import 'package:imedora_mobile/features/tickets/presentation/ticket_details_screen.dart';
import 'package:provider/provider.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';

void main() {
  late MockTicketRepository repo;

  Future<Ticket> reportAsSara() => repo.createTicket(
    const NewTicketRequest(
      deviceId: _dev1,
      category: ProblemCategory.notWorking,
      description: 'Will not turn on',
    ),
  );

  Future<void> pumpAs(
    WidgetTester tester,
    String email,
    String ticketId,
  ) async {
    tester.view.physicalSize = const Size(412, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await tester.runAsync(() => auth.login(email, 'Demo123!'));
    final u = auth.user!;
    repo.currentReporter = () =>
        TicketPerson(id: u.id, name: u.fullName, role: u.role);
    final devices = MockDeviceRepository();
    final router = GoRouter(
      initialLocation: '/t',
      routes: [
        GoRoute(
          path: '/t',
          builder: (_, _) => TicketDetailsScreen(ticketId: ticketId),
        ),
      ],
    );
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider<AuthController>.value(value: auth),
          Provider<TicketRepository>.value(value: repo),
          Provider<TicketWorkflowRepository>.value(value: repo),
          Provider<MaintenanceRepository>.value(
            value: MockMaintenanceRepository(
              devices,
              repo,
              MockInventoryRepository(),
            ),
          ),
        ],
        child: MaterialApp.router(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ),
    );
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
  }

  setUp(() => repo = MockTicketRepository(MockDeviceRepository()));

  testWidgets('technician takes an open ticket, then can start work', (
    tester,
  ) async {
    final t = (await tester.runAsync(reportAsSara))!;
    await pumpAs(tester, 'tech@imedora.local', t.id);

    expect(find.text('Take ticket'), findsOneWidget);
    expect(find.text('Start work'), findsNothing);
    expect(find.text('Work records'), findsOneWidget);

    await tester.tap(find.text('Take ticket'));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));

    expect(find.text('You took ${t.number}.'), findsOneWidget);
    expect(find.text('Take ticket'), findsNothing);
    expect(find.text('Start work'), findsOneWidget);
    expect(find.text('Leave ticket'), findsOneWidget);
    expect(find.text('Record work'), findsOneWidget);
    // Not the reporter, and the ticket is assigned: no cancel.
    expect(find.text('Cancel ticket'), findsNothing);
    await tester.pump(const Duration(seconds: 5)); // snackbar timer
  });

  testWidgets('resolve without a work record offers to record it', (
    tester,
  ) async {
    final t = (await tester.runAsync(reportAsSara))!;
    repo.currentReporter = () => const TicketPerson(
      id: '11111111-1111-1111-1111-111111111112',
      name: 'Omar Hassan',
      role: 'technician',
    );
    await tester.runAsync(() async {
      await repo.assign(t.id, '11111111-1111-1111-1111-111111111112');
      await repo.changeStatus(t.id, TicketStatus.inProgress);
    });
    await pumpAs(tester, 'tech@imedora.local', t.id);

    await tester.tap(find.text('Resolve'));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Record the work first'), findsOneWidget);
  });

  testWidgets('department user sees no work actions on their ticket', (
    tester,
  ) async {
    final t = (await tester.runAsync(reportAsSara))!;
    await pumpAs(tester, 'demo@imedora.local', t.id);
    expect(find.text('Take ticket'), findsNothing);
    expect(find.text('Record work'), findsNothing);
    expect(find.text('Work records'), findsNothing);
    expect(find.text('Add photo'), findsOneWidget);
    expect(find.text('Cancel ticket'), findsOneWidget);
  });

  Future<void> settle(WidgetTester tester) async {
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(seconds: 1));
  }

  testWidgets('engineer assigns a technician from the staff picker', (
    tester,
  ) async {
    final t = (await tester.runAsync(reportAsSara))!;
    await pumpAs(tester, 'engineer@imedora.local', t.id);

    expect(find.text('Assign staff'), findsOneWidget);
    expect(find.text('Priority'), findsOneWidget);
    expect(find.text('Unassign'), findsNothing); // nobody assigned yet

    await tester.tap(find.text('Assign staff'));
    await settle(tester);
    expect(find.text('Assign to'), findsOneWidget);
    expect(find.text('Karim Nabil'), findsOneWidget);
    await tester.tap(find.text('Karim Nabil'));
    await settle(tester);

    expect(find.text('Karim Nabil assigned to ${t.number}.'), findsOneWidget);
    expect(find.text('Unassign'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5)); // snackbar timer
  });

  testWidgets('engineer raises the priority', (tester) async {
    final t = (await tester.runAsync(reportAsSara))!;
    await pumpAs(tester, 'engineer@imedora.local', t.id);

    await tester.tap(find.text('Priority'));
    await settle(tester);
    await tester.tap(find.text('Critical'));
    await settle(tester);

    expect(find.text('Priority changed to Critical.'), findsWidgets);
    final saved = (await tester.runAsync(() => repo.getTicketById(t.id)))!;
    expect(saved.priority, TicketPriority.critical);
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('technician sees no engineer actions', (tester) async {
    final t = (await tester.runAsync(reportAsSara))!;
    await pumpAs(tester, 'tech@imedora.local', t.id);
    expect(find.text('Assign staff'), findsNothing);
    expect(find.text('Priority'), findsNothing);
    expect(find.text('Unassign'), findsNothing);
  });
}
