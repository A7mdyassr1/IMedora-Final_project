import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/utils/date_format.dart';
import '../../quality/domain/quality.dart';
import '../domain/maintenance.dart';

/// A maintenance schedule; tap to record the work for it.
class ScheduleTile extends StatelessWidget {
  const ScheduleTile({super.key, required this.schedule, this.showDevice = true});
  final MaintenanceSchedule schedule;
  final bool showDevice;

  @override
  Widget build(BuildContext context) {
    final s = schedule;
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: ListTile(
        leading: Icon(s.isOverdue ? Icons.warning_amber : Icons.event_outlined,
            color: s.isOverdue ? scheme.error : null),
        title: Text(showDevice
            ? '${s.device.name} (${s.device.deviceCode})'
            : '${s.type.label} maintenance'),
        subtitle: Text([
          if (showDevice) '${s.type.label} maintenance',
          '${s.isOverdue ? 'Overdue since' : 'Due'} ${formatDate(s.nextDueDate)}',
          'every ${s.frequencyDays} days',
        ].join(' - ')),
        trailing: const Icon(Icons.build_outlined),
        onTap: () => context.push(AppRoutes.recordWorkPath(
            deviceId: s.device.id, scheduleId: s.id, typeId: s.type.id)),
      ),
    );
  }
}

/// A QA check (due list or device list).
class QaTile extends StatelessWidget {
  const QaTile(
      {super.key, required this.record, this.showDevice = true, this.onTap});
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
            ? 'Overdue by ${-days} day(s)'
            : days == 0
                ? 'Due today'
                : 'Due in $days day(s)')
        : due != null
            ? 'Next due ${formatDate(due)}'
            : null;
    return Card(
      child: ListTile(
        leading: Icon(r.isOverdue ? Icons.warning_amber : Icons.fact_check_outlined,
            color: r.isOverdue ? scheme.error : null),
        title: Text(showDevice
            ? '${r.device.name} (${r.device.deviceCode})'
            : '${r.recordType.label}: ${r.status.label}'),
        subtitle: Text([
          if (showDevice) '${r.recordType.label} - last result ${r.status.label}',
          if (!showDevice) '${formatDate(r.performedAt)} - ${r.performedBy.name}',
          ?dueText,
        ].join('\n')),
        isThreeLine: true,
        trailing: onTap == null ? null : const Icon(Icons.edit_outlined),
        onTap: onTap ??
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
        title: Text('${r.type.label} - ${r.performedBy.name}'),
        subtitle: Text([
          formatDateTime(r.performedAt),
          ?r.ticketNumber,
          if (r.parts.isNotEmpty) '${r.parts.length} part(s)',
        ].join(' - ')),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => context.push(AppRoutes.maintenanceRecordPath(r.id)),
      ),
    );
  }
}
