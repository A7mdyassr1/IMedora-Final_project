import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../../../core/network/paged_result.dart';
import '../domain/device.dart';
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
