// Mirrors the IMedora `maintenance_tickets` table (+ names the backend
// resolves from devices / ticket updates).
//
// DB NOTES (schema is frozen, so we adapt here):
// - There is NO category column: the category is stored as a prefix of
//   `problem_description`, e.g. "[Power issue] The device won't turn on".
//   See ProblemDescription below.
// - There is NO ticket-updates table: `updates` is built by the backend
//   from audit_logs / ticket_assignments.
// - `priority` defaults to 'medium' in the DB when not sent.
// - organization_id / hospital_id / reported_by come from the auth token on
//   the backend, so the mobile app only sends device + description + priority.

enum TicketPriority { low, medium, high, critical }

enum TicketStatus {
  open,
  assigned,
  inProgress,
  waitingForParts,
  resolved,
  closed,
  cancelled,
}

enum ProblemCategory {
  notWorking,
  abnormalReading,
  physicalDamage,
  alarm,
  powerIssue,
  other,
}

extension TicketPriorityX on TicketPriority {
  String get label => switch (this) {
        TicketPriority.low => 'Low',
        TicketPriority.medium => 'Medium',
        TicketPriority.high => 'High',
        TicketPriority.critical => 'Critical',
      };
}

extension TicketStatusX on TicketStatus {
  String get label => switch (this) {
        TicketStatus.open => 'Open',
        TicketStatus.assigned => 'Assigned',
        TicketStatus.inProgress => 'In Progress',
        TicketStatus.waitingForParts => 'Waiting for Parts',
        TicketStatus.resolved => 'Resolved',
        TicketStatus.closed => 'Closed',
        TicketStatus.cancelled => 'Cancelled',
      };
}

extension ProblemCategoryX on ProblemCategory {
  String get label => switch (this) {
        ProblemCategory.notWorking => 'Device not working',
        ProblemCategory.abnormalReading => 'Abnormal reading',
        ProblemCategory.physicalDamage => 'Physical damage',
        ProblemCategory.alarm => 'Alarm/problem',
        ProblemCategory.powerIssue => 'Power issue',
        ProblemCategory.other => 'Other',
      };
}

/// Packs/unpacks the category into the single `problem_description` column.
class ProblemDescription {
  ProblemDescription._();

  static String compose(ProblemCategory category, String description) =>
      '[${category.label}] ${description.trim()}';

  static (ProblemCategory, String) parse(String stored) {
    final text = stored.trim();
    final m = RegExp(r'^\[(.+?)\]\s*([\s\S]*)$').firstMatch(text);
    if (m != null) {
      final label = m.group(1)!;
      for (final c in ProblemCategory.values) {
        if (c.label == label) return (c, m.group(2)!.trim());
      }
    }
    return (ProblemCategory.other, text);
  }
}

/// One line of ticket history.
class TicketUpdate {
  const TicketUpdate({
    required this.status,
    required this.message,
    required this.at,
    this.kind,
    this.actor,
  });
  final TicketStatus status;
  final String message;
  final DateTime at;

  /// `created`, `assigned`, `unassigned`, `work_performed`,
  /// `status_changed`, `priority_changed`, `deleted` (null in old mocks).
  final String? kind;

  /// Who did it (a name, or a role for department users).
  final String? actor;
}

/// A person on a ticket. Department users see staff as roles only:
/// `id` is null and `name` is e.g. "Technician". The reporter's own
/// tickets always carry the reporter's id.
class TicketPerson {
  const TicketPerson({this.id, required this.name, required this.role});
  final String? id;
  final String name;
  final String role;
}

class TicketAssignee extends TicketPerson {
  const TicketAssignee({
    super.id,
    required super.name,
    required super.role,
    required this.assignedAt,
  });
  final DateTime assignedAt;
}

/// A ticket photo. [fileUrl] is an absolute URL that needs the Bearer
/// header (backend), or a local file path (mock).
class TicketAttachment {
  const TicketAttachment({
    required this.id,
    required this.fileName,
    required this.fileUrl,
    this.mimeType,
    this.sizeBytes,
    this.uploadedBy,
    this.createdAt,
  });
  final String id;
  final String fileName;
  final String fileUrl;
  final String? mimeType;
  final int? sizeBytes;
  final TicketPerson? uploadedBy;
  final DateTime? createdAt;
}

class Ticket {
  const Ticket({
    required this.id,
    required this.number,
    required this.deviceId,
    required this.deviceName,
    required this.deviceCode,
    required this.category,
    required this.description,
    required this.priority,
    required this.status,
    required this.createdAt,
    this.resolvedAt,
    this.updates = const [],
    this.attachments = const [],
    this.reportedBy,
    this.assignees = const [],
    this.hospitalId,
    this.deviceDepartmentName,
    this.updatedAt,
    this.isDeleted = false,
  });

  final String id; // UUID
  final String number; // short display id, e.g. TKT-3F9A1C2B
  final String deviceId;
  final String deviceName;
  final String deviceCode;
  final ProblemCategory category;
  final String description;
  final TicketPriority priority;
  final TicketStatus status;
  final DateTime createdAt;
  final DateTime? resolvedAt;

  /// `timeline` (ticket details only), oldest first from the backend.
  final List<TicketUpdate> updates;

  /// Photos (ticket details only), oldest first.
  final List<TicketAttachment> attachments;
  final TicketPerson? reportedBy;

  /// Currently assigned staff.
  final List<TicketAssignee> assignees;
  final String? hospitalId;
  final String? deviceDepartmentName;
  final DateTime? updatedAt;
  final bool isDeleted;

  /// Client-side hint (approved prompt §6.2): the reporter may cancel their
  /// own ticket while it is open and nobody is assigned. Any role. The server
  /// still decides (403 / 409).
  bool canBeCancelledByReporter(String? userId) =>
      userId != null &&
      reportedBy?.id == userId &&
      status == TicketStatus.open &&
      assignees.isEmpty;
}

/// What the mobile app sends when reporting a problem (`POST /tickets`).
/// Photos are uploaded AFTER the ticket exists, one per call, with
/// [TicketRepository.uploadTicketPhoto]; [attachmentPaths] is only read by
/// the mock.
class NewTicketRequest {
  const NewTicketRequest({
    required this.deviceId,
    required this.category,
    required this.description,
    this.priority,
    this.attachmentPaths = const [],
  });
  final String deviceId;
  final ProblemCategory category;
  final String description;
  final TicketPriority? priority; // null -> backend default (medium)
  final List<String> attachmentPaths;
}
