import '../../../core/network/api_client.dart';
import '../../../core/network/paged_result.dart';
import '../domain/staff_member.dart';
import '../domain/ticket.dart';
import '../domain/ticket_workflow_repository.dart';
import 'api_ticket_repository.dart';

/// Technical ticket work through the backend (approved prompt §5.3).
/// Writes go through [ApiClient.post] / `patch` / `delete`, which never retry.
class ApiTicketWorkflowRepository implements TicketWorkflowRepository {
  ApiTicketWorkflowRepository(this._api);

  final ApiClient _api;

  @override
  Future<PagedResult<Ticket>> getQueue({int page = 1, int pageSize = 20}) =>
      _list({
        'status': const ['open', 'assigned'],
        'page': page,
        'page_size': pageSize,
      });

  @override
  Future<PagedResult<Ticket>> getAssignedToMe(
          {int page = 1, int pageSize = 20}) =>
      _list({'assigned_to': 'me', 'page': page, 'page_size': pageSize});

  @override
  Future<Ticket> assign(String ticketId, String userId) async {
    final json = await _api.post('${_ticket(ticketId)}/assignments',
        body: {'user_id': userId}) as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  @override
  Future<Ticket> unassign(String ticketId, String userId) async {
    final json = await _api.delete(
            '${_ticket(ticketId)}/assignments/${Uri.encodeComponent(userId)}')
        as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  @override
  Future<Ticket> changeStatus(String ticketId, TicketStatus status) async {
    final json = await _api.patch('${_ticket(ticketId)}/status',
        body: {'status': ticketStatusToApi(status)}) as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  @override
  Future<PagedResult<Ticket>> getTriage({
    List<TicketStatus> statuses = const [],
    List<TicketPriority> priorities = const [],
    String? query,
    int page = 1,
    int pageSize = 20,
  }) {
    final q = query?.trim();
    return _list({
      if (statuses.isNotEmpty)
        'status': [for (final s in statuses) ticketStatusToApi(s)],
      if (priorities.isNotEmpty)
        'priority': [for (final p in priorities) p.name],
      if (q != null && q.isNotEmpty) 'q': q,
      'page': page,
      'page_size': pageSize,
    });
  }

  @override
  Future<PagedResult<StaffMember>> getStaff({
    String? hospitalId,
    String? query,
    bool byWorkload = true,
    int page = 1,
    int pageSize = 20,
  }) async {
    final q = query?.trim();
    final json = await _api.get('/staff', query: {
      'hospital_id': hospitalId,
      if (q != null && q.isNotEmpty) 'q': q,
      'sort': byWorkload ? 'workload' : 'name',
      'page': page,
      'page_size': pageSize,
    }) as Map<String, dynamic>;
    return PagedResult.fromJson(json, staffMemberFromJson);
  }

  @override
  Future<Ticket> changePriority(String ticketId, TicketPriority priority) async {
    final json = await _api.patch(_ticket(ticketId),
        body: {'priority': priority.name}) as Map<String, dynamic>;
    return ticketFromJson(json, _api);
  }

  String _ticket(String id) => '/tickets/${Uri.encodeComponent(id)}';

  Future<PagedResult<Ticket>> _list(Map<String, Object?> query) async {
    final json =
        await _api.get('/tickets', query: query) as Map<String, dynamic>;
    return PagedResult.fromJson(json, (j) => ticketFromJson(j, _api));
  }
}

StaffMember staffMemberFromJson(Map<String, dynamic> j) => StaffMember(
      id: j['id'] as String,
      fullName: j['full_name'] as String? ?? '',
      email: j['email'] as String? ?? '',
      role: j['role'] as String? ?? 'technician',
      hospitalId: j['hospital_id'] as String? ?? '',
      hospitalName: j['hospital_name'] as String? ?? '',
      departmentId: j['department_id'] as String?,
      departmentName: j['department_name'] as String?,
      openAssignments: (j['open_assignments'] as num?)?.toInt() ?? 0,
    );

String ticketStatusToApi(TicketStatus s) => switch (s) {
      TicketStatus.open => 'open',
      TicketStatus.assigned => 'assigned',
      TicketStatus.inProgress => 'in_progress',
      TicketStatus.waitingForParts => 'waiting_for_parts',
      TicketStatus.resolved => 'resolved',
      TicketStatus.closed => 'closed',
      TicketStatus.cancelled => 'cancelled',
    };
