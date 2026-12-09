// Mirrors the IMedora `devices` table (+ names resolved from
// device_models / manufacturers / departments / locations by the backend).
// Only the fields a doctor/nurse needs - no biomedical-engineering internals.

enum DeviceStatus { active, underMaintenance, outOfService, decommissioned }

enum DeviceCriticality { low, medium, high, critical }

enum WarrantyStatus { active, expiringSoon, expired, unknown }

/// `current_risk_level` (from the latest risk assessment).
enum RiskLevel { low, medium, high, critical }

extension DeviceStatusX on DeviceStatus {
  /// Plain-language label for hospital staff.
  String get label => switch (this) {
        DeviceStatus.active => 'Operational',
        DeviceStatus.underMaintenance => 'Under maintenance',
        DeviceStatus.outOfService => 'Out of service',
        DeviceStatus.decommissioned => 'Decommissioned',
      };
}

extension DeviceCriticalityX on DeviceCriticality {
  String get label => switch (this) {
        DeviceCriticality.low => 'Low',
        DeviceCriticality.medium => 'Medium',
        DeviceCriticality.high => 'High',
        DeviceCriticality.critical => 'Critical',
      };
}

extension WarrantyStatusX on WarrantyStatus {
  String get label => switch (this) {
        WarrantyStatus.active => 'Under warranty',
        WarrantyStatus.expiringSoon => 'Expires soon',
        WarrantyStatus.expired => 'Expired',
        WarrantyStatus.unknown => 'Unknown',
      };
}

class Device {
  const Device({
    required this.id,
    required this.deviceCode,
    required this.name,
    required this.qrIdentifier,
    required this.manufacturer,
    required this.model,
    required this.category,
    required this.department,
    required this.status,
    this.criticality,
    this.location,
    this.installationDate,
    this.warrantyExpiry,
    this.hospitalId,
    this.hospitalName,
    this.departmentId,
    this.serialNumber,
    this.currentRiskLevel,
    this.nextMaintenanceDueDate,
    this.isArchived = false,
    this.isLimited = false,
  });

  /// UUID. Use this for navigation - device_code is only unique per hospital.
  final String id;
  final String deviceCode; // e.g. DEV-001
  final String name;
  final String qrIdentifier; // globally unique
  final String manufacturer;
  final String model;
  final String category;
  final String department;
  final String? location; // "Building - Floor - Room"
  final DeviceStatus status;
  /// Null in the limited view.
  final DeviceCriticality? criticality;
  final DateTime? installationDate;
  final DateTime? warrantyExpiry;
  final String? hospitalId;
  final String? hospitalName;
  final String? departmentId;
  final String? serialNumber;
  final RiskLevel? currentRiskLevel;
  final DateTime? nextMaintenanceDueDate;

  /// Archived devices are read-only (no new tickets); history stays readable.
  final bool isArchived;

  /// `"access": "limited"`: a department user scanned a device of ANOTHER
  /// department of their hospital. Only identifying fields are known; the
  /// device's ticket list is not available (404) but a problem can be
  /// reported.
  final bool isLimited;

  /// Computed on the device: the DB only stores warranty_expiry.
  /// "Expiring soon" = 90 days or less remaining.
  WarrantyStatus warrantyStatus({DateTime? now}) {
    final expiry = warrantyExpiry;
    if (expiry == null) return WarrantyStatus.unknown;
    final today = _dateOnly(now ?? DateTime.now());
    final exp = _dateOnly(expiry);
    if (exp.isBefore(today)) return WarrantyStatus.expired;
    if (exp.difference(today).inDays <= 90) return WarrantyStatus.expiringSoon;
    return WarrantyStatus.active;
  }

  static DateTime _dateOnly(DateTime d) => DateTime(d.year, d.month, d.day);
}
