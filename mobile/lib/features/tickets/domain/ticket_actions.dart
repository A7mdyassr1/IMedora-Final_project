import '../../../core/auth/user_role.dart';
import 'ticket.dart';

/// Which ticket actions to SHOW (approved prompt §6.1 / §6.2). A hint only:
/// the server decides, and every action handles 403 / 404 / 409.
class TicketActions {
  const TicketActions._({
    required this.take,
    required this.leave,
    required this.start,
    required this.waitForParts,
    required this.resume,
    required this.resolve,
    required this.cancel,
    required this.close,
    required this.reopen,
    required this.recordWork,
    required this.addPhoto,
    required this.managesTicket,
    required this.assignOthers,
    required this.unassignOthers,
    required this.changePriority,
  });

  factory TicketActions.compute(
    Ticket t, {
    required String? userId,
    required UserRole role,
    required String? hospitalId,
  }) {
    final s = t.status;
    final sameHospital = t.hospitalId == null || t.hospitalId == hospitalId;
    final manages = role == UserRole.admin ||
        (role == UserRole.biomedicalEngineer && sameHospital);
    final amAssignee =
        userId != null && t.assignees.any((a) => a.id == userId);
    final amReporter = userId != null && t.reportedBy?.id == userId;
    final works = amAssignee || manages;
    final finished = s == TicketStatus.closed || s == TicketStatus.cancelled;
    final active = s == TicketStatus.assigned ||
        s == TicketStatus.inProgress ||
        s == TicketStatus.waitingForParts;
    final takeable = s == TicketStatus.open || s == TicketStatus.assigned;

    return TicketActions._(
      take: takeable &&
          !amAssignee &&
          ((role == UserRole.technician && sameHospital) || manages),
      leave: amAssignee && active,
      start: works && s == TicketStatus.assigned,
      waitForParts: works && s == TicketStatus.inProgress,
      resume: works && s == TicketStatus.waitingForParts,
      resolve: works &&
          (s == TicketStatus.inProgress || s == TicketStatus.waitingForParts),
      cancel: (manages && (s == TicketStatus.open || active)) ||
          t.canBeCancelledByReporter(userId),
      close: manages && s == TicketStatus.resolved,
      reopen: manages && s == TicketStatus.resolved,
      recordWork: works && role.isTechnicalStaff && !finished,
      addPhoto: (amReporter || works) && !finished && t.attachments.length < 3,
      managesTicket: manages,
      assignOthers: manages && (takeable || active),
      unassignOthers: manages && (takeable || active) && t.assignees.isNotEmpty,
      changePriority: manages && !finished,
    );
  }

  final bool take;
  final bool leave;

  /// assigned -> in_progress
  final bool start;

  /// in_progress -> waiting_for_parts
  final bool waitForParts;

  /// waiting_for_parts -> in_progress
  final bool resume;

  /// in_progress / waiting_for_parts -> resolved (needs a linked record)
  final bool resolve;
  final bool cancel;

  /// resolved -> closed (engineers, admins)
  final bool close;

  /// resolved -> in_progress (engineers, admins; needs an active assignee)
  final bool reopen;
  final bool recordWork;
  final bool addPhoto;
  final bool managesTicket;

  /// Assign any technician / engineer of the hospital (engineers, admins).
  final bool assignOthers;

  /// Remove any active assignee (engineers, admins).
  final bool unassignOthers;

  /// `PATCH /tickets/{id}` priority (engineers, admins; not when finished).
  final bool changePriority;

  /// Any status / assignment action to show in the action bar.
  bool get hasWorkActions =>
      take ||
      leave ||
      start ||
      waitForParts ||
      resume ||
      resolve ||
      recordWork ||
      close ||
      reopen ||
      assignOthers ||
      unassignOthers ||
      changePriority;
}
