import 'package:flutter/material.dart';

import '../../../core/theme/app_tokens.dart';
import '../../../core/widgets/status_badge.dart';

import '../domain/ticket.dart';
import '../../../l10n/l10n.dart';

class TicketStatusChip extends StatelessWidget {
  const TicketStatusChip({super.key, required this.status});
  final TicketStatus status;

  @override
  Widget build(BuildContext context) {
    final (color, icon) = switch (status) {
      TicketStatus.open => (AppSemantic.info, Icons.inbox_outlined),
      TicketStatus.assigned => (AppSemantic.primary, Icons.person_outline),
      TicketStatus.inProgress => (AppSemantic.warning, Icons.build_outlined),
      TicketStatus.waitingForParts => (
        AppSemantic.pink,
        Icons.inventory_2_outlined,
      ),
      TicketStatus.resolved => (
        AppSemantic.success,
        Icons.check_circle_outline,
      ),
      TicketStatus.closed => (AppSemantic.neutral, Icons.lock_outline),
      TicketStatus.cancelled => (AppSemantic.neutral, Icons.cancel_outlined),
    };
    return StatusBadge(
      label: status.labelOf(context),
      color: color,
      icon: icon,
    );
  }
}

class TicketPriorityChip extends StatelessWidget {
  const TicketPriorityChip({super.key, required this.priority});
  final TicketPriority priority;

  @override
  Widget build(BuildContext context) {
    final color = switch (priority) {
      TicketPriority.low => AppSemantic.neutral,
      TicketPriority.medium => AppSemantic.info,
      TicketPriority.high => AppSemantic.warning,
      TicketPriority.critical => AppSemantic.error,
    };
    return StatusBadge(
      label: context.l10n.priorityBadge(priority.labelOf(context)),
      color: color,
      icon: Icons.flag_outlined,
    );
  }
}
