import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/auth/user_role.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket_actions.dart';

const _me = 'u-me';
const _other = 'u-other';
const _hospital = 'h-1';

Ticket _ticket(TicketStatus status,
        {String reporter = _other,
        List<String> assignees = const [],
        String hospital = _hospital,
        int photos = 0}) =>
    Ticket(
      id: 't',
      number: 'TKT-1',
      deviceId: 'd',
      deviceName: 'Device',
      deviceCode: 'D-1',
      category: ProblemCategory.other,
      description: 'x',
      priority: TicketPriority.medium,
      status: status,
      createdAt: DateTime(2026),
      hospitalId: hospital,
      reportedBy: TicketPerson(id: reporter, name: 'R', role: 'department_user'),
      assignees: [
        for (final a in assignees)
          TicketAssignee(
              id: a, name: a, role: 'technician', assignedAt: DateTime(2026)),
      ],
      attachments: [
        for (var i = 0; i < photos; i++)
          TicketAttachment(id: '$i', fileName: 'p', fileUrl: 'p'),
      ],
    );

TicketActions _as(UserRole role, Ticket t) =>
    TicketActions.compute(t, userId: _me, role: role, hospitalId: _hospital);

void main() {
  group('technician', () {
    test('can take an open or assigned ticket of the own hospital', () {
      expect(_as(UserRole.technician, _ticket(TicketStatus.open)).take, isTrue);
      expect(
          _as(UserRole.technician,
                  _ticket(TicketStatus.assigned, assignees: [_other]))
              .take,
          isTrue);
      expect(
          _as(UserRole.technician,
                  _ticket(TicketStatus.open, hospital: 'h-2'))
              .take,
          isFalse);
      expect(_as(UserRole.technician, _ticket(TicketStatus.inProgress)).take,
          isFalse);
    });

    test('works only on tickets assigned to them', () {
      final mine = _as(UserRole.technician,
          _ticket(TicketStatus.assigned, assignees: [_me]));
      expect(mine.take, isFalse);
      expect(mine.start, isTrue);
      expect(mine.leave, isTrue);
      expect(mine.recordWork, isTrue);

      final others = _as(UserRole.technician,
          _ticket(TicketStatus.inProgress, assignees: [_other]));
      expect(others.resolve, isFalse);
      expect(others.waitForParts, isFalse);
      expect(others.recordWork, isFalse);
    });

    test('status buttons follow the transition table', () {
      final inProgress = _as(UserRole.technician,
          _ticket(TicketStatus.inProgress, assignees: [_me]));
      expect(inProgress.start, isFalse);
      expect(inProgress.waitForParts, isTrue);
      expect(inProgress.resolve, isTrue);

      final waiting = _as(UserRole.technician,
          _ticket(TicketStatus.waitingForParts, assignees: [_me]));
      expect(waiting.resume, isTrue);
      expect(waiting.resolve, isTrue);

      final resolved = _as(UserRole.technician,
          _ticket(TicketStatus.resolved, assignees: [_me]));
      expect(resolved.close, isFalse);
      expect(resolved.reopen, isFalse);
      expect(resolved.resolve, isFalse);
    });

    test('cancels only an own open, unassigned ticket', () {
      expect(
          _as(UserRole.technician, _ticket(TicketStatus.open, reporter: _me))
              .cancel,
          isTrue);
      expect(_as(UserRole.technician, _ticket(TicketStatus.open)).cancel,
          isFalse);
      expect(
          _as(UserRole.technician,
                  _ticket(TicketStatus.assigned,
                      reporter: _me, assignees: [_other]))
              .cancel,
          isFalse);
    });
  });

  test('engineer of the hospital manages any ticket', () {
    final a = _as(UserRole.biomedicalEngineer,
        _ticket(TicketStatus.inProgress, assignees: [_other]));
    expect(a.managesTicket, isTrue);
    expect(a.resolve, isTrue);
    expect(a.cancel, isTrue);
    expect(a.recordWork, isTrue);
    expect(a.leave, isFalse); // not an assignee

    final resolved =
        _as(UserRole.biomedicalEngineer, _ticket(TicketStatus.resolved));
    expect(resolved.close, isTrue);
    expect(resolved.reopen, isTrue);

    final otherHospital = _as(UserRole.biomedicalEngineer,
        _ticket(TicketStatus.open, hospital: 'h-2'));
    expect(otherHospital.managesTicket, isFalse);
  });

  test('admin manages tickets of every hospital', () {
    expect(
        _as(UserRole.admin, _ticket(TicketStatus.open, hospital: 'h-9'))
            .managesTicket,
        isTrue);
  });

  test('department user: no work actions, photos on own tickets', () {
    final own = _as(UserRole.departmentUser,
        _ticket(TicketStatus.open, reporter: _me));
    expect(own.hasWorkActions, isFalse);
    expect(own.cancel, isTrue);
    expect(own.addPhoto, isTrue);
    expect(
        _as(UserRole.departmentUser,
                _ticket(TicketStatus.open, reporter: _me, photos: 3))
            .addPhoto,
        isFalse);
    expect(
        _as(UserRole.departmentUser, _ticket(TicketStatus.closed, reporter: _me))
            .addPhoto,
        isFalse);
  });

  test('nothing to do on closed or cancelled tickets', () {
    for (final s in [TicketStatus.closed, TicketStatus.cancelled]) {
      final a = _as(UserRole.biomedicalEngineer, _ticket(s, assignees: [_me]));
      expect(a.hasWorkActions, isFalse);
      expect(a.cancel, isFalse);
    }
  });

  group('engineer / admin actions (3b)', () {
    test('engineer of the hospital manages assignments and priority', () {
      final a = _as(UserRole.biomedicalEngineer,
          _ticket(TicketStatus.assigned, assignees: [_other]));
      expect(a.assignOthers, isTrue);
      expect(a.unassignOthers, isTrue);
      expect(a.changePriority, isTrue);
      expect(a.hasWorkActions, isTrue);
    });

    test('no one to unassign on an open ticket', () {
      final a = _as(UserRole.biomedicalEngineer, _ticket(TicketStatus.open));
      expect(a.assignOthers, isTrue);
      expect(a.unassignOthers, isFalse);
    });

    test('engineer of another hospital: no manager actions', () {
      final a = _as(UserRole.biomedicalEngineer,
          _ticket(TicketStatus.assigned, assignees: [_other], hospital: 'h-2'));
      expect(a.assignOthers, isFalse);
      expect(a.unassignOthers, isFalse);
      expect(a.changePriority, isFalse);
    });

    test('admin of the organization: any hospital', () {
      final a = _as(UserRole.admin,
          _ticket(TicketStatus.inProgress, assignees: [_other], hospital: 'h-2'));
      expect(a.assignOthers, isTrue);
      expect(a.changePriority, isTrue);
    });

    test('technician: never assigns others nor changes priority', () {
      final a = _as(UserRole.technician,
          _ticket(TicketStatus.assigned, assignees: [_me, _other]));
      expect(a.assignOthers, isFalse);
      expect(a.unassignOthers, isFalse);
      expect(a.changePriority, isFalse);
    });

    test('resolved: close / reopen, no assignment changes', () {
      final a = _as(UserRole.biomedicalEngineer,
          _ticket(TicketStatus.resolved, assignees: [_other]));
      expect(a.close, isTrue);
      expect(a.reopen, isTrue);
      expect(a.assignOthers, isFalse);
      expect(a.unassignOthers, isFalse);
      expect(a.changePriority, isTrue);
    });

    test('closed or cancelled: nothing', () {
      for (final s in [TicketStatus.closed, TicketStatus.cancelled]) {
        final a = _as(UserRole.admin, _ticket(s, assignees: [_other]));
        expect(a.hasWorkActions, isFalse, reason: s.name);
      }
    });
  });
}
