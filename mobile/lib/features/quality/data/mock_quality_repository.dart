import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../devices/domain/device.dart';
import '../../maintenance/domain/maintenance.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/quality.dart';

/// Demo QA checks and risk assessments.
class MockQualityRepository implements QualityRepository {
  MockQualityRepository() {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    _qa.addAll([
      QaRecord(
        id: 'qa-1',
        device: _ventilator,
        recordType: QaRecordType.calibration,
        status: QaStatus.pass,
        performedAt: now.subtract(const Duration(days: 170)),
        nextDueDate: today.add(const Duration(days: 10)),
        performedBy: _engineer,
        findings: 'Within tolerance.',
      ),
      QaRecord(
        id: 'qa-2',
        device: _ct,
        recordType: QaRecordType.inspection,
        status: QaStatus.pass,
        performedAt: now.subtract(const Duration(days: 370)),
        nextDueDate: today.subtract(const Duration(days: 5)),
        performedBy: _engineer,
      ),
    ]);
    _risk.add(RiskAssessment(
      id: 'risk-1',
      device: _ventilator,
      riskLevel: RiskLevel.high,
      assessedAt: now.subtract(const Duration(days: 30)),
      assessedBy: _engineer,
      notes: 'Life support device.',
    ));
  }

  static const _ventilator = WorkDevice(
      id: '22222222-2222-2222-2222-000000000001',
      deviceCode: 'DEV-001',
      name: 'Philips Ventilator',
      departmentName: 'ICU');
  static const _ct = WorkDevice(
      id: '22222222-2222-2222-2222-000000000002',
      deviceCode: 'DEV-002',
      name: 'CT Scanner Unit',
      departmentName: 'Radiology');
  static const _engineer = TicketPerson(
      id: '11111111-1111-1111-1111-111111111113',
      name: 'Eng. Mona Adel',
      role: 'biomedical_engineer');

  final List<QaRecord> _qa = [];
  final List<RiskAssessment> _risk = [];
  int _counter = 1;

  /// The signed-in user, when the app wires it (demo mode). `role` is the
  /// backend role name; writes need an engineer or administrator.
  TicketPerson Function() currentUser = () => _engineer;

  /// Mock-only: device names for new records (MockDeviceRepository ids).
  static const _knownDevices = [
    _ventilator,
    _ct,
    WorkDevice(
        id: '22222222-2222-2222-2222-000000000003',
        deviceCode: 'DEV-003',
        name: 'Dialysis Machine',
        departmentName: 'Dialysis'),
  ];

  TicketPerson _writer() {
    final me = currentUser();
    if (me.role != 'admin' && me.role != 'biomedical_engineer') {
      throw const ForbiddenFailure(
          'Only biomedical engineers and administrators can do this.');
    }
    return me;
  }

  WorkDevice _device(String id) => _knownDevices.firstWhere((d) => d.id == id,
      orElse: () => throw const NotFoundFailure('Device not found.'));

  static DateTime _day(DateTime d) => DateTime(d.year, d.month, d.day);

  void _checkDue(DateTime? due) {
    if (due != null && _day(due).isBefore(_day(DateTime.now()))) {
      throw const ValidationFailure(
          'The next due date must be on or after the date of the check.',
          details: [
            {'field': 'body.next_due_date', 'message': 'Not before today.'}
          ]);
    }
  }

  @override
  Future<QaRecord> createQa(NewQaRecord r) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = _writer();
    _checkDue(r.nextDueDate);
    final created = QaRecord(
      id: 'qa-new-${_counter++}',
      device: _device(r.deviceId),
      recordType: r.recordType,
      status: r.status,
      findings: r.findings?.trim().isEmpty ?? true ? null : r.findings!.trim(),
      performedAt: DateTime.now(),
      nextDueDate: r.nextDueDate == null ? null : _day(r.nextDueDate!),
      performedBy: me,
    );
    _qa.insert(0, created);
    return created;
  }

  @override
  Future<QaRecord> recordQaResult(
    String recordId, {
    QaStatus? status,
    String? findings,
    DateTime? nextDueDate,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final i = _qa.indexWhere((r) => r.id == recordId);
    if (i == -1) throw const NotFoundFailure('QA record not found.');
    _writer();
    final r = _qa[i];
    if (status != null &&
        status != r.status &&
        (r.status != QaStatus.pending || status == QaStatus.pending)) {
      throw const ConflictFailure('A final QA result cannot change.',
          code: 'invalid_qa_status_transition');
    }
    _checkDue(nextDueDate);
    final f = findings?.trim();
    final updated = QaRecord(
      id: r.id,
      device: r.device,
      recordType: r.recordType,
      status: status ?? r.status,
      findings: f == null || f.isEmpty ? r.findings : f,
      performedAt: r.performedAt,
      nextDueDate: nextDueDate == null ? r.nextDueDate : _day(nextDueDate),
      performedBy: r.performedBy,
    );
    _qa[i] = updated;
    return updated;
  }

  @override
  Future<RiskAssessment> createRisk(String deviceId, RiskLevel level,
      {String? notes}) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final me = _writer();
    final n = notes?.trim();
    final created = RiskAssessment(
      id: 'risk-new-${_counter++}',
      device: _device(deviceId),
      riskLevel: level,
      notes: n == null || n.isEmpty ? null : n,
      assessedAt: DateTime.now(),
      assessedBy: me,
    );
    _risk.insert(0, created);
    return created;
  }

  @override
  Future<RiskAssessment> correctRisk(String assessmentId,
      {RiskLevel? level, String? notes}) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    final i = _risk.indexWhere((r) => r.id == assessmentId);
    if (i == -1) throw const NotFoundFailure('Risk assessment not found.');
    _writer();
    final r = _risk[i];
    final n = notes?.trim();
    final updated = RiskAssessment(
      id: r.id,
      device: r.device,
      riskLevel: level ?? r.riskLevel,
      notes: n == null || n.isEmpty ? r.notes : n,
      assessedAt: r.assessedAt,
      assessedBy: r.assessedBy,
    );
    _risk[i] = updated;
    return updated;
  }

  @override
  Future<PagedResult<QaRecord>> getDueQa({
    int withinDays = 30,
    bool includeOverdue = true,
    int page = 1,
    int pageSize = 20,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final items = <QaRecord>[];
    for (final r in _qa) {
      final due = r.nextDueDate;
      if (due == null) continue;
      final days = due.difference(today).inDays;
      if (days < 0 && !includeOverdue) continue;
      if (days > withinDays) continue;
      items.add(QaRecord(
        id: r.id,
        device: r.device,
        recordType: r.recordType,
        status: r.status,
        performedAt: r.performedAt,
        nextDueDate: due,
        performedBy: r.performedBy,
        findings: r.findings,
        dueStatus: days < 0 ? 'overdue' : 'upcoming',
        daysUntilDue: days,
      ));
    }
    items.sort((a, b) => a.daysUntilDue!.compareTo(b.daysUntilDue!));
    return _page(items, page, pageSize);
  }

  @override
  Future<PagedResult<QaRecord>> getDeviceQaRecords(String deviceId,
      {int page = 1, int pageSize = 20}) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    return _page(
        _qa.where((r) => r.device.id == deviceId).toList(), page, pageSize);
  }

  @override
  Future<PagedResult<RiskAssessment>> getDeviceRiskAssessments(String deviceId,
      {int page = 1, int pageSize = 20}) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    return _page(
        _risk.where((r) => r.device.id == deviceId).toList(), page, pageSize);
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
