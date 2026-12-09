import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../../../core/network/paged_result.dart';
import '../../../core/utils/date_format.dart';
import '../../tickets/data/api_ticket_repository.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/device.dart';
import '../domain/device_history.dart';
import '../domain/device_repository.dart';

/// Devices through the IMedora backend (docs/api/mobile-contract.md §3, §4.2).
class ApiDeviceRepository implements DeviceRepository {
  ApiDeviceRepository(this._api);

  final ApiClient _api;

  @override
  Future<Device> getByQrIdentifier(String qrIdentifier) async {
    final qr = Uri.encodeComponent(qrIdentifier.trim());
    final json = await _api.get('/devices/qr/$qr') as Map<String, dynamic>;
    return deviceFromJson(json);
  }

  @override
  Future<Device> getById(String id) async {
    final json = await _api.get('/devices/${Uri.encodeComponent(id)}')
        as Map<String, dynamic>;
    return deviceFromJson(json);
  }

  @override
  Future<List<Device>> listDevices() async =>
      (await searchDevices(pageSize: 100)).items;

  @override
  Future<PagedResult<Device>> searchDevices({
    String? query,
    int page = 1,
    int pageSize = 20,
  }) async {
    final q = query?.trim();
    final json = await _api.get('/devices', query: {
      'q': (q == null || q.isEmpty) ? null : q,
      'page': page,
      'page_size': pageSize,
    }) as Map<String, dynamic>;
    return PagedResult.fromJson(json, deviceFromJson);
  }

  @override
  Future<Device> updateStatus(String deviceId, DeviceStatus status) async {
    final json = await _api.patch('/devices/${Uri.encodeComponent(deviceId)}',
        body: {'status': deviceStatusToApi(status)}) as Map<String, dynamic>;
    return deviceFromJson(json);
  }

  @override
  Future<TicketAttachment> uploadDeviceDocument(
      String deviceId, String filePath) async {
    final json = await _api.upload(
        '/devices/${Uri.encodeComponent(deviceId)}/attachments',
        filePath: filePath) as Map<String, dynamic>;
    return attachmentFromJson(json, _api);
  }

  @override
  Future<void> deleteDeviceDocument(String attachmentId) async {
    await _api.delete('/attachments/${Uri.encodeComponent(attachmentId)}');
  }

  @override
  Future<List<TicketAttachment>> getDeviceDocuments(String deviceId) async {
    final json = await _api.get(
            '/devices/${Uri.encodeComponent(deviceId)}/attachments')
        as List<dynamic>;
    return [
      for (final a in json) attachmentFromJson(a as Map<String, dynamic>, _api)
    ];
  }

  @override
  Future<PagedResult<DeviceHistoryEntry>> getDeviceHistory(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  }) async {
    final json = await _api.get(
      '/devices/${Uri.encodeComponent(deviceId)}/history',
      query: {'page': page, 'page_size': pageSize},
    ) as Map<String, dynamic>;
    return PagedResult.fromJson(json, historyEntryFromJson);
  }
}

/// `DeviceResponse`, or `DeviceSummaryResponse` (`"access": "limited"`).
Device deviceFromJson(Map<String, dynamic> j) => Device(
      id: j['id'] as String,
      deviceCode: j['device_code'] as String? ?? '',
      name: j['name'] as String? ?? '',
      qrIdentifier: j['qr_identifier'] as String? ?? '',
      manufacturer: j['manufacturer_name'] as String? ?? '',
      model: j['model_name'] as String? ?? '',
      category: j['category_name'] as String? ?? '',
      department: j['department_name'] as String? ?? '',
      location: j['location'] as String?,
      status: deviceStatusFromApi(j['status'] as String?),
      criticality: _enumByName(DeviceCriticality.values, j['criticality']),
      installationDate: parseDate(j['installation_date']),
      warrantyExpiry: parseDate(j['warranty_expiry']),
      hospitalId: j['hospital_id'] as String?,
      hospitalName: j['hospital_name'] as String?,
      departmentId: j['department_id'] as String?,
      serialNumber: j['serial_number'] as String?,
      currentRiskLevel: _enumByName(RiskLevel.values, j['current_risk_level']),
      nextMaintenanceDueDate: parseDate(j['next_maintenance_due_date']),
      isArchived: j['is_archived'] as bool? ?? false,
      isLimited: j['access'] == 'limited',
    );

String deviceStatusToApi(DeviceStatus s) => switch (s) {
      DeviceStatus.active => 'active',
      DeviceStatus.underMaintenance => 'under_maintenance',
      DeviceStatus.outOfService => 'out_of_service',
      DeviceStatus.decommissioned => throw ArgumentError(
          'Decommissioning is done by archiving the device.'),
    };

DeviceStatus deviceStatusFromApi(String? value) => switch (value) {
      'under_maintenance' => DeviceStatus.underMaintenance,
      'out_of_service' => DeviceStatus.outOfService,
      'decommissioned' => DeviceStatus.decommissioned,
      _ => DeviceStatus.active,
    };

T? _enumByName<T extends Enum>(List<T> values, Object? name) {
  for (final v in values) {
    if (v.name == name) return v;
  }
  return null;
}

/// `DeviceHistoryEntry` -> one display line.
DeviceHistoryEntry historyEntryFromJson(Map<String, dynamic> j) {
  final at = parseDateTime(j['at']) ?? DateTime.now();
  String? by(Map<String, dynamic>? m, String key) =>
      (m?[key] as Map<String, dynamic>?)?['name'] as String?;
  String cap(String s) => s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);
  String join(List<String?> parts) =>
      parts.whereType<String>().where((s) => s.isNotEmpty).join(' - ');

  final ticket = j['ticket'] as Map<String, dynamic>?;
  final record = j['maintenance_record'] as Map<String, dynamic>?;
  final risk = j['risk_assessment'] as Map<String, dynamic>?;
  final qa = j['qa_record'] as Map<String, dynamic>?;

  switch (j['type']) {
    case 'ticket_reported':
    case 'ticket_resolved':
      final reported = j['type'] == 'ticket_reported';
      return DeviceHistoryEntry(
        type: reported
            ? DeviceHistoryType.ticketReported
            : DeviceHistoryType.ticketResolved,
        at: at,
        title: 'Ticket ${ticket?['number'] ?? ''} '
            '${reported ? 'reported' : 'resolved'}',
        subtitle: join([
          if (ticket?['status'] is String)
            ticketStatusFromApi(ticket!['status'] as String).label,
          if (reported) by(ticket, 'reported_by'),
        ]),
        ticketId: ticket?['id'] as String?,
      );
    case 'maintenance_record':
      final parts = (record?['parts_count'] as num?)?.toInt() ?? 0;
      return DeviceHistoryEntry(
        type: DeviceHistoryType.maintenanceRecord,
        at: at,
        title: '${cap(record?['maintenance_type'] as String? ?? '')} maintenance'
            .trim(),
        subtitle: join([
          by(record, 'performed_by'),
          if (parts > 0) '$parts part${parts == 1 ? '' : 's'}',
          record?['ticket_number'] as String?,
        ]),
        maintenanceRecordId: record?['id'] as String?,
        ticketId: record?['ticket_id'] as String?,
      );
    case 'risk_assessment':
      return DeviceHistoryEntry(
        type: DeviceHistoryType.riskAssessment,
        at: at,
        title: 'Risk assessed: ${cap(risk?['risk_level'] as String? ?? '')}',
        subtitle: by(risk, 'assessed_by'),
      );
    case 'qa_record':
      final due = parseDate(qa?['next_due_date']);
      return DeviceHistoryEntry(
        type: DeviceHistoryType.qaRecord,
        at: at,
        title: '${cap(qa?['record_type'] as String? ?? '')} QA: '
            '${cap(qa?['status'] as String? ?? '')}',
        subtitle: join([
          by(qa, 'performed_by'),
          if (due != null) 'next due ${formatDate(due)}',
        ]),
      );
    default:
      return DeviceHistoryEntry(
          type: DeviceHistoryType.unknown, at: at, title: 'Event');
  }
}
