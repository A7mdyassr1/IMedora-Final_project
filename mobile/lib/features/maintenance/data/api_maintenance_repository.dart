import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../../../core/network/paged_result.dart';
import '../../tickets/data/api_ticket_repository.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/maintenance.dart';
import '../domain/maintenance_repository.dart';

/// Maintenance through the backend (approved prompt §5.3).
class ApiMaintenanceRepository implements MaintenanceRepository {
  ApiMaintenanceRepository(this._api);

  final ApiClient _api;

  @override
  Future<List<MaintenanceType>> getTypes() async {
    final json = await _api.get('/maintenance-types') as List<dynamic>;
    return [for (final t in json) typeFromJson(t as Map<String, dynamic>)];
  }

  @override
  Future<MaintenanceRecord> createRecord(NewMaintenanceRecord r) async {
    final json = await _api.post('/maintenance-records', body: {
      'device_id': r.deviceId,
      'maintenance_type_id': r.maintenanceTypeId,
      'description': r.description.trim(),
      if (r.performedAt != null)
        'performed_at': r.performedAt!.toUtc().toIso8601String(),
      if (r.ticketId != null) 'ticket_id': r.ticketId,
      if (r.scheduleId != null) 'schedule_id': r.scheduleId,
      if (r.parts.isNotEmpty)
        'parts': [
          for (final p in r.parts)
            {'part_id': p.partId, 'quantity': p.quantity},
        ],
    }) as Map<String, dynamic>;
    return recordFromJson(json);
  }

  @override
  Future<MaintenanceRecord> getRecord(String id) async =>
      recordFromJson(await _api.get(_record(id)) as Map<String, dynamic>);

  @override
  Future<PagedResult<MaintenanceRecord>> listRecords({
    String? deviceId,
    String? ticketId,
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get('/maintenance-records', query: {
      'device_id': deviceId,
      'ticket_id': ticketId,
      'sort': 'performed_at',
      'order': 'desc',
      'page': page,
      'page_size': pageSize,
    }) as Map<String, dynamic>;
    return PagedResult.fromJson(json, recordFromJson);
  }

  @override
  Future<MaintenanceRecord> correctRecord(
    String recordId, {
    String? description,
    DateTime? performedAt,
  }) async {
    final json = await _api.patch(_record(recordId), body: {
      if (description != null) 'description': description.trim(),
      if (performedAt != null)
        'performed_at': performedAt.toUtc().toIso8601String(),
    });
    return recordFromJson(json as Map<String, dynamic>);
  }

  @override
  Future<MaintenanceRecord> changePartQuantity(
      String recordId, String partId, int quantity) async {
    final json = await _api.patch(
        '${_record(recordId)}/parts/${Uri.encodeComponent(partId)}',
        body: {'quantity': quantity});
    return recordFromJson(json as Map<String, dynamic>);
  }

  @override
  Future<MaintenanceRecord> removePart(String recordId, String partId) async {
    final json = await _api
        .delete('${_record(recordId)}/parts/${Uri.encodeComponent(partId)}');
    return recordFromJson(json as Map<String, dynamic>);
  }

  @override
  Future<MaintenanceRecord> addPart(String recordId, PartUse part) async {
    final json = await _api.post('${_record(recordId)}/parts',
        body: {'part_id': part.partId, 'quantity': part.quantity});
    return recordFromJson(json as Map<String, dynamic>);
  }

  @override
  Future<List<TicketAttachment>> getRecordDocuments(String recordId) async {
    final json = await _api.get('${_record(recordId)}/attachments') as List;
    return [
      for (final a in json) attachmentFromJson(a as Map<String, dynamic>, _api)
    ];
  }

  @override
  Future<TicketAttachment> uploadRecordDocument(
      String recordId, String filePath) async {
    final json = await _api.upload('${_record(recordId)}/attachments',
        filePath: filePath);
    return attachmentFromJson(json as Map<String, dynamic>, _api);
  }

  @override
  Future<PagedResult<MaintenanceSchedule>> getDueSchedules({
    bool overdueOnly = false,
    DateTime? dueBefore,
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get('/maintenance-schedules', query: {
      if (overdueOnly) 'overdue': true,
      if (dueBefore != null) 'due_before': formatApiDate(dueBefore),
      'page': page,
      'page_size': pageSize,
    }) as Map<String, dynamic>;
    return PagedResult.fromJson(json, scheduleFromJson);
  }

  @override
  Future<PagedResult<MaintenanceSchedule>> getDeviceSchedules(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get(
      '/devices/${Uri.encodeComponent(deviceId)}/maintenance-schedules',
      query: {'page': page, 'page_size': pageSize},
    ) as Map<String, dynamic>;
    return PagedResult.fromJson(json, scheduleFromJson);
  }

  String _record(String id) =>
      '/maintenance-records/${Uri.encodeComponent(id)}';
}

MaintenanceType typeFromJson(Map<String, dynamic> j) =>
    MaintenanceType(id: j['id'] as String, name: j['name'] as String? ?? '');

PartRef partRefFromJson(Map<String, dynamic> j) => PartRef(
      id: j['id'] as String,
      name: j['name'] as String? ?? '',
      partNumber: j['part_number'] as String? ?? '',
      unit: j['unit'] as String? ?? '',
    );

WorkDevice workDeviceFromJson(Map<String, dynamic>? j) => WorkDevice(
      id: j?['id'] as String? ?? '',
      deviceCode: j?['device_code'] as String? ?? '',
      name: j?['name'] as String? ?? '',
      departmentName: j?['department_name'] as String? ?? '',
      isArchived: j?['is_archived'] as bool? ?? false,
    );

TicketPerson personFromJson(Object? j) {
  final m = j is Map<String, dynamic> ? j : const <String, dynamic>{};
  return TicketPerson(
    id: m['id'] as String?,
    name: m['name'] as String? ?? '',
    role: m['role'] as String? ?? '',
  );
}

MaintenanceRecord recordFromJson(Map<String, dynamic> j) => MaintenanceRecord(
      id: j['id'] as String,
      device: workDeviceFromJson(j['device'] as Map<String, dynamic>?),
      hospitalId: j['hospital_id'] as String?,
      type: typeFromJson(j['maintenance_type'] as Map<String, dynamic>),
      ticketId: j['ticket_id'] as String?,
      ticketNumber: j['ticket_number'] as String?,
      scheduleId: j['schedule_id'] as String?,
      performedBy: personFromJson(j['performed_by']),
      description: j['description'] as String? ?? '',
      performedAt: parseDateTime(j['performed_at']) ?? DateTime.now(),
      parts: [
        for (final p in j['parts'] as List<dynamic>? ?? const [])
          UsedPart(
            id: (p as Map<String, dynamic>)['id'] as String,
            part: partRefFromJson(p['part'] as Map<String, dynamic>),
            quantity: (p['quantity'] as num).toInt(),
          ),
      ],
    );

MaintenanceSchedule scheduleFromJson(Map<String, dynamic> j) =>
    MaintenanceSchedule(
      id: j['id'] as String,
      device: workDeviceFromJson(j['device'] as Map<String, dynamic>?),
      hospitalId: j['hospital_id'] as String?,
      type: typeFromJson(j['maintenance_type'] as Map<String, dynamic>),
      frequencyDays: (j['frequency_days'] as num?)?.toInt() ?? 0,
      nextDueDate: parseDate(j['next_due_date']) ?? DateTime.now(),
      lastPerformedDate: parseDate(j['last_performed_date']),
      isActive: j['is_active'] as bool? ?? true,
      isOverdue: j['is_overdue'] as bool? ?? false,
    );
