import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../devices/domain/device_repository.dart';
import '../domain/staff_member.dart';
import '../domain/ticket.dart';
import '../domain/ticket_repository.dart';
import '../domain/ticket_workflow_repository.dart';

/// In-memory tickets (lost when the app restarts - it's a mock).
/// Also the mock [TicketWorkflowRepository], so both share one ticket list.
class MockTicketRepository implements TicketRepository, TicketWorkflowRepository {
  MockTicketRepository(this._devices, {this.onTicketCreated}) {
    _seed();
  }

  final DeviceRepository _devices;

  /// Mock-only hook: the real backend creates the notification itself.
  final void Function(Ticket ticket)? onTicketCreated;
  final List<Ticket> _tickets = [];
  int _counter = 1003;

  // Same ids as MockDeviceRepository.
  static const _dev1 = '22222222-2222-2222-2222-000000000001';
  static const _dev2 = '22222222-2222-2222-2222-000000000002';
  static const _dev3 = '22222222-2222-2222-2222-000000000003';

  /// The mock's demo department user (MockAuthRepository).
  static const _reporter = TicketPerson(
      id: '11111111-1111-1111-1111-111111111111',
      name: 'Dr. Sara Ahmed',
      role: 'department_user');

  /// The mock technician (MockAuthRepository `tech@imedora.local`).
  static TicketAssignee _technician(DateTime at) => TicketAssignee(
      id: '11111111-1111-1111-1111-111111111112',
      name: 'Omar Hassan',
      role: 'technician',
      assignedAt: at);

  /// The mock hospital (MockAuthRepository).
  static const hospitalId = '33333333-3333-3333-3333-000000000001';

  /// Tickets that have a maintenance record (needed to resolve).
  final Set<String> _worked = {'ticket-1001'};

  /// The signed-in user (reporter of new tickets, actor of workflow
  /// actions), when the app wires it. `role` is the backend role name.
  TicketPerson Function() currentReporter = () => _reporter;

  void _seed() {
    final now = DateTime.now();
    DateTime ago(int days) => now.subtract(Duration(days: days));

    _tickets.addAll([
      Ticket(
        id: 'ticket-1001',
        number: 'TKT-1001',
        deviceId: _dev1,
        deviceName: 'Philips Ventilator',
        deviceCode: 'DEV-001',
        category: ProblemCategory.abnormalReading,
        description: 'Abnormal pressure reading on the display.',
        priority: TicketPriority.high,
        status: TicketStatus.resolved,
        createdAt: ago(10),
        resolvedAt: ago(9),
        reportedBy: _reporter,
        hospitalId: hospitalId,
        assignees: [_technician(ago(10))],
        updates: [
          TicketUpdate(
              status: TicketStatus.open,
              message: 'Ticket created.',
              at: ago(10)),
          TicketUpdate(
              status: TicketStatus.assigned,
              message: 'Assigned to a biomedical technician.',
              at: ago(10)),
          TicketUpdate(
              status: TicketStatus.inProgress,
              message: 'Technician started working on the device.',
              at: ago(9)),
          TicketUpdate(
              status: TicketStatus.resolved,
              message: 'Pressure sensor recalibrated and tubing replaced.',
              at: ago(9)),
        ],
      ),
      Ticket(
        id: 'ticket-1002',
        number: 'TKT-1002',
        deviceId: _dev2,
        deviceName: 'CT Scanner Unit',
        deviceCode: 'DEV-002',
        category: ProblemCategory.alarm,
        description: 'Alarm sounds repeatedly during startup.',
        priority: TicketPriority.medium,
        status: TicketStatus.inProgress,
        createdAt: ago(2),
        reportedBy: _reporter,
        hospitalId: hospitalId,
        assignees: [_technician(ago(2))],
        updates: [
          TicketUpdate(
              status: TicketStatus.open,
              message: 'Ticket created.',
              at: ago(2)),
          TicketUpdate(
              status: TicketStatus.assigned,
              message: 'Assigned to a biomedical technician.',
              at: ago(2)),
          TicketUpdate(
              status: TicketStatus.inProgress,
              message: 'Technician is inspecting the device.',
              at: ago(1)),
        ],
      ),
      Ticket(
        id: 'ticket-1003',
        number: 'TKT-1003',
        deviceId: _dev3,
        deviceName: 'Dialysis Machine',
        deviceCode: 'DEV-003',
        category: ProblemCategory.notWorking,
        description: 'Machine will not power on after cleaning.',
        priority: TicketPriority.critical,
        status: TicketStatus.waitingForParts,
        createdAt: ago(1),
        reportedBy: _reporter,
        hospitalId: hospitalId,
        assignees: [_technician(ago(1))],
        updates: [
          TicketUpdate(
              status: TicketStatus.open,
              message: 'Ticket created.',
              at: ago(1)),
          TicketUpdate(
              status: TicketStatus.waitingForParts,
              message: 'Waiting for a replacement power supply.',
              at: now.subtract(const Duration(hours: 5))),
        ],
      ),
    ]);
  }

  @override
  Future<Ticket> createTicket(NewTicketRequest request) async {
    await Future<void>.delayed(const Duration(milliseconds: 600));
    // Throws NotFoundFailure for an unknown device, like the backend would.
    final device = await _devices.getById(request.deviceId);

    final now = DateTime.now();
    _counter++;
    final id = 'ticket-$_counter';

    final ticket = Ticket(
      id: id,
      number: 'TKT-$_counter',
      deviceId: device.id,
      deviceName: device.name,
      deviceCode: device.deviceCode,
      category: request.category,
      description: request.description.trim(),
      priority: request.priority ?? TicketPriority.medium,
      status: TicketStatus.open,
      createdAt: now,
      reportedBy: currentReporter(),
      hospitalId: hospitalId,
      updates: [
        TicketUpdate(
          status: TicketStatus.open,
          message: 'Ticket created. The biomedical team has been notified.',
          at: now,
        ),
      ],
      attachments: [
        for (var i = 0; i < request.attachmentPaths.length; i++)
          TicketAttachment(
            id: '$id-att-$i',
            fileName: request.attachmentPaths[i].split(RegExp(r'[\\/]')).last,
            fileUrl: request.attachmentPaths[i],
          ),
      ],
    );
    _tickets.insert(0, ticket);
    onTicketCreated?.call(ticket);
    return ticket;
  }

  @override
  Future<List<Ticket>> getMyTickets() async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final sorted = [..._tickets]
      ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return List.unmodifiable(sorted);
  }

  @override
  Future<List<Ticket>> getTicketsForDevice(String deviceId) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final list = _tickets.where((t) => t.deviceId == deviceId).toList()
      ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return List.unmodifiable(list);
  }

  @override
  Future<Ticket> getTicketById(String id) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    return _find(id);
  }

  @override
  Future<TicketAttachment> uploadTicketPhoto(
      String ticketId, String filePath) async {
    await Future<void>.delayed(const Duration(milliseconds: 500));
    final t = _find(ticketId);
    if (t.attachments.length >= 3) {
      throw const ConflictFailure('A ticket can have at most 3 photos.',
          code: 'attachment_limit_reached');
    }
    final a = TicketAttachment(
      id: '${t.id}-att-${t.attachments.length}-${_counter++}',
      fileName: filePath.split(RegExp(r'[\\/]')).last,
      fileUrl: filePath,
      createdAt: DateTime.now(),
    );
    _replace(_copy(t, attachments: [...t.attachments, a]));
    return a;
  }

  @override
  Future<void> deleteAttachment(String attachmentId) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    for (final t in _tickets) {
      if (t.attachments.any((a) => a.id == attachmentId)) {
        _replace(_copy(t,
            attachments: [
              for (final a in t.attachments)
                if (a.id != attachmentId) a
            ]));
        return;
      }
    }
    throw const NotFoundFailure('Attachment not found.');
  }

  @override
  Future<Ticket> cancelTicket(String id) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final t = _find(id);
    if (t.status != TicketStatus.open) {
      throw const ConflictFailure(
          'This ticket can no longer be cancelled.',
          code: 'invalid_status_transition');
    }
    if (t.assignees.isNotEmpty) {
      throw const ForbiddenFailure(
          'Only an engineer can cancel a ticket that is already assigned.');
    }
    final now = DateTime.now();
    final updated = _copy(t, status: TicketStatus.cancelled, updates: [
      ...t.updates,
      TicketUpdate(
          status: TicketStatus.cancelled,
          message: 'Ticket cancelled by the reporter.',
          at: now,
          kind: 'status_changed'),
    ]);
    _replace(updated);
    return updated;
  }

  // ---- TicketWorkflowRepository (mock of the server rules, §6.1) ----

  bool get _manages {
    final role = currentReporter().role;
    return role == 'admin' || role == 'biomedical_engineer';
  }

  bool _isAssignee(Ticket t, String? userId) =>
      userId != null && t.assignees.any((a) => a.id == userId);

  /// Mock-only: is [userId] an active assignee of the ticket?
  bool isActiveAssignee(String ticketId, String? userId) =>
      _isAssignee(_find(ticketId), userId);

  /// Mock-only hook for MockMaintenanceRepository: work was recorded on the
  /// ticket, so it may now be resolved.
  void recordWorkOn(String ticketId, {required String by}) {
    final t = _find(ticketId);
    _worked.add(ticketId);
    _replace(_copy(t, updates: [
      ...t.updates,
      TicketUpdate(
          status: t.status,
          message: 'Maintenance work recorded.',
          at: DateTime.now(),
          kind: 'work_performed',
          actor: by),
    ]));
  }

  PagedResult<Ticket> _page(Iterable<Ticket> list, int page, int pageSize) {
    final sorted = list.toList()
      ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
    final start = ((page - 1) * pageSize).clamp(0, sorted.length);
    final end = (start + pageSize).clamp(0, sorted.length);
    return PagedResult(
      items: List.unmodifiable(sorted.sublist(start, end)),
      total: sorted.length,
      page: page,
      pageSize: pageSize,
    );
  }

  @override
  Future<PagedResult<Ticket>> getQueue({int page = 1, int pageSize = 20}) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    return _page(
        _tickets.where((t) =>
            t.status == TicketStatus.open || t.status == TicketStatus.assigned),
        page,
        pageSize);
  }

  @override
  Future<PagedResult<Ticket>> getAssignedToMe(
      {int page = 1, int pageSize = 20}) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = currentReporter().id;
    return _page(
        _tickets.where((t) =>
            _isAssignee(t, me) &&
            t.status != TicketStatus.closed &&
            t.status != TicketStatus.cancelled),
        page,
        pageSize);
  }

  @override
  Future<Ticket> assign(String ticketId, String userId) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = currentReporter();
    final t = _find(ticketId);
    if (!_manages && userId != me.id) {
      throw const ForbiddenFailure('Technicians can only take a ticket themselves.');
    }
    if (t.status != TicketStatus.open && t.status != TicketStatus.assigned) {
      if (!_manages) {
        throw const ForbiddenFailure('This ticket can no longer be taken.');
      }
      if (t.status == TicketStatus.resolved ||
          t.status == TicketStatus.closed ||
          t.status == TicketStatus.cancelled) {
        throw const ConflictFailure('Assignments cannot change on this ticket.');
      }
    }
    if (_isAssignee(t, userId)) {
      throw const ConflictFailure('This person is already assigned.',
          code: 'conflict');
    }
    final now = DateTime.now();
    final isMe = userId == me.id;
    final updated = _copy(t,
        status: t.status == TicketStatus.open ? TicketStatus.assigned : null,
        assignees: [
          ...t.assignees,
          TicketAssignee(
              id: userId,
              name: isMe ? me.name : _staffMember(userId).fullName,
              role: isMe ? me.role : _staffMember(userId).role,
              assignedAt: now),
        ],
        updates: [
          ...t.updates,
          TicketUpdate(
              status: t.status == TicketStatus.open
                  ? TicketStatus.assigned
                  : t.status,
              message:
                  'Assigned to ${isMe ? me.name : _staffMember(userId).fullName}.',
              at: now,
              kind: 'assigned',
              actor: me.name),
        ]);
    _replace(updated);
    return updated;
  }

  @override
  Future<Ticket> unassign(String ticketId, String userId) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = currentReporter();
    final t = _find(ticketId);
    if (!_manages && userId != me.id) {
      throw const ForbiddenFailure('You can only leave a ticket yourself.');
    }
    if (t.status == TicketStatus.resolved ||
        t.status == TicketStatus.closed ||
        t.status == TicketStatus.cancelled) {
      throw const ConflictFailure('Assignments cannot change on this ticket.');
    }
    if (!_isAssignee(t, userId)) {
      throw const NotFoundFailure('This person is not assigned to the ticket.');
    }
    final left = [for (final a in t.assignees) if (a.id != userId) a];
    final working = t.status == TicketStatus.inProgress ||
        t.status == TicketStatus.waitingForParts;
    if (left.isEmpty && working) {
      throw const ConflictFailure(
          'A ticket in progress must keep at least one assignee.');
    }
    final status = left.isEmpty ? TicketStatus.open : t.status;
    final updated = _copy(t, status: status, assignees: left, updates: [
      ...t.updates,
      TicketUpdate(
          status: status,
          message: userId == me.id
              ? '${me.name} left the ticket.'
              : '${_staffMember(userId).fullName} was unassigned.',
          at: DateTime.now(),
          kind: 'unassigned',
          actor: me.name),
    ]);
    _replace(updated);
    return updated;
  }

  static const _allowed = <TicketStatus, Set<TicketStatus>>{
    TicketStatus.open: {TicketStatus.cancelled},
    TicketStatus.assigned: {TicketStatus.inProgress, TicketStatus.cancelled},
    TicketStatus.inProgress: {
      TicketStatus.waitingForParts,
      TicketStatus.resolved,
      TicketStatus.cancelled,
    },
    TicketStatus.waitingForParts: {
      TicketStatus.inProgress,
      TicketStatus.resolved,
      TicketStatus.cancelled,
    },
    TicketStatus.resolved: {TicketStatus.closed, TicketStatus.inProgress},
  };

  @override
  Future<Ticket> changeStatus(String ticketId, TicketStatus status) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = currentReporter();
    final t = _find(ticketId);
    // Same order of checks as the backend: transition, permission, record.
    if (!(_allowed[t.status]?.contains(status) ?? false)) {
      throw ConflictFailure(
          'A ${t.status.label} ticket cannot become ${status.label}.',
          code: 'invalid_status_transition');
    }
    final assignee = _isAssignee(t, me.id);
    final reporterCancel = status == TicketStatus.cancelled &&
        t.canBeCancelledByReporter(me.id);
    final permitted = switch (status) {
      TicketStatus.cancelled => _manages || reporterCancel,
      TicketStatus.closed => _manages,
      TicketStatus.inProgress when t.status == TicketStatus.resolved =>
        _manages,
      _ => _manages || assignee,
    };
    if (!permitted) {
      throw const ForbiddenFailure('You are not allowed to make this change.');
    }
    if (status == TicketStatus.resolved && !_worked.contains(t.id)) {
      throw const ConflictFailure(
          'Record the maintenance work before resolving the ticket.',
          code: 'maintenance_record_required');
    }
    if (t.status == TicketStatus.resolved &&
        status == TicketStatus.inProgress &&
        t.assignees.isEmpty) {
      throw const ConflictFailure(
          'Assign someone before reopening the ticket.');
    }
    final now = DateTime.now();
    final updated = _copy(t,
        status: status,
        resolvedAt: status == TicketStatus.resolved ? now : null,
        updates: [
          ...t.updates,
          TicketUpdate(
              status: status,
              message: 'Status changed to ${status.label}.',
              at: now,
              kind: 'status_changed',
              actor: me.name),
        ]);
    _replace(updated);
    return updated;
  }

  // ---- Engineers and administrators (§5.4) ----

  /// Same people as MockAuthRepository, plus a second technician so the
  /// staff picker has a choice.
  static const _staff = [
    StaffMember(
        id: '11111111-1111-1111-1111-111111111112',
        fullName: 'Omar Hassan',
        email: 'tech@imedora.local',
        role: 'technician',
        hospitalId: hospitalId,
        hospitalName: 'Cairo General Hospital',
        openAssignments: 0),
    StaffMember(
        id: '11111111-1111-1111-1111-111111111115',
        fullName: 'Karim Nabil',
        email: 'karim@imedora.local',
        role: 'technician',
        hospitalId: hospitalId,
        hospitalName: 'Cairo General Hospital',
        openAssignments: 0),
    StaffMember(
        id: '11111111-1111-1111-1111-111111111113',
        fullName: 'Eng. Mona Adel',
        email: 'engineer@imedora.local',
        role: 'biomedical_engineer',
        hospitalId: hospitalId,
        hospitalName: 'Cairo General Hospital',
        openAssignments: 0),
  ];

  StaffMember _staffMember(String id) => _staff.firstWhere((s) => s.id == id,
      orElse: () => throw const NotFoundFailure('This staff member was not found.'));

  int _openAssignments(String userId) => _tickets
      .where((t) =>
          _isAssignee(t, userId) &&
          t.status != TicketStatus.resolved &&
          t.status != TicketStatus.closed &&
          t.status != TicketStatus.cancelled)
      .length;

  @override
  Future<PagedResult<Ticket>> getTriage({
    List<TicketStatus> statuses = const [],
    List<TicketPriority> priorities = const [],
    String? query,
    int page = 1,
    int pageSize = 20,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final q = query?.trim().toLowerCase() ?? '';
    return _page(
        _tickets.where((t) =>
            !t.isDeleted &&
            (statuses.isEmpty || statuses.contains(t.status)) &&
            (priorities.isEmpty || priorities.contains(t.priority)) &&
            (q.isEmpty ||
                t.description.toLowerCase().contains(q) ||
                t.deviceName.toLowerCase().contains(q) ||
                t.deviceCode.toLowerCase().contains(q))),
        page,
        pageSize);
  }

  @override
  Future<PagedResult<StaffMember>> getStaff({
    String? hospitalId,
    String? query,
    bool byWorkload = true,
    int page = 1,
    int pageSize = 20,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    if (!_manages) {
      throw const ForbiddenFailure(
          'Only engineers and administrators can see the staff list.');
    }
    final q = query?.trim().toLowerCase() ?? '';
    final list = [
      for (final s in _staff)
        if ((hospitalId == null || s.hospitalId == hospitalId) &&
            (q.isEmpty ||
                s.fullName.toLowerCase().contains(q) ||
                s.email.toLowerCase().contains(q)))
          StaffMember(
              id: s.id,
              fullName: s.fullName,
              email: s.email,
              role: s.role,
              hospitalId: s.hospitalId,
              hospitalName: s.hospitalName,
              openAssignments: _openAssignments(s.id)),
    ]..sort((a, b) => byWorkload && a.openAssignments != b.openAssignments
        ? a.openAssignments.compareTo(b.openAssignments)
        : a.fullName.compareTo(b.fullName));
    final start = ((page - 1) * pageSize).clamp(0, list.length);
    final end = (start + pageSize).clamp(0, list.length);
    return PagedResult(
        items: List.unmodifiable(list.sublist(start, end)),
        total: list.length,
        page: page,
        pageSize: pageSize);
  }

  @override
  Future<Ticket> changePriority(String ticketId, TicketPriority priority) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = currentReporter();
    final t = _find(ticketId);
    if (!_manages) {
      throw const ForbiddenFailure(
          'Only engineers and administrators can change the priority.');
    }
    if (t.status == TicketStatus.closed || t.status == TicketStatus.cancelled) {
      throw const ConflictFailure(
          'The priority of a closed or cancelled ticket cannot change.');
    }
    final updated = _copy(t, priority: priority, updates: [
      ...t.updates,
      TicketUpdate(
          status: t.status,
          message: 'Priority changed to ${priority.label}.',
          at: DateTime.now(),
          kind: 'priority_changed',
          actor: me.name),
    ]);
    _replace(updated);
    return updated;
  }

  Ticket _find(String id) {
    for (final t in _tickets) {
      if (t.id == id) return t;
    }
    throw const NotFoundFailure('Ticket not found.');
  }

  void _replace(Ticket t) {
    final i = _tickets.indexWhere((x) => x.id == t.id);
    if (i != -1) _tickets[i] = t;
  }

  static Ticket _copy(
    Ticket t, {
    TicketStatus? status,
    List<TicketUpdate>? updates,
    List<TicketAttachment>? attachments,
    List<TicketAssignee>? assignees,
    DateTime? resolvedAt,
    TicketPriority? priority,
  }) =>
      Ticket(
        id: t.id,
        number: t.number,
        deviceId: t.deviceId,
        deviceName: t.deviceName,
        deviceCode: t.deviceCode,
        category: t.category,
        description: t.description,
        priority: priority ?? t.priority,
        status: status ?? t.status,
        createdAt: t.createdAt,
        resolvedAt: resolvedAt ?? t.resolvedAt,
        updates: updates ?? t.updates,
        attachments: attachments ?? t.attachments,
        reportedBy: t.reportedBy,
        assignees: assignees ?? t.assignees,
        hospitalId: t.hospitalId,
        deviceDepartmentName: t.deviceDepartmentName,
        updatedAt: DateTime.now(),
        isDeleted: t.isDeleted,
      );
}
