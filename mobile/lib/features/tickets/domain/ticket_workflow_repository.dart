import '../../../core/network/paged_result.dart';
import 'staff_member.dart';
import 'ticket.dart';

/// Technical staff ticket work (approved prompt §5.3). Every write is sent
/// once (never retried) and returns the updated ticket. On
/// [ForbiddenFailure] / [ConflictFailure] reload the ticket: someone else may
/// have changed it.
abstract class TicketWorkflowRepository {
  /// `GET /tickets?status=open&status=assigned`, newest first.
  Future<PagedResult<Ticket>> getQueue({int page = 1, int pageSize = 20});

  /// `GET /tickets?assigned_to=me`, newest first.
  Future<PagedResult<Ticket>> getAssignedToMe({int page = 1, int pageSize = 20});

  /// `POST /tickets/{id}/assignments`. Technicians can only take a ticket
  /// themselves ([userId] = own id).
  Future<Ticket> assign(String ticketId, String userId);

  /// `DELETE /tickets/{id}/assignments/{user_id}`.
  Future<Ticket> unassign(String ticketId, String userId);

  /// `PATCH /tickets/{id}/status`. Resolving needs a maintenance record
  /// linked to the ticket (409 `maintenance_record_required`).
  Future<Ticket> changeStatus(String ticketId, TicketStatus status);

  // ---- Engineers (own hospital) and administrators (§5.4) ----

  /// `GET /tickets` with filters, newest first. Empty lists mean "any".
  Future<PagedResult<Ticket>> getTriage({
    List<TicketStatus> statuses = const [],
    List<TicketPriority> priorities = const [],
    String? query,
    int page = 1,
    int pageSize = 20,
  });

  /// `GET /staff`: who can be assigned to a ticket of [hospitalId].
  /// [byWorkload] lists the least busy first. Others than engineers and
  /// administrators get 403.
  Future<PagedResult<StaffMember>> getStaff({
    String? hospitalId,
    String? query,
    bool byWorkload = true,
    int page = 1,
    int pageSize = 20,
  });

  /// `PATCH /tickets/{id}` `{priority}`. 409 on closed or cancelled tickets.
  Future<Ticket> changePriority(String ticketId, TicketPriority priority);
}
