import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../../../core/network/paged_result.dart';
import '../../devices/domain/device.dart';
import '../../maintenance/data/api_maintenance_repository.dart';
import '../domain/quality.dart';

/// QA checks and risk assessments through the backend.
class ApiQualityRepository implements QualityRepository {
  ApiQualityRepository(this._api);

  final ApiClient _api;

  @override
  Future<QaRecord> createQa(NewQaRecord r) async {
    final findings = r.findings?.trim();
    final json = await _api.post('/qa-records', body: {
      'device_id': r.deviceId,
      'record_type': r.recordType.name,
      'status': r.status.name,
      if (findings != null && findings.isNotEmpty) 'findings': findings,
      if (r.nextDueDate != null) 'next_due_date': formatApiDate(r.nextDueDate!),
    }) as Map<String, dynamic>;
    return qaRecordFromJson(json);
  }

  @override
  Future<QaRecord> recordQaResult(
    String recordId, {
    QaStatus? status,
    String? findings,
    DateTime? nextDueDate,
  }) async {
    final f = findings?.trim();
    final json = await _api.patch(
        '/qa-records/${Uri.encodeComponent(recordId)}',
        body: {
          if (status != null) 'status': status.name,
          if (f != null && f.isNotEmpty) 'findings': f,
          if (nextDueDate != null) 'next_due_date': formatApiDate(nextDueDate),
        }) as Map<String, dynamic>;
    return qaRecordFromJson(json);
  }

  @override
  Future<RiskAssessment> createRisk(String deviceId, RiskLevel level,
      {String? notes}) async {
    final n = notes?.trim();
    final json = await _api.post('/risk-assessments', body: {
      'device_id': deviceId,
      'risk_level': level.name,
      if (n != null && n.isNotEmpty) 'notes': n,
    }) as Map<String, dynamic>;
    return riskFromJson(json);
  }

  @override
  Future<RiskAssessment> correctRisk(String assessmentId,
      {RiskLevel? level, String? notes}) async {
    final n = notes?.trim();
    final json = await _api.patch(
        '/risk-assessments/${Uri.encodeComponent(assessmentId)}',
        body: {
          if (level != null) 'risk_level': level.name,
          if (n != null && n.isNotEmpty) 'notes': n,
        }) as Map<String, dynamic>;
    return riskFromJson(json);
  }

  @override
  Future<PagedResult<QaRecord>> getDueQa({
    int withinDays = 30,
    bool includeOverdue = true,
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get('/qa-records/due', query: {
      'within_days': withinDays,
      'include_overdue': includeOverdue,
      'page': page,
      'page_size': pageSize,
    }) as Map<String, dynamic>;
    return PagedResult.fromJson(json, qaRecordFromJson);
  }

  @override
  Future<PagedResult<QaRecord>> getDeviceQaRecords(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get(
      '/devices/${Uri.encodeComponent(deviceId)}/qa-records',
      query: {'page': page, 'page_size': pageSize},
    ) as Map<String, dynamic>;
    return PagedResult.fromJson(json, qaRecordFromJson);
  }

  @override
  Future<PagedResult<RiskAssessment>> getDeviceRiskAssessments(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get(
      '/devices/${Uri.encodeComponent(deviceId)}/risk-assessments',
      query: {'page': page, 'page_size': pageSize},
    ) as Map<String, dynamic>;
    return PagedResult.fromJson(json, riskFromJson);
  }
}

T _byName<T extends Enum>(List<T> values, Object? name, T fallback) {
  for (final v in values) {
    if (v.name == name) return v;
  }
  return fallback;
}

QaRecord qaRecordFromJson(Map<String, dynamic> j) => QaRecord(
      id: j['id'] as String,
      device: workDeviceFromJson(j['device'] as Map<String, dynamic>?),
      recordType: _byName(
          QaRecordType.values, j['record_type'], QaRecordType.inspection),
      status: _byName(QaStatus.values, j['status'], QaStatus.pending),
      findings: j['findings'] as String?,
      performedAt: parseDateTime(j['performed_at']) ?? DateTime.now(),
      nextDueDate: parseDate(j['next_due_date']),
      performedBy: personFromJson(j['performed_by']),
      dueStatus: j['due_status'] as String?,
      daysUntilDue: (j['days_until_due'] as num?)?.toInt(),
    );

RiskAssessment riskFromJson(Map<String, dynamic> j) => RiskAssessment(
      id: j['id'] as String,
      device: workDeviceFromJson(j['device'] as Map<String, dynamic>?),
      riskLevel: _byName(RiskLevel.values, j['risk_level'], RiskLevel.low),
      notes: j['notes'] as String?,
      assessedAt: parseDateTime(j['assessed_at']) ?? DateTime.now(),
      assessedBy: personFromJson(j['assessed_by']),
    );
