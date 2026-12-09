import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:imedora_mobile/l10n/l10n.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_workflow_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance_repository.dart';
import 'package:imedora_mobile/features/tickets/presentation/ticket_details_screen.dart';
import 'package:provider/provider.dart';

import 'test_fakes.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';
const _demoUserId = '11111111-1111-1111-1111-111111111111';

Future<Ticket> _newTicket(MockTicketRepository repo) => repo.createTicket(
  const NewTicketRequest(
    deviceId: _dev1,
    category: ProblemCategory.notWorking,
    description: 'Will not turn on at all',
  ),
);

void main() {
  group('mock repository', () {
    test('reporter can cancel an open, unassigned ticket', () async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final t = await _newTicket(repo);
      expect(t.canBeCancelledByReporter(_demoUserId), isTrue);

      final c = await repo.cancelTicket(t.id);
      expect(c.status, TicketStatus.cancelled);
      expect(c.updates.last.status, TicketStatus.cancelled);
      // A second cancel is a conflict (no longer open).
      expect(() => repo.cancelTicket(t.id), throwsA(isA<ConflictFailure>()));
    });

    test('an assigned ticket cannot be cancelled', () async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final assigned = (await repo.getMyTickets()).firstWhere(
        (t) => t.assignees.isNotEmpty && t.status != TicketStatus.resolved,
        orElse: () => throw StateError('seed has no open assigned ticket'),
      );
      expect(assigned.canBeCancelledByReporter(_demoUserId), isFalse);
    });

    test('photo upload stops at 3 with attachment_limit_reached', () async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final t = await _newTicket(repo);
      for (var i = 0; i < 3; i++) {
        await repo.uploadTicketPhoto(t.id, '/tmp/p$i.jpg');
      }
      await expectLater(
        repo.uploadTicketPhoto(t.id, '/tmp/p3.jpg'),
        throwsA(
          isA<ConflictFailure>().having(
            (f) => f.code,
            'code',
            'attachment_limit_reached',
          ),
        ),
      );
      expect((await repo.getTicketById(t.id)).attachments, hasLength(3));
    });

    test('deleteAttachment removes the photo', () async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final t = await _newTicket(repo);
      final a = await repo.uploadTicketPhoto(t.id, '/tmp/p.jpg');
      await repo.deleteAttachment(a.id);
      expect((await repo.getTicketById(t.id)).attachments, isEmpty);
    });
  });

  group('ticket details cancel button', () {
    Future<void> pumpDetails(
      WidgetTester tester,
      String email,
      String ticketId,
      MockTicketRepository repo,
    ) async {
      tester.view.physicalSize = const Size(412, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
      await tester.runAsync(() => auth.login(email, 'Demo123!'));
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
                MockDeviceRepository(),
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

    testWidgets('shown to the reporter of an open unassigned ticket', (
      tester,
    ) async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final t = (await tester.runAsync(() => _newTicket(repo)))!;
      await pumpDetails(tester, 'demo@imedora.local', t.id, repo);
      expect(find.text('Cancel ticket'), findsOneWidget);
    });

    testWidgets('hidden for another user', (tester) async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final t = (await tester.runAsync(() => _newTicket(repo)))!;
      await pumpDetails(tester, 'tech@imedora.local', t.id, repo);
      expect(find.text('Ticket'), findsOneWidget);
      expect(find.text('Cancel ticket'), findsNothing);
    });

    testWidgets('confirming cancels the ticket', (tester) async {
      final repo = MockTicketRepository(MockDeviceRepository());
      final t = (await tester.runAsync(() => _newTicket(repo)))!;
      await pumpDetails(tester, 'demo@imedora.local', t.id, repo);

      await tester.tap(find.text('Cancel ticket'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(FilledButton, 'Cancel ticket'));
      await tester.pump(const Duration(seconds: 1));
      await tester.pump(const Duration(seconds: 1));

      expect(find.text('Ticket cancelled.'), findsOneWidget);
      expect(
        find.widgetWithText(OutlinedButton, 'Cancel ticket'),
        findsNothing,
      );
    });
  });
}
