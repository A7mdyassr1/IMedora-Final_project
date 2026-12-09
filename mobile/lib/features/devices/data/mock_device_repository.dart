import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/device.dart';
import '../domain/device_history.dart';
import '../domain/device_repository.dart';

class MockDeviceRepository implements DeviceRepository {
  MockDeviceRepository() : _devices = _buildDevices();

  final List<Device> _devices;
  final Map<String, List<TicketAttachment>> _documents = {};
  int _docCounter = 1;

  /// The signed-in user's backend role, when the app wires it (demo mode):
  /// the mock applies the server's permission rules with it.
  String Function() currentRole = () => 'department_user';

  bool get _manages =>
      currentRole() == 'admin' || currentRole() == 'biomedical_engineer';

  /// Extra QR values accepted by the mock (task spec uses IMEDORA-DEV-001).
  static const _aliases = {
    'IMEDORA-DEV-001': 'DEV-001',
    'IMEDORA-DEV-002': 'DEV-002',
    'IMEDORA-DEV-003': 'DEV-003',
  };

  static List<Device> _buildDevices() {
    final now = DateTime.now();
    return [
      Device(
        id: '22222222-2222-2222-2222-000000000001',
        deviceCode: 'DEV-001',
        name: 'Philips Ventilator',
        qrIdentifier: 'QR-CMC-DEV-001',
        manufacturer: 'Philips',
        model: 'Efficia CM10',
        category: 'Ventilator',
        department: 'ICU',
        location: 'Main Building - Floor 2 - Room 204',
        status: DeviceStatus.active,
        criticality: DeviceCriticality.critical,
        installationDate: DateTime(2024, 3, 10),
        warrantyExpiry: now.add(const Duration(days: 400)),
      ),
      Device(
        id: '22222222-2222-2222-2222-000000000002',
        deviceCode: 'DEV-002',
        name: 'CT Scanner Unit',
        qrIdentifier: 'QR-CMC-DEV-002',
        manufacturer: 'GE Healthcare',
        model: 'Revolution CT',
        category: 'CT Scanner',
        department: 'Radiology',
        location: 'Main Building - Floor 1 - Room 101',
        status: DeviceStatus.active,
        criticality: DeviceCriticality.high,
        installationDate: DateTime(2023, 1, 15),
        warrantyExpiry: DateTime(2028, 1, 15),
      ),
      Device(
        id: '22222222-2222-2222-2222-000000000003',
        deviceCode: 'DEV-003',
        name: 'Dialysis Machine',
        qrIdentifier: 'QR-CMC-DEV-003',
        manufacturer: 'Fresenius Medical Care',
        model: '5008S',
        category: 'Dialysis Machine',
        department: 'Dialysis',
        location: 'East Wing - Floor 3 - Room 310',
        status: DeviceStatus.underMaintenance,
        criticality: DeviceCriticality.critical,
        installationDate: DateTime(2022, 6, 20),
        warrantyExpiry: now.add(const Duration(days: 45)),
      ),
    ];
  }

  Future<void> _latency() =>
      Future<void>.delayed(const Duration(milliseconds: 400));

  @override
  Future<Device> getByQrIdentifier(String qrIdentifier) async {
    await _latency();
    final code = qrIdentifier.trim().toUpperCase();
    final aliasCode = _aliases[code];
    for (final d in _devices) {
      if (d.qrIdentifier.toUpperCase() == code || d.deviceCode == aliasCode) {
        return d;
      }
    }
    throw const NotFoundFailure('No device found for this code.');
  }

  @override
  Future<Device> getById(String id) async {
    await _latency();
    for (final d in _devices) {
      if (d.id == id) return d;
    }
    throw const NotFoundFailure('Device not found.');
  }

  @override
  Future<List<Device>> listDevices() async {
    await _latency();
    return List.unmodifiable(_devices);
  }

  @override
  Future<PagedResult<Device>> searchDevices({
    String? query,
    int page = 1,
    int pageSize = 20,
  }) async {
    await _latency();
    final q = query?.trim().toLowerCase() ?? '';
    final matches = [
      for (final d in _devices)
        if (q.isEmpty ||
            d.name.toLowerCase().contains(q) ||
            d.deviceCode.toLowerCase().contains(q) ||
            d.qrIdentifier.toLowerCase().contains(q) ||
            d.department.toLowerCase().contains(q))
          d,
    ]..sort((a, b) => a.name.compareTo(b.name));
    final start = (page - 1) * pageSize;
    return PagedResult(
      items: matches.skip(start).take(pageSize).toList(),
      total: matches.length,
      page: page,
      pageSize: pageSize,
    );
  }

  @override
  Future<List<TicketAttachment>> getDeviceDocuments(String deviceId) async {
    await getById(deviceId);
    if (!const {'admin', 'biomedical_engineer', 'technician'}
        .contains(currentRole())) {
      throw const ForbiddenFailure('Device documents are for technical staff.');
    }
    return List.unmodifiable(_documents[deviceId] ?? const []);
  }

  @override
  Future<Device> updateStatus(String deviceId, DeviceStatus status) async {
    final d = await getById(deviceId);
    if (!_manages) {
      throw const ForbiddenFailure(
          'Only engineers and administrators can change the device status.');
    }
    if (status == DeviceStatus.decommissioned) {
      throw const ValidationFailure(
          'Use the archive endpoint to decommission a device.');
    }
    if (d.isArchived) {
      throw const Failure('Archived devices cannot change.', statusCode: 400);
    }
    final updated = Device(
      id: d.id,
      deviceCode: d.deviceCode,
      name: d.name,
      qrIdentifier: d.qrIdentifier,
      manufacturer: d.manufacturer,
      model: d.model,
      category: d.category,
      department: d.department,
      status: status,
      criticality: d.criticality,
      location: d.location,
      installationDate: d.installationDate,
      warrantyExpiry: d.warrantyExpiry,
      hospitalId: d.hospitalId,
      hospitalName: d.hospitalName,
      departmentId: d.departmentId,
      serialNumber: d.serialNumber,
      currentRiskLevel: d.currentRiskLevel,
      nextMaintenanceDueDate: d.nextMaintenanceDueDate,
      isArchived: d.isArchived,
    );
    _devices[_devices.indexOf(d)] = updated;
    return updated;
  }

  @override
  Future<TicketAttachment> uploadDeviceDocument(
      String deviceId, String filePath) async {
    final d = await getById(deviceId);
    if (!_manages) {
      throw const ForbiddenFailure(
          'Only engineers and administrators can add device documents.');
    }
    if (d.isArchived) {
      throw const Failure('Archived devices cannot change.', statusCode: 400);
    }
    final docs = _documents.putIfAbsent(deviceId, () => []);
    if (docs.length >= 20) {
      throw const ConflictFailure('A device can have at most 20 documents.',
          code: 'attachment_limit_reached');
    }
    final name = filePath.split(RegExp(r'[\\/]')).last;
    final a = TicketAttachment(
      id: 'devdoc-${_docCounter++}',
      fileName: name,
      fileUrl: filePath,
      mimeType:
          name.toLowerCase().endsWith('.png') ? 'image/png' : 'image/jpeg',
      createdAt: DateTime.now(),
    );
    docs.add(a);
    return a;
  }

  @override
  Future<void> deleteDeviceDocument(String attachmentId) async {
    await _latency();
    for (final docs in _documents.values) {
      final i = docs.indexWhere((a) => a.id == attachmentId);
      if (i == -1) continue;
      if (!_manages) {
        throw const ForbiddenFailure(
            'Only engineers and administrators can delete device documents.');
      }
      docs.removeAt(i);
      return;
    }
    throw const NotFoundFailure('Document not found.');
  }

  /// Demo history: a short, fixed feed (the real one comes from the backend).
  @override
  Future<PagedResult<DeviceHistoryEntry>> getDeviceHistory(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  }) async {
    await getById(deviceId);
    final now = DateTime.now();
    final items = page > 1
        ? const <DeviceHistoryEntry>[]
        : [
            DeviceHistoryEntry(
              type: DeviceHistoryType.ticketReported,
              at: now.subtract(const Duration(days: 2)),
              title: 'Ticket reported',
              subtitle: 'Demo entry',
            ),
            DeviceHistoryEntry(
              type: DeviceHistoryType.maintenanceRecord,
              at: now.subtract(const Duration(days: 9)),
              title: 'Corrective maintenance',
              subtitle: 'Demo entry',
            ),
          ];
    return PagedResult(
        items: items, total: 2, page: page, pageSize: pageSize);
  }
}
