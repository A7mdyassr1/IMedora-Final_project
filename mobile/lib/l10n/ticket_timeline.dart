import 'package:flutter/widgets.dart';

import '../features/tickets/domain/ticket.dart';
import 'l10n.dart';

/// The ticket history is written by the backend in English
/// (backend/app/services/ticket_timeline.py). Its fixed sentences are shown
/// in the app's language; what staff wrote, and any sentence this app does not
/// know, is shown as sent.
String ticketTimelineText(BuildContext context, TicketUpdate update) {
  final l = context.l10n;
  final message = update.message;
  RegExpMatch? match(String pattern) =>
      RegExp(pattern, dotAll: true).firstMatch(message);

  switch (update.kind) {
    case 'created' when message == 'Ticket created.':
      return l.timelineCreated;
    case 'deleted' when message == 'Ticket deleted.':
      return l.timelineDeleted;
    case 'status_changed':
      final m = match(r'^Status changed to (.+)\.$');
      final status = m == null ? null : _statuses[m[1]];
      if (status != null) return l.timelineStatus(status.labelOf(context));
    case 'priority_changed':
      final m = match(r'^Priority changed (?:from (\w+) )?to (\w+)\.$');
      final from = _priorities[m?[1]], to = _priorities[m?[2]];
      if (to != null && m![1] == null) {
        return l.timelinePriority(to.labelOf(context));
      }
      if (to != null && from != null) {
        return l.timelinePriorityFrom(
            from.labelOf(context), to.labelOf(context));
      }
    case 'assigned':
      final m = match(r'^Assigned to (.+)\.$');
      if (m != null) return l.timelineAssigned(_person(context, m[1]!));
    case 'unassigned':
      final m = match(r'^(.+) unassigned\.$');
      if (m != null) return l.timelineUnassigned(_person(context, m[1]!));
    case 'work_performed':
      final m = match(r'^Work performed: (.*)$');
      if (m != null) return l.timelineWork(m[1]!);
  }
  return message;
}

/// Department users see staff as one of these roles, never as a name.
String _person(BuildContext context, String name) {
  final l = context.l10n;
  return switch (name) {
    'a staff member' => l.timelineSomeone,
    'Administrator' => l.roleAdmin,
    'Biomedical engineer' => l.roleEngineer,
    'Technician' => l.roleTechnician,
    'Department staff' => l.roleStaff,
    _ => name,
  };
}

const _statuses = {
  'Open': TicketStatus.open,
  'Assigned': TicketStatus.assigned,
  'In Progress': TicketStatus.inProgress,
  'Waiting for Parts': TicketStatus.waitingForParts,
  'Resolved': TicketStatus.resolved,
  'Closed': TicketStatus.closed,
  'Cancelled': TicketStatus.cancelled,
};
const _priorities = {
  'Low': TicketPriority.low,
  'Medium': TicketPriority.medium,
  'High': TicketPriority.high,
  'Critical': TicketPriority.critical,
};
