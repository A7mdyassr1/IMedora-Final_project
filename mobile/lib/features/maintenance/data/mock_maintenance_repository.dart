import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../devices/domain/device_repository.dart';
import '../../inventory/data/mock_inventory_repository.dart';
import '../../tickets/data/mock_ticket_repository.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/maintenance.dart';
import '../domain/maintenance_repository.dart';

/// Demo maintenance data, sharing tickets and stock with the other mocks.
class MockMaintenanceRepository implements MaintenanceRepository {
  MockMaintenanceRepository(this._devices, this._tickets, this._inventory) {
    final now = DateTime.now();
    DateTime day(int offset) =>
        DateTime(now.year, now.month, now.day).add(Duration(days: offset));
    _schedules.addAll([
      MaintenanceSchedule(
        id: 'sched-1',
        device: const WorkDevice(
            id: _dev1, deviceCode: 'DEV-001', name: 'Philips Ventilator',
            departmentName: 'ICU'),
        type: preventive,
        frequencyDays: 90,
        nextDueDate: day(-3),
        lastPerformedDate: day(-93),
        isOverdue: true,
      ),
      MaintenanceSchedule(
        id: 'sched-2',
        device: const WorkDevice(
            id: _dev2, deviceCode: 'DEV-002', name: 'CT Scanner Unit',
            departmentName: 'Radiology'),
        type: preventive,
        frequencyDays: 180,
        nextDueDate: day(12),
      ),
    ]);
    _records.add(MaintenanceRecord(
      id: 'rec-1',
      device: const WorkDevice(
          id: _dev1, deviceCode: 'DEV-001', name: 'Philips Ventilator',
          departmentName: 'ICU'),
      type: corrective,
      ticketId: 'ticket-1001',
      ticketNumber: 'TKT-1001',
      performedBy: const TicketPerson(
          id: '11111111-1111-1111-1111-111111111112',
          name: 'Omar Hassan',
          role: 'technician'),
      description: 'Pressure sensor recalibrated and tubing replaced.',
      performedAt: now.subtract(const Duration(days: 9)),
      parts: const [
        UsedPart(
            id: 'rec-1-part-3',
            part: PartRef(
                id: 'part-3', name: 'Patient tubing set',
                partNumber: 'PN-TUB-200', unit: 'set'),
            quantity: 1),
      ],
    ));
  }

  static const _dev1 = '22222222-2222-2222-2222-000000000001';
  static const _dev2 = '22222222-2222-2222-2222-000000000002';
  static const preventive = MaintenanceType(id: 'type-1', name: 'preventive');
  static const corrective = MaintenanceType(id: 'type-2', name: 'corrective');

  final DeviceRepository _devices;
  final MockTicketRepository _tickets;
  final MockInventoryRepository _inventory;
  final List<MaintenanceRecord> _records = [];
  final List<MaintenanceSchedule> _schedules = [];
  final Map<String, List<TicketAttachment>> _documents = {};
  int _counter = 1;

  bool get _manages {
    final role = _tickets.currentReporter().role;
    return role == 'admin' || role == 'biomedical_engineer';
  }

  @override
  Future<List<MaintenanceType>> getTypes() async {
    await Future<void>.delayed(const Duration(milliseconds: 200));
    return const [corrective, preventive];
  }

  @override
  Future<MaintenanceRecord> createRecord(NewMaintenanceRecord r) async {
    await Future<void>.delayed(const Duration(milliseconds: 600));
    final me = _tickets.currentReporter();
    final device = await _devices.getById(r.deviceId);
    if (device.isArchived) {
      throw const Failure('This device is archived.', statusCode: 400);
    }
    if (r.performedAt != null && r.performedAt!.isAfter(DateTime.now())) {
      throw const Failure('The work cannot be in the future.', statusCode: 400);
    }
    String? ticketNumber;
    if (r.ticketId != null) {
      final t = await _tickets.getTicketById(r.ticketId!);
      if (t.deviceId != r.deviceId) {
        throw const Failure('This ticket is for another device.',
            statusCode: 400);
      }
      if (t.status == TicketStatus.closed ||
          t.status == TicketStatus.cancelled) {
        throw const ConflictFailure('This ticket is closed.');
      }
      if (!_manages && !_tickets.isActiveAssignee(t.id, me.id)) {
        throw const ForbiddenFailure(
            'Only an assignee can record work on this ticket.');
      }
      ticketNumber = t.number;
    }
    final type = (await getTypes()).firstWhere(
        (t) => t.id == r.maintenanceTypeId,
        orElse: () => throw const Failure('Unknown maintenance type.',
            statusCode: 400));
    final id = 'rec-${++_counter}';
    // One transaction: a stock failure leaves nothing behind.
    final parts = _inventory.take(r.parts, id);
    final record = MaintenanceRecord(
      id: id,
      device: WorkDevice(
          id: device.id,
          deviceCode: device.deviceCode,
          name: device.name,
          departmentName: device.department),
      type: type,
      ticketId: r.ticketId,
      ticketNumber: ticketNumber,
      scheduleId: r.scheduleId,
      performedBy: me,
      description: r.description.trim(),
      performedAt: r.performedAt ?? DateTime.now(),
      parts: parts,
    );
    _records.insert(0, record);
    if (r.ticketId != null) _tickets.recordWorkOn(r.ticketId!, by: me.name);
    if (r.scheduleId != null) _advance(r.scheduleId!, record.performedAt);
    return record;
  }

  void _advance(String scheduleId, DateTime at) {
    final i = _schedules.indexWhere((s) => s.id == scheduleId);
    if (i == -1) return;
    final s = _schedules[i];
    final done = DateTime(at.year, at.month, at.day);
    _schedules[i] = MaintenanceSchedule(
      id: s.id,
      device: s.device,
      type: s.type,
      frequencyDays: s.frequencyDays,
      nextDueDate: done.add(Duration(days: s.frequencyDays)),
      lastPerformedDate: done,
    );
  }

  @override
  Future<MaintenanceRecord> getRecord(String id) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    return _find(id);
  }

  @override
  Future<PagedResult<MaintenanceRecord>> listRecords({
    String? deviceId,
    String? ticketId,
    int page = 1,
    int pageSize = 20,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    final list = _records
        .where((r) =>
            (deviceId == null || r.device.id == deviceId) &&
            (ticketId == null || r.ticketId == ticketId))
        .toList();
    return _page(list, page, pageSize);
  }

  @override
  Future<MaintenanceRecord> addPart(String recordId, PartUse part) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final r = _find(recordId);
    if (!_manages && r.performedBy.id != _tickets.currentReporter().id) {
      throw const ForbiddenFailure('Only the performer can add parts.');
    }
    if (r.parts.any((p) => p.part.id == part.partId)) {
      throw const ConflictFailure('This part is already on the record.');
    }
    final added = _inventory.take([part], r.id);
    final updated = MaintenanceRecord(
      id: r.id,
      device: r.device,
      type: r.type,
      ticketId: r.ticketId,
      ticketNumber: r.ticketNumber,
      scheduleId: r.scheduleId,
      performedBy: r.performedBy,
      description: r.description,
      performedAt: r.performedAt,
      parts: [...r.parts, ...added],
    );
    _records[_records.indexOf(r)] = updated;
    return updated;
  }

  MaintenanceRecord _copy(MaintenanceRecord r,
          {String? description, DateTime? performedAt, List<UsedPart>? parts}) =>
      MaintenanceRecord(
        id: r.id,
        device: r.device,
        hospitalId: r.hospitalId,
        type: r.type,
        ticketId: r.ticketId,
        ticketNumber: r.ticketNumber,
        scheduleId: r.scheduleId,
        performedBy: r.performedBy,
        description: description ?? r.description,
        performedAt: performedAt ?? r.performedAt,
        parts: parts ?? r.parts,
      );

  void _requireManager() {
    if (!_manages) {
      throw const ForbiddenFailure(
          'Only biomedical engineers and administrators can correct '
          'maintenance records.');
    }
  }

  @override
  Future<MaintenanceRecord> correctRecord(
    String recordId, {
    String? description,
    DateTime? performedAt,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final r = _find(recordId);
    _requireManager();
    if (performedAt != null && r.scheduleId != null) {
      throw const ConflictFailure(
          'The work date of a scheduled maintenance record cannot be changed.');
    }
    if (performedAt != null && performedAt.isAfter(DateTime.now())) {
      throw const ValidationFailure('The work date cannot be in the future.',
          details: [
            {'field': 'body.performed_at', 'message': 'Cannot be in the future.'}
          ]);
    }
    final updated = _copy(r,
        description: description?.trim(), performedAt: performedAt);
    _records[_records.indexOf(r)] = updated;
    return updated;
  }

  UsedPart _line(MaintenanceRecord r, String partId) => r.parts.firstWhere(
      (p) => p.part.id == partId,
      orElse: () => throw const NotFoundFailure(
          'This part is not listed on this maintenance record.'));

  @override
  Future<MaintenanceRecord> changePartQuantity(
      String recordId, String partId, int quantity) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final r = _find(recordId);
    _requireManager();
    final line = _line(r, partId);
    if (quantity < 1) {
      throw const ValidationFailure('The quantity must be at least 1.',
          details: [
            {'field': 'body.quantity', 'message': 'At least 1.'}
          ]);
    }
    _inventory.adjust(partId, quantity - line.quantity);
    final updated = _copy(r, parts: [
      for (final p in r.parts)
        p.part.id == partId
            ? UsedPart(id: p.id, part: p.part, quantity: quantity)
            : p,
    ]);
    _records[_records.indexOf(r)] = updated;
    return updated;
  }

  @override
  Future<MaintenanceRecord> removePart(String recordId, String partId) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final r = _find(recordId);
    _requireManager();
    final line = _line(r, partId);
    _inventory.adjust(partId, -line.quantity);
    final updated =
        _copy(r, parts: [for (final p in r.parts) if (p.part.id != partId) p]);
    _records[_records.indexOf(r)] = updated;
    return updated;
  }

  @override
  Future<List<TicketAttachment>> getRecordDocuments(String recordId) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    _find(recordId);
    return List.unmodifiable(_documents[recordId] ?? const []);
  }

  @override
  Future<TicketAttachment> uploadRecordDocument(
      String recordId, String filePath) async {
    await Future<void>.delayed(const Duration(milliseconds: 500));
    _find(recordId);
    final docs = _documents.putIfAbsent(recordId, () => []);
    if (docs.length >= 20) {
      throw const ConflictFailure('A record can have at most 20 documents.',
          code: 'attachment_limit_reached');
    }
    final a = TicketAttachment(
      id: '$recordId-doc-${docs.length}',
      fileName: filePath.split(RegExp(r'[\\/]')).last,
      fileUrl: filePath,
      createdAt: DateTime.now(),
    );
    docs.add(a);
    return a;
  }

  @override
  Future<PagedResult<MaintenanceSchedule>> getDueSchedules({
    bool overdueOnly = false,
    DateTime? dueBefore,
    int page = 1,
    int pageSize = 20,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final list = _schedules
        .where((s) =>
            s.isActive &&
            (!overdueOnly || s.nextDueDate.isBefore(today)) &&
            (dueBefore == null || !s.nextDueDate.isAfter(dueBefore)))
        .map((s) => MaintenanceSchedule(
              id: s.id,
              device: s.device,
              type: s.type,
              frequencyDays: s.frequencyDays,
              nextDueDate: s.nextDueDate,
              lastPerformedDate: s.lastPerformedDate,
              isOverdue: s.nextDueDate.isBefore(today),
            ))
        .toList()
      ..sort((a, b) => a.nextDueDate.compareTo(b.nextDueDate));
    return _page(list, page, pageSize);
  }

  @override
  Future<PagedResult<MaintenanceSchedule>> getDeviceSchedules(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  }) async {
    final all = await getDueSchedules(pageSize: 100);
    return _page(
        all.items.where((s) => s.device.id == deviceId).toList(), page, pageSize);
  }

  MaintenanceRecord _find(String id) {
    for (final r in _records) {
      if (r.id == id) return r;
    }
    throw const NotFoundFailure('Maintenance record not found.');
  }

  static PagedResult<T> _page<T>(List<T> list, int page, int pageSize) {
    final start = ((page - 1) * pageSize).clamp(0, list.length);
    final end = (start + pageSize).clamp(0, list.length);
    return PagedResult(
        items: List.unmodifiable(list.sublist(start, end)),
        total: list.length,
        page: page,
        pageSize: pageSize);
  }
}
