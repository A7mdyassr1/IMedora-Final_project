/// `DeviceHistoryEntry`: one event in a device's history, newest first.
/// The backend fills one detail object per [type]; the app keeps what the
/// list needs.
enum DeviceHistoryType {
  ticketReported,
  ticketResolved,
  maintenanceRecord,
  riskAssessment,
  qaRecord,
  unknown,
}

class DeviceHistoryEntry {
  const DeviceHistoryEntry({
    required this.type,
    required this.at,
    required this.title,
    this.subtitle,
    this.ticketId,
    this.maintenanceRecordId,
  });
  final DeviceHistoryType type;
  final DateTime at;
  final String title;
  final String? subtitle;

  /// Opens the ticket (ticket entries).
  final String? ticketId;

  /// Opens the record (maintenance entries).
  final String? maintenanceRecordId;
}
