import '../../tickets/domain/ticket.dart';

/// `MaintenanceTypeResponse` (e.g. `preventive`, `corrective`).
class MaintenanceType {
  const MaintenanceType({required this.id, required this.name});
  final String id;
  final String name;

  String get label =>
      name.isEmpty ? name : name[0].toUpperCase() + name.substring(1);
}

/// `PartSummary`.
class PartRef {
  const PartRef({
    required this.id,
    required this.name,
    required this.partNumber,
    required this.unit,
  });
  final String id;
  final String name;
  final String partNumber;
  final String unit;
}

/// `UsedPart`: one part line of a record.
class UsedPart {
  const UsedPart({required this.id, required this.part, required this.quantity});
  final String id;
  final PartRef part;
  final int quantity;
}

/// The device as shown on maintenance, schedule, QA and risk responses.
class WorkDevice {
  const WorkDevice({
    required this.id,
    required this.deviceCode,
    required this.name,
    this.departmentName = '',
    this.isArchived = false,
  });
  final String id;
  final String deviceCode;
  final String name;
  final String departmentName;
  final bool isArchived;
}

/// `MaintenanceRecordResponse`.
class MaintenanceRecord {
  const MaintenanceRecord({
    required this.id,
    required this.device,
    required this.type,
    required this.performedBy,
    required this.description,
    required this.performedAt,
    this.hospitalId,
    this.ticketId,
    this.ticketNumber,
    this.scheduleId,
    this.parts = const [],
  });
  final String id;
  final WorkDevice device;
  final String? hospitalId;
  final MaintenanceType type;
  final String? ticketId;
  final String? ticketNumber;
  final String? scheduleId;
  final TicketPerson performedBy;
  final String description;
  final DateTime performedAt;
  final List<UsedPart> parts;
}

/// `MaintenanceScheduleResponse`.
class MaintenanceSchedule {
  const MaintenanceSchedule({
    required this.id,
    required this.device,
    required this.type,
    required this.frequencyDays,
    required this.nextDueDate,
    this.hospitalId,
    this.lastPerformedDate,
    this.isActive = true,
    this.isOverdue = false,
  });
  final String id;
  final WorkDevice device;
  final String? hospitalId;
  final MaintenanceType type;
  final int frequencyDays;
  final DateTime nextDueDate;
  final DateTime? lastPerformedDate;
  final bool isActive;
  final bool isOverdue;
}

/// One part line sent with a new record.
class PartUse {
  const PartUse({required this.partId, required this.quantity});
  final String partId;
  final int quantity;
}

/// `POST /maintenance-records`. The record and its parts are one
/// transaction on the server: a stock 409 undoes everything.
class NewMaintenanceRecord {
  const NewMaintenanceRecord({
    required this.deviceId,
    required this.maintenanceTypeId,
    required this.description,
    this.performedAt,
    this.ticketId,
    this.scheduleId,
    this.parts = const [],
  });
  final String deviceId;
  final String maintenanceTypeId;
  final String description;

  /// Null: the server uses now. Not in the future.
  final DateTime? performedAt;
  final String? ticketId;
  final String? scheduleId;
  final List<PartUse> parts;
}
