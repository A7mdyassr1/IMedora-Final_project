import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../domain/ticket.dart';
import '../domain/ticket_repository.dart';

/// Tickets through the IMedora backend (docs/api/mobile-contract.md §3, §4.3).
class ApiTicketRepository implements TicketRepository {
  ApiTicketRepository(this._api);

  final ApiClient _api;

  /// Lists load one page of this size (newest first).
  static const listPageSize = 100;

  @override
  Future<Ticket> createTicket(NewTicketRequest request) async {
    final json = await _api.post('/tickets', body: {
      'device_id': request.deviceId,
      'category': request.category.label,
      'description': request.description.trim(),
      if (request.priority != null) 'priority': request.priority!.name,
    }) as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  @override
  Future<TicketAttachment> uploadTicketPhoto(
      String ticketId, String filePath) async {
    final json = await _api.upload(
      '/tickets/${Uri.encodeComponent(ticketId)}/attachments',
      filePath: filePath,
    ) as Map<String, dynamic>;
    return attachmentFromJson(json, _api);
  }

  @override
  Future<void> deleteAttachment(String attachmentId) =>
      _api.delete('/attachments/${Uri.encodeComponent(attachmentId)}');

  @override
  Future<List<Ticket>> getMyTickets() => _list('/tickets/mine');

  @override
  Future<List<Ticket>> getTicketsForDevice(String deviceId) =>
      _list('/devices/${Uri.encodeComponent(deviceId)}/tickets');

  @override
  Future<Ticket> getTicketById(String id) async {
    final json = await _api.get('/tickets/${Uri.encodeComponent(id)}')
        as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  @override
  Future<Ticket> cancelTicket(String id) async {
    final json = await _api.patch(
      '/tickets/${Uri.encodeComponent(id)}/status',
      body: {'status': 'cancelled'},
    ) as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  Future<List<Ticket>> _list(String path) async {
    final json = await _api.get(path, query: {
      'page': 1,
      'page_size': listPageSize,
    }) as Map<String, dynamic>;
    final items = json['items'] as List<dynamic>? ?? const [];
    return [
      for (final e in items) ticketFromJson(e as Map<String, dynamic>, _api)
    ];
  }
}

/// `TicketResponse` / `TicketDetailResponse`.
Ticket ticketFromJson(Map<String, dynamic> j, ApiClient api) {
  final device = j['device'] as Map<String, dynamic>? ?? const {};
  return Ticket(
    id: j['id'] as String,
    number: j['number'] as String? ?? '',
    deviceId: device['id'] as String? ?? '',
    deviceName: device['name'] as String? ?? '',
    deviceCode: device['device_code'] as String? ?? '',
    deviceDepartmentName: device['department_name'] as String?,
    category: problemCategoryFromLabel(j['category'] as String?),
    description: j['description'] as String? ?? '',
    priority: _priority(j['priority'] as String?),
    status: ticketStatusFromApi(j['status'] as String?),
    createdAt: parseDateTime(j['created_at']) ?? DateTime.now(),
    updatedAt: parseDateTime(j['updated_at']),
    resolvedAt: parseDateTime(j['resolved_at']),
    hospitalId: j['hospital_id'] as String?,
    isDeleted: j['is_deleted'] as bool? ?? false,
    reportedBy: _person(j['reported_by']),
    assignees: [
      for (final a in j['assignees'] as List<dynamic>? ?? const [])
        TicketAssignee(
          id: (a as Map<String, dynamic>)['id'] as String?,
          name: a['name'] as String? ?? '',
          role: a['role'] as String? ?? '',
          assignedAt: parseDateTime(a['assigned_at']) ?? DateTime.now(),
        ),
    ],
    updates: [
      for (final t in j['timeline'] as List<dynamic>? ?? const [])
        TicketUpdate(
          status: ticketStatusFromApi(
              (t as Map<String, dynamic>)['status'] as String?),
          message: t['message'] as String? ?? '',
          at: parseDateTime(t['at']) ?? DateTime.now(),
          kind: t['kind'] as String?,
          actor: t['actor'] as String?,
        ),
    ],
    attachments: [
      for (final a in j['attachments'] as List<dynamic>? ?? const [])
        attachmentFromJson(a as Map<String, dynamic>, api),
    ],
  );
}

/// `AttachmentResponse`. `file_url` is an API path; made absolute here.
TicketAttachment attachmentFromJson(Map<String, dynamic> j, ApiClient api) =>
    TicketAttachment(
      id: j['id'] as String,
      fileName: j['file_name'] as String? ?? 'Photo',
      fileUrl: api.resolveUrl(j['file_url'] as String),
      mimeType: j['mime_type'] as String?,
      sizeBytes: (j['file_size_bytes'] as num?)?.toInt(),
      uploadedBy: _person(j['uploaded_by']),
      createdAt: parseDateTime(j['created_at']),
    );

TicketPerson? _person(Object? value) {
  if (value is! Map<String, dynamic>) return null;
  return TicketPerson(
    id: value['id'] as String?,
    name: value['name'] as String? ?? '',
    role: value['role'] as String? ?? '',
  );
}

TicketStatus ticketStatusFromApi(String? value) => switch (value) {
      'assigned' => TicketStatus.assigned,
      'in_progress' => TicketStatus.inProgress,
      'waiting_for_parts' => TicketStatus.waitingForParts,
      'resolved' => TicketStatus.resolved,
      'closed' => TicketStatus.closed,
      'cancelled' => TicketStatus.cancelled,
      _ => TicketStatus.open,
    };

TicketPriority _priority(String? value) {
  for (final p in TicketPriority.values) {
    if (p.name == value) return p;
  }
  return TicketPriority.medium;
}

/// The backend sends the category label (e.g. "Power issue").
ProblemCategory problemCategoryFromLabel(String? label) {
  for (final c in ProblemCategory.values) {
    if (c.label == label) return c;
  }
  return ProblemCategory.other;
}
