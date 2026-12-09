import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/widgets/paged_list_view.dart';
import '../../quality/domain/quality.dart';
import '../domain/maintenance.dart';
import '../domain/maintenance_repository.dart';
import 'work_tiles.dart';
import '../../../l10n/l10n.dart';

/// Due work (read only): maintenance schedules due in the next 30 days or
/// overdue, and QA checks due in the next 30 days or overdue.
class DueWorkScreen extends StatelessWidget {
  const DueWorkScreen({super.key});

  static const windowDays = 30;

  @override
  Widget build(BuildContext context) {
    final maintenance = context.read<MaintenanceRepository>();
    final quality = context.read<QualityRepository>();
    final until = DateTime.now().add(const Duration(days: windowDays));
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: Text(context.l10n.dueWork),
          bottom: TabBar(
            tabs: [
              Tab(text: context.l10n.maintenance),
              Tab(text: context.l10n.qaChecks),
            ],
          ),
        ),
        body: TabBarView(
          children: [
            PagedListView<MaintenanceSchedule>(
              load: (page, size) => maintenance.getDueSchedules(
                dueBefore: until,
                page: page,
                pageSize: size,
              ),
              itemBuilder: (_, s) => ScheduleTile(schedule: s),
              emptyIcon: Icons.event_available_outlined,
              emptyMessage: context.l10n.noMaintenanceDue('$windowDays'),
            ),
            PagedListView<QaRecord>(
              load: (page, size) => quality.getDueQa(
                withinDays: windowDays,
                page: page,
                pageSize: size,
              ),
              itemBuilder: (_, r) => QaTile(record: r),
              emptyIcon: Icons.fact_check_outlined,
              emptyMessage: context.l10n.noQaDue('$windowDays'),
            ),
          ],
        ),
      ),
    );
  }
}
