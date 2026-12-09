import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/utils/date_format.dart';
import '../../quality/domain/quality.dart';
import '../domain/maintenance.dart';
import '../../../l10n/l10n.dart';

/// A maintenance schedule; tap to record the work for it.
class ScheduleTile extends StatelessWidget {
  const ScheduleTile({
    super.key,
    required this.schedule,
    this.showDevice = true,
  });
  final MaintenanceSchedule schedule;
  final bool showDevice;

  @override
  Widget build(BuildContext context) {
    final s = schedule;
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: ListTile(
        leading: Icon(
          s.isOverdue ? Icons.warning_amber : Icons.event_outlined,
          color: s.isOverdue ? scheme.error : null,
        ),
        title: Text(
          showDevice
              ? '${s.device.name} (${s.device.deviceCode})'
              : context.l10n.typeMaintenance(s.type.labelOf(context)),
        ),
        subtitle: Text(
          [
            if (showDevice)
              context.l10n.typeMaintenance(s.type.labelOf(context)),
            s.isOverdue
                ? context.l10n.overdueSince(formatDate(s.nextDueDate))
                : context.l10n.dueOn(formatDate(s.nextDueDate)),
            context.l10n.everyDays('${s.frequencyDays}'),
          ].join(' - '),
        ),
        trailing: const Icon(Icons.build_outlined),
        onTap: () => context.push(
          AppRoutes.recordWorkPath(
            deviceId: s.device.id,
            scheduleId: s.id,
            typeId: s.type.id,
          ),
        ),
      ),
    );
  }
}

/// A QA check (due list or device list).
class QaTile extends StatelessWidget {
  const QaTile({
    super.key,
    required this.record,
    this.showDevice = true,
    this.onTap,
  });
  final QaRecord record;
  final bool showDevice;

  /// Replaces the default (open the device) when given.
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final r = record;
    final scheme = Theme.of(context).colorScheme;
    final days = r.daysUntilDue;
    final due = r.nextDueDate;
    final dueText = days != null
        ? (days < 0
              ? context.l10n.overdueByDays('${-days}')
              : days == 0
              ? context.l10n.dueToday
              : context.l10n.dueInDays('$days'))
        : due != null
        ? context.l10n.nextDue(formatDate(due))
        : null;
    return Card(
      child: ListTile(
        leading: Icon(
          r.isOverdue ? Icons.warning_amber : Icons.fact_check_outlined,
          color: r.isOverdue ? scheme.error : null,
        ),
        title: Text(
          showDevice
              ? '${r.device.name} (${r.device.deviceCode})'
              : '${r.recordType.labelOf(context)}: ${r.status.labelOf(context)}',
        ),
        subtitle: Text(
          [
            if (showDevice)
              context.l10n.lastResult(
                r.recordType.labelOf(context),
                r.status.labelOf(context),
              ),
            if (!showDevice)
              '${formatDate(r.performedAt)} - ${r.performedBy.name}',
            ?dueText,
          ].join('\n'),
        ),
        isThreeLine: true,
        trailing: onTap == null ? null : const Icon(Icons.edit_outlined),
        onTap:
            onTap ??
            (showDevice
                ? () => context.push(AppRoutes.devicePath(r.device.id))
                : null),
      ),
    );
  }
}

/// A maintenance record in a list.
class RecordTile extends StatelessWidget {
  const RecordTile({super.key, required this.record});
  final MaintenanceRecord record;

  @override
  Widget build(BuildContext context) {
    final r = record;
    return Card(
      child: ListTile(
        leading: const Icon(Icons.build_outlined),
        title: Text('${r.type.labelOf(context)} - ${r.performedBy.name}'),
        subtitle: Text(
          [
            formatDateTime(r.performedAt),
            ?r.ticketNumber,
            if (r.parts.isNotEmpty) context.l10n.partCount('${r.parts.length}'),
          ].join(' - '),
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => context.push(AppRoutes.maintenanceRecordPath(r.id)),
      ),
    );
  }
}
