import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../../core/routing/app_router.dart';
import '../../maintenance/domain/maintenance_repository.dart';
import '../../quality/domain/quality.dart';
import '../../tickets/domain/ticket.dart';
import '../../tickets/domain/ticket_workflow_repository.dart';
import '../../tickets/presentation/ticket_tile.dart';
import '../../tickets/presentation/tickets_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// The first few tickets of a technical staff list (assigned / queue).
class StaffTicketsPreview extends StatefulWidget {
  const StaffTicketsPreview({
    super.key,
    required this.load,
    required this.emptyMessage,
  });
  final Future<PagedResult<Ticket>> Function(TicketWorkflowRepository) load;
  final String emptyMessage;

  @override
  State<StaffTicketsPreview> createState() => _StaffTicketsPreviewState();
}

class _StaffTicketsPreviewState extends State<StaffTicketsPreview> {
  late Future<PagedResult<Ticket>> _future = _fetch();
  List<Ticket>? _seen;

  Future<PagedResult<Ticket>> _fetch() =>
      widget.load(context.read<TicketWorkflowRepository>());

  // A block body: a setState callback must not return the Future.
  // `ignore`: a failure before the FutureBuilder listens (next frame) is not
  // an uncaught error; the FutureBuilder still receives and shows it.
  void _retry() => setState(() {
    _future = _fetch()..ignore();
  });

  @override
  Widget build(BuildContext context) {
    // Every ticket action reloads [TicketsController] (a new list): refetch
    // then too, so the preview is never stale after taking or leaving a
    // ticket. `select` in build: the standard, teardown-safe dependency.
    final v = context.select<TicketsController, List<Ticket>>((c) => c.tickets);
    if (_seen != null && !identical(v, _seen)) _future = _fetch();
    _seen = v;
    return FutureBuilder<PagedResult<Ticket>>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Padding(
            padding: EdgeInsets.symmetric(vertical: AppSpacing.lg),
            child: Center(child: CircularProgressIndicator()),
          );
        }
        if (snap.hasError) {
          final e = snap.error;
          return _Line(
            icon: Icons.error_outline,
            text: e is Failure ? e.message : context.l10n.msgLoadTickets,
            action: TextButton(
              onPressed: _retry,
              child: Text(context.l10n.retry),
            ),
          );
        }
        final page = snap.data!;
        if (page.items.isEmpty) {
          return _Line(icon: Icons.check, text: widget.emptyMessage);
        }
        return Column(
          children: [
            for (final t in page.items) TicketTile(ticket: t),
            if (page.total > page.items.length)
              Align(
                alignment: AlignmentDirectional.centerEnd,
                child: Text(
                  context.l10n.inTotal('${page.total}'),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
          ],
        );
      },
    );
  }
}

/// Counts of overdue / upcoming maintenance and QA checks (30 days).
class DueWorkSummary extends StatefulWidget {
  const DueWorkSummary({super.key});

  @override
  State<DueWorkSummary> createState() => _DueWorkSummaryState();
}

class _DueWorkSummaryState extends State<DueWorkSummary> {
  late final Future<(int, int, int)> _future = () async {
    final m = context.read<MaintenanceRepository>();
    final q = context.read<QualityRepository>();
    final until = DateTime.now().add(const Duration(days: 30));
    final results = await Future.wait([
      m.getDueSchedules(overdueOnly: true, pageSize: 1).then((p) => p.total),
      m.getDueSchedules(dueBefore: until, pageSize: 1).then((p) => p.total),
      q.getDueQa(withinDays: 30, pageSize: 1).then((p) => p.total),
    ]);
    return (results[0], results[1], results[2]);
  }();

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<(int, int, int)>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const LinearProgressIndicator();
        }
        if (snap.hasError) {
          final e = snap.error;
          return _Line(
            icon: Icons.error_outline,
            text: e is Failure ? e.message : context.l10n.loadDueWorkFailed,
          );
        }
        final (overdue, maintenance, qa) = snap.data!;
        return Card(
          child: InkWell(
            onTap: () => context.push(AppRoutes.dueWork),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Row(
                children: [
                  Expanded(
                    child: _Count(
                      value: overdue,
                      label: context.l10n.overdueMaintenance,
                      alert: overdue > 0,
                    ),
                  ),
                  Expanded(
                    child: _Count(
                      value: maintenance,
                      label: context.l10n.maintenanceDue30,
                    ),
                  ),
                  Expanded(
                    child: _Count(value: qa, label: context.l10n.qaDue30),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

class _Count extends StatelessWidget {
  const _Count({required this.value, required this.label, this.alert = false});
  final int value;
  final String label;
  final bool alert;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      children: [
        Text(
          '$value',
          style: theme.textTheme.headlineSmall?.copyWith(
            fontWeight: FontWeight.w700,
            color: alert ? theme.colorScheme.error : null,
          ),
        ),
        Text(
          label,
          textAlign: TextAlign.center,
          style: theme.textTheme.bodySmall,
        ),
      ],
    );
  }
}

class _Line extends StatelessWidget {
  const _Line({required this.icon, required this.text, this.action});
  final IconData icon;
  final String text;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: ListTile(
        leading: Icon(icon, color: scheme.onSurfaceVariant),
        title: Text(text),
        trailing: action,
      ),
    );
  }
}
