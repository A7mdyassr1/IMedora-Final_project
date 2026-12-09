import 'dart:async';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/widgets/paged_list_view.dart';
import '../../../core/widgets/state_views.dart';
import '../../auth/presentation/auth_controller.dart';
import '../domain/ticket.dart';
import '../domain/ticket_workflow_repository.dart';
import 'ticket_tile.dart';
import 'tickets_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// Clinical staff: the tickets they reported. Technical staff: assigned to
/// me / queue (open and assigned) / reported by me. Engineers and
/// administrators also get a Triage tab: every ticket, with filters.
class TicketsScreen extends StatelessWidget {
  const TicketsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final isStaff = context.select<AuthController, bool>(
      (a) => a.user?.userRole.isTechnicalStaff ?? false,
    );
    final manages = context.select<AuthController, bool>(
      (a) => a.user?.userRole.canManage ?? false,
    );
    final fab = FloatingActionButton.extended(
      onPressed: () => context.push(AppRoutes.report),
      icon: const Icon(Icons.add),
      label: Text(context.l10n.reportProblem),
    );
    if (!isStaff) {
      return Scaffold(
        appBar: AppBar(title: Text(context.l10n.myTickets)),
        floatingActionButton: fab,
        body: const ReportedTicketsList(),
      );
    }
    final workflow = context.read<TicketWorkflowRepository>();
    return DefaultTabController(
      length: manages ? 4 : 3,
      child: Scaffold(
        appBar: AppBar(
          title: Text(context.l10n.tickets),
          bottom: TabBar(
            isScrollable: manages,
            tabs: [
              if (manages) Tab(text: context.l10n.triage),
              Tab(text: context.l10n.assignedToMe),
              Tab(text: context.l10n.queue),
              Tab(text: context.l10n.reported),
            ],
          ),
        ),
        body: TabBarView(
          children: [
            if (manages) const TriageList(),
            _CenteredList(
              child: PagedListView<Ticket>(
                load: (page, size) =>
                    workflow.getAssignedToMe(page: page, pageSize: size),
                itemBuilder: (_, t) => TicketTile(ticket: t),
                emptyIcon: Icons.assignment_turned_in_outlined,
                emptyMessage: context.l10n.noAssignedTakeOne,
              ),
            ),
            _CenteredList(
              child: PagedListView<Ticket>(
                load: (page, size) =>
                    workflow.getQueue(page: page, pageSize: size),
                itemBuilder: (_, t) => TicketTile(ticket: t),
                emptyIcon: Icons.inbox_outlined,
                emptyMessage: context.l10n.queueEmptyLong,
              ),
            ),
            const ReportedTicketsList(),
          ],
        ),
      ),
    );
  }
}

/// Every ticket the engineer / administrator can see (`GET /tickets`),
/// filtered by status, priority and a search.
class TriageList extends StatefulWidget {
  const TriageList({super.key});

  @override
  State<TriageList> createState() => _TriageListState();
}

class _TriageListState extends State<TriageList> {
  /// Default: what still needs someone (not resolved / closed / cancelled).
  final Set<TicketStatus> _statuses = {
    TicketStatus.open,
    TicketStatus.assigned,
    TicketStatus.inProgress,
    TicketStatus.waitingForParts,
  };
  final Set<TicketPriority> _priorities = {};
  String _query = '';
  Timer? _debounce;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  void _toggle<T>(Set<T> set, T value) =>
      setState(() => set.contains(value) ? set.remove(value) : set.add(value));

  @override
  Widget build(BuildContext context) {
    // 48 dp touch targets plus 4 dp around; taller with large text.
    final chipRow =
        16 + 40 * MediaQuery.textScalerOf(context).scale(1).clamp(1.0, 2.5);
    final workflow = context.read<TicketWorkflowRepository>();
    final statuses = TicketStatus.values.toList();
    final key = ValueKey(
      '${_statuses.map((s) => s.index).toList()..sort()}|'
      '${_priorities.map((p) => p.index).toList()..sort()}|$_query',
    );
    return _CenteredList(
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(
              AppSpacing.md,
              AppSpacing.md,
              AppSpacing.md,
              0,
            ),
            child: TextField(
              decoration: InputDecoration(
                prefixIcon: Icon(Icons.search),
                hintText: context.l10n.searchTickets,
                isDense: true,
              ),
              onChanged: (v) {
                _debounce?.cancel();
                _debounce = Timer(const Duration(milliseconds: 400), () {
                  if (mounted) setState(() => _query = v.trim());
                });
              },
            ),
          ),
          SizedBox(
            height: chipRow,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.md,
                vertical: AppSpacing.xs,
              ),
              children: [
                for (final s in statuses)
                  Padding(
                    padding: const EdgeInsetsDirectional.only(
                      end: AppSpacing.sm,
                    ),
                    child: FilterChip(
                      label: Text(s.labelOf(context)),
                      selected: _statuses.contains(s),
                      onSelected: (_) => _toggle(_statuses, s),
                    ),
                  ),
              ],
            ),
          ),
          SizedBox(
            height: chipRow,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.md,
                vertical: AppSpacing.xs,
              ),
              children: [
                for (final p in TicketPriority.values.reversed)
                  Padding(
                    padding: const EdgeInsetsDirectional.only(
                      end: AppSpacing.sm,
                    ),
                    child: FilterChip(
                      label: Text(p.labelOf(context)),
                      selected: _priorities.contains(p),
                      onSelected: (_) => _toggle(_priorities, p),
                    ),
                  ),
              ],
            ),
          ),
          Expanded(
            child: PagedListView<Ticket>(
              key: key,
              load: (page, size) => workflow.getTriage(
                statuses: _statuses.toList(),
                priorities: _priorities.toList(),
                query: _query,
                page: page,
                pageSize: size,
              ),
              itemBuilder: (_, t) => TicketTile(ticket: t),
              emptyIcon: Icons.filter_alt_off_outlined,
              emptyMessage: context.l10n.noTicketMatches,
            ),
          ),
        ],
      ),
    );
  }
}

class _CenteredList extends StatelessWidget {
  const _CenteredList({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.topCenter,
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 720),
      child: child,
    ),
  );
}

/// Tickets the signed-in user reported (shared [TicketsController]).
class ReportedTicketsList extends StatefulWidget {
  const ReportedTicketsList({super.key});

  @override
  State<ReportedTicketsList> createState() => _ReportedTicketsListState();
}

class _ReportedTicketsListState extends State<ReportedTicketsList> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<TicketsController>().ensureLoaded();
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.watch<TicketsController>();
    return switch (c.status) {
      LoadStatus.idle ||
      LoadStatus.loading => LoadingView(message: context.l10n.loadingTickets),
      LoadStatus.error => ErrorView(
        message: c.error ?? context.l10n.msgLoadTickets,
        onRetry: () => c.load(),
      ),
      LoadStatus.loaded =>
        c.tickets.isEmpty
            ? EmptyView(
                icon: Icons.confirmation_number_outlined,
                message: context.l10n.noTicketsFound,
              )
            : _CenteredList(
                child: RefreshIndicator(
                  onRefresh: () => c.load(silent: true),
                  child: ListView.builder(
                    padding: const EdgeInsets.fromLTRB(
                      AppSpacing.md,
                      AppSpacing.sm,
                      AppSpacing.md,
                      96,
                    ),
                    itemCount: c.tickets.length,
                    itemBuilder: (context, i) =>
                        TicketTile(ticket: c.tickets[i]),
                  ),
                ),
              ),
    };
  }
}
