import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/inventory/data/mock_inventory_repository.dart';
import 'package:imedora_mobile/features/maintenance/data/mock_maintenance_repository.dart';
import 'package:imedora_mobile/features/maintenance/domain/maintenance.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';

const _dev1 = '22222222-2222-2222-2222-000000000001';
const _sara = TicketPerson(
    id: '11111111-1111-1111-1111-111111111111',
    name: 'Dr. Sara Ahmed',
    role: 'department_user');
const _omar = TicketPerson(
    id: '11111111-1111-1111-1111-111111111112',
    name: 'Omar Hassan',
    role: 'technician');
const _other = TicketPerson(
    id: '11111111-1111-1111-1111-111111111199',
    name: 'Other Tech',
    role: 'technician');

void main() {
  late MockTicketRepository tickets;
  late MockInventoryRepository inventory;
  late MockMaintenanceRepository maintenance;

  setUp(() {
    final devices = MockDeviceRepository();
    tickets = MockTicketRepository(devices);
    inventory = MockInventoryRepository();
    maintenance = MockMaintenanceRepository(devices, tickets, inventory);
  });

  Future<Ticket> report({TicketPerson by = _sara}) {
    tickets.currentReporter = () => by;
    return tickets.createTicket(const NewTicketRequest(
        deviceId: _dev1,
        category: ProblemCategory.notWorking,
        description: 'Will not turn on'));
  }

  NewMaintenanceRecord work(String ticketId, {List<PartUse> parts = const []}) =>
      NewMaintenanceRecord(
          deviceId: _dev1,
          maintenanceTypeId: MockMaintenanceRepository.corrective.id,
          description: 'Replaced the fuse',
          ticketId: ticketId,
          parts: parts);

  test('technician: take, start, record work with parts, resolve', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;

    expect((await tickets.getQueue()).items.map((x) => x.id), contains(t.id));
    var x = await tickets.assign(t.id, _omar.id!);
    expect(x.status, TicketStatus.assigned);
    expect((await tickets.getAssignedToMe()).items.map((x) => x.id),
        contains(t.id));

    x = await tickets.changeStatus(t.id, TicketStatus.inProgress);
    expect(x.status, TicketStatus.inProgress);

    // Resolving needs a linked maintenance record.
    await expectLater(
      tickets.changeStatus(t.id, TicketStatus.resolved),
      throwsA(isA<ConflictFailure>()
          .having((f) => f.code, 'code', 'maintenance_record_required')),
    );

    final before = (await inventory.searchStock(query: 'tubing')).items.single;
    final record = await maintenance.createRecord(
        work(t.id, parts: const [PartUse(partId: 'part-3', quantity: 2)]));
    expect(record.performedBy.id, _omar.id);
    expect(record.ticketNumber, t.number);
    final after = (await inventory.searchStock(query: 'tubing')).items.single;
    expect(after.quantityOnHand, before.quantityOnHand - 2);

    x = await tickets.changeStatus(t.id, TicketStatus.resolved);
    expect(x.status, TicketStatus.resolved);
    expect(x.updates.map((u) => u.kind), contains('work_performed'));
  });

  test('not enough stock: nothing is saved', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;
    await tickets.assign(t.id, _omar.id!);
    await expectLater(
      maintenance.createRecord(work(t.id, parts: const [
        PartUse(partId: 'part-3', quantity: 1),
        PartUse(partId: 'part-2', quantity: 1), // 0 in stock
      ])),
      throwsA(isA<ConflictFailure>()
          .having((f) => f.code, 'code', 'insufficient_stock')),
    );
    expect((await maintenance.listRecords(ticketId: t.id)).total, 0);
    expect((await inventory.searchStock(query: 'tubing')).items.single
        .quantityOnHand, 25);
  });

  test('unknown part: part_not_stocked', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;
    await tickets.assign(t.id, _omar.id!);
    expect(
      maintenance.createRecord(
          work(t.id, parts: const [PartUse(partId: 'nope', quantity: 1)])),
      throwsA(isA<ConflictFailure>()
          .having((f) => f.code, 'code', 'part_not_stocked')),
    );
  });

  test('a technician cannot work a ticket assigned to someone else', () async {
    final t = await report();
    tickets.currentReporter = () => _other;
    await tickets.assign(t.id, _other.id!);
    tickets.currentReporter = () => _omar;

    expect(tickets.changeStatus(t.id, TicketStatus.inProgress),
        throwsA(isA<ForbiddenFailure>()));
    expect(maintenance.createRecord(work(t.id)),
        throwsA(isA<ForbiddenFailure>()));
    // ...nor assign someone else.
    expect(tickets.assign(t.id, 'someone'), throwsA(isA<ForbiddenFailure>()));
  });

  test('taking a ticket twice: 409', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;
    await tickets.assign(t.id, _omar.id!);
    expect(tickets.assign(t.id, _omar.id!), throwsA(isA<ConflictFailure>()));
  });

  test('leaving: assigned returns to open; in progress keeps one', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;
    await tickets.assign(t.id, _omar.id!);
    var x = await tickets.unassign(t.id, _omar.id!);
    expect(x.status, TicketStatus.open);
    expect(x.assignees, isEmpty);

    await tickets.assign(t.id, _omar.id!);
    await tickets.changeStatus(t.id, TicketStatus.inProgress);
    expect(tickets.unassign(t.id, _omar.id!), throwsA(isA<ConflictFailure>()));
  });

  test('technicians cannot close; invalid transitions are 409', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;
    await tickets.assign(t.id, _omar.id!);
    expect(
      tickets.changeStatus(t.id, TicketStatus.closed),
      throwsA(isA<ConflictFailure>()
          .having((f) => f.code, 'code', 'invalid_status_transition')),
    );
  });

  group('technician cancelling', () {
    test('own open, unassigned ticket: cancelled', () async {
      final t = await report(by: _omar);
      final x = await tickets.changeStatus(t.id, TicketStatus.cancelled);
      expect(x.status, TicketStatus.cancelled);
    });

    test('a ticket reported by someone else: 403', () async {
      final t = await report(by: _sara);
      tickets.currentReporter = () => _omar;
      expect(tickets.changeStatus(t.id, TicketStatus.cancelled),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('own ticket once assigned: 403', () async {
      final t = await report(by: _omar);
      await tickets.assign(t.id, _omar.id!);
      expect(tickets.changeStatus(t.id, TicketStatus.cancelled),
          throwsA(isA<ForbiddenFailure>()));
    });
  });

  test('scheduled work moves the schedule forward', () async {
    tickets.currentReporter = () => _omar;
    final due = await maintenance.getDueSchedules(overdueOnly: true);
    final s = due.items.single;
    await maintenance.createRecord(NewMaintenanceRecord(
        deviceId: s.device.id,
        maintenanceTypeId: s.type.id,
        description: 'Preventive check',
        scheduleId: s.id));
    expect((await maintenance.getDueSchedules(overdueOnly: true)).total, 0);
  });

  test('only the performer adds parts to a record', () async {
    final t = await report();
    tickets.currentReporter = () => _omar;
    await tickets.assign(t.id, _omar.id!);
    final r = await maintenance.createRecord(work(t.id));
    final updated = await maintenance.addPart(
        r.id, const PartUse(partId: 'part-1', quantity: 1));
    expect(updated.parts.single.part.id, 'part-1');

    tickets.currentReporter = () => _other;
    expect(maintenance.addPart(r.id, const PartUse(partId: 'part-3', quantity: 1)),
        throwsA(isA<ForbiddenFailure>()));
  });

  group('engineer / admin rules (3b)', () {
    const mona = TicketPerson(
        id: '11111111-1111-1111-1111-111111111113',
        name: 'Eng. Mona Adel',
        role: 'biomedical_engineer');
    const karim = '11111111-1111-1111-1111-111111111115';

    Future<int> onHand(String partId) async => (await inventory.searchStock())
        .items
        .firstWhere((s) => s.part.id == partId)
        .quantityOnHand;

    test('engineer assigns a technician; staff workload follows', () async {
      final t = await report();
      tickets.currentReporter = () => mona;
      final before = (await tickets.getStaff()).items;
      expect(before.map((s) => s.id), contains(karim));
      final updated = await tickets.assign(t.id, karim);
      expect(updated.status, TicketStatus.assigned);
      expect(updated.assignees.single.name, 'Karim Nabil');
      final after = await tickets.getStaff();
      expect(
          after.items.firstWhere((s) => s.id == karim).openAssignments, 1);
      // least busy first
      final loads = [for (final s in after.items) s.openAssignments];
      expect(loads, [...loads]..sort());
    });

    test('engineer unassigns someone else', () async {
      final t = await report();
      tickets.currentReporter = () => mona;
      await tickets.assign(t.id, karim);
      final updated = await tickets.unassign(t.id, karim);
      expect(updated.assignees, isEmpty);
      expect(updated.status, TicketStatus.open);
    });

    test('technician: staff list 403, priority 403', () async {
      final t = await report();
      tickets.currentReporter = () => _omar;
      expect(tickets.getStaff(), throwsA(isA<ForbiddenFailure>()));
      expect(tickets.changePriority(t.id, TicketPriority.critical),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('priority changes; not on a cancelled ticket (409)', () async {
      final t = await report();
      tickets.currentReporter = () => mona;
      final updated = await tickets.changePriority(t.id, TicketPriority.high);
      expect(updated.priority, TicketPriority.high);
      await tickets.changeStatus(t.id, TicketStatus.cancelled);
      expect(tickets.changePriority(t.id, TicketPriority.low),
          throwsA(isA<ConflictFailure>()));
    });

    test('triage filters by status, priority and search', () async {
      await report();
      tickets.currentReporter = () => mona;
      final open = await tickets.getTriage(statuses: [TicketStatus.open]);
      expect(open.items, isNotEmpty);
      expect(open.items.every((t) => t.status == TicketStatus.open), isTrue);
      final none = await tickets.getTriage(query: 'no-such-words-here');
      expect(none.items, isEmpty);
    });

    test('engineer closes a resolved ticket and reopens another', () async {
      final t = await report();
      tickets.currentReporter = () => _omar;
      await tickets.assign(t.id, _omar.id!);
      await tickets.changeStatus(t.id, TicketStatus.inProgress);
      await maintenance.createRecord(work(t.id));
      await tickets.changeStatus(t.id, TicketStatus.resolved);
      tickets.currentReporter = () => mona;
      final reopened = await tickets.changeStatus(t.id, TicketStatus.inProgress);
      expect(reopened.status, TicketStatus.inProgress);
      tickets.currentReporter = () => _omar;
      await tickets.changeStatus(t.id, TicketStatus.resolved);
      tickets.currentReporter = () => mona;
      final closed = await tickets.changeStatus(t.id, TicketStatus.closed);
      expect(closed.status, TicketStatus.closed);
    });

    test('two users at once: a cancelled ticket refuses the technician (409)',
        () async {
      final t = await report();
      tickets.currentReporter = () => _omar;
      await tickets.assign(t.id, _omar.id!); // Omar's screen: "Start work"
      tickets.currentReporter = () => mona;
      await tickets.changeStatus(t.id, TicketStatus.cancelled);
      tickets.currentReporter = () => _omar; // Omar presses Start, too late
      await expectLater(
        tickets.changeStatus(t.id, TicketStatus.inProgress),
        throwsA(isA<ConflictFailure>()
            .having((f) => f.code, 'code', 'invalid_status_transition')),
      );
      // The reporter sees the final state.
      tickets.currentReporter = () => _sara;
      expect((await tickets.getTicketById(t.id)).status,
          TicketStatus.cancelled);
    });

    test('part quantity correction moves stock both ways', () async {
      tickets.currentReporter = () => mona;
      final start = await onHand('part-1');
      final r = await maintenance.createRecord(NewMaintenanceRecord(
          deviceId: _dev1,
          maintenanceTypeId: MockMaintenanceRepository.corrective.id,
          description: 'Sensor swap',
          parts: const [PartUse(partId: 'part-1', quantity: 1)]));
      expect(await onHand('part-1'), start - 1);
      await maintenance.changePartQuantity(r.id, 'part-1', 3);
      expect(await onHand('part-1'), start - 3);
      await expectLater(maintenance.changePartQuantity(r.id, 'part-1', 99),
          throwsA(isA<ConflictFailure>()
              .having((f) => f.code, 'code', 'insufficient_stock')));
      expect(await onHand('part-1'), start - 3, reason: 'nothing changed');
      final after = await maintenance.removePart(r.id, 'part-1');
      expect(after.parts, isEmpty);
      expect(await onHand('part-1'), start);
    });

    test('technician cannot correct records or part lines (403)', () async {
      tickets.currentReporter = () => _omar;
      expect(maintenance.correctRecord('rec-1', description: 'x'),
          throwsA(isA<ForbiddenFailure>()));
      expect(maintenance.changePartQuantity('rec-1', 'part-3', 2),
          throwsA(isA<ForbiddenFailure>()));
      expect(maintenance.removePart('rec-1', 'part-3'),
          throwsA(isA<ForbiddenFailure>()));
    });

    test('engineer corrects a description; scheduled dates are locked',
        () async {
      tickets.currentReporter = () => mona;
      final fixed =
          await maintenance.correctRecord('rec-1', description: ' Better text ');
      expect(fixed.description, 'Better text');
      final scheduled = await maintenance.createRecord(NewMaintenanceRecord(
          deviceId: _dev1,
          maintenanceTypeId: MockMaintenanceRepository.preventive.id,
          description: 'PM',
          scheduleId: 'sched-1'));
      expect(
          maintenance.correctRecord(scheduled.id,
              performedAt: DateTime.now().subtract(const Duration(days: 1))),
          throwsA(isA<ConflictFailure>()));
    });
  });
}
