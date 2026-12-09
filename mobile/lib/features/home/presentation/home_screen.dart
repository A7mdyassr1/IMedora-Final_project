import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/widgets/state_views.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../tickets/domain/ticket.dart';
import '../../tickets/presentation/ticket_tile.dart';
import '../../notifications/presentation/notification_tile.dart';
import '../../notifications/presentation/notifications_controller.dart';
import '../../tickets/presentation/tickets_controller.dart';
import 'staff_home_sections.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  String _greeting(BuildContext context) {
    final h = DateTime.now().hour;
    if (h < 12) return context.l10n.goodMorning;
    if (h < 18) return context.l10n.goodAfternoon;
    return context.l10n.goodEvening;
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthController>().user;
    final isStaff = user?.userRole.isTechnicalStaff ?? false;
    final manages = user?.userRole.canManage ?? false;
    final theme = Theme.of(context);
    final columns = MediaQuery.sizeOf(context).width >= 720 ? 4 : 2;

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 900),
            child: ListView(
              padding: const EdgeInsets.all(20),
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            _greeting(context),
                            style: theme.textTheme.bodyLarge?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                          Text(
                            user?.fullName ?? '',
                            style: theme.textTheme.headlineSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ],
                      ),
                    ),
                    // Clinical users have no Devices tab: browse from here.
                    if (!isStaff)
                      IconButton(
                        tooltip: context.l10n.browseDevices,
                        icon: const Icon(Icons.manage_search),
                        onPressed: () => context.go(AppRoutes.devices),
                      ),
                    const _NotificationBell(),
                  ],
                ),
                const SizedBox(height: AppSpacing.xs),
                Row(
                  children: [
                    Icon(
                      Icons.local_hospital_outlined,
                      size: 16,
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                    const SizedBox(width: AppSpacing.sm),
                    Expanded(
                      child: Text(
                        [user?.hospitalName, user?.departmentName]
                            .whereType<String>()
                            .where((s) => s.isNotEmpty)
                            .join(' - '),
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.xl),
                _SectionHeader(title: context.l10n.quickActions),
                GridView.count(
                  crossAxisCount: columns,
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  mainAxisSpacing: 12,
                  crossAxisSpacing: 12,
                  // 1.3 (was 1.5): leaves room for a two-line label, so a
                  // card no longer overflows on narrow cards or large text.
                  // Taller cards when the text is larger.
                  childAspectRatio:
                      1.3 /
                      MediaQuery.textScalerOf(context).scale(1).clamp(1.0, 2.0),
                  children: [
                    _QuickActionCard(
                      icon: Icons.qr_code_scanner,
                      label: context.l10n.scanDevice,
                      onTap: () => context.push(AppRoutes.scan),
                    ),
                    _QuickActionCard(
                      icon: Icons.report_problem_outlined,
                      label: context.l10n.reportProblem,
                      onTap: () => context.push(AppRoutes.report),
                    ),
                    if (isStaff) ...[
                      _QuickActionCard(
                        icon: Icons.medical_services_outlined,
                        label: context.l10n.navDevices,
                        onTap: () => context.go(AppRoutes.devices),
                      ),
                      _QuickActionCard(
                        icon: Icons.event_note_outlined,
                        label: context.l10n.dueWork,
                        onTap: () => context.push(AppRoutes.dueWork),
                      ),
                      _QuickActionCard(
                        icon: Icons.inbox_outlined,
                        label: context.l10n.ticketQueue,
                        onTap: () => context.go(AppRoutes.tickets),
                      ),
                    ] else
                      _QuickActionCard(
                        icon: Icons.confirmation_number_outlined,
                        label: context.l10n.myTickets,
                        onTap: () => context.go(AppRoutes.tickets),
                      ),
                    _QuickActionCard(
                      icon: Icons.smart_toy_outlined,
                      label: context.l10n.aiAssistant,
                      onTap: () => context.go(AppRoutes.ai),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.xl),
                if (manages) ...[
                  _SectionHeader(
                    title: context.l10n.needsTriage,
                    actionLabel: context.l10n.triage,
                    onAction: () => context.go(AppRoutes.tickets),
                  ),
                  StaffTicketsPreview(
                    load: (w) => w.getTriage(
                      statuses: const [TicketStatus.open],
                      pageSize: 3,
                    ),
                    emptyMessage: context.l10n.noTriage,
                  ),
                  const SizedBox(height: AppSpacing.xl),
                ],
                if (isStaff) ...[
                  _SectionHeader(
                    title: context.l10n.assignedToMe,
                    actionLabel: context.l10n.seeAll,
                    onAction: () => context.go(AppRoutes.tickets),
                  ),
                  StaffTicketsPreview(
                    load: (w) => w.getAssignedToMe(pageSize: 3),
                    emptyMessage: context.l10n.noAssigned,
                  ),
                  const SizedBox(height: AppSpacing.xl),
                  _SectionHeader(
                    title: context.l10n.ticketQueue,
                    actionLabel: context.l10n.seeAll,
                    onAction: () => context.go(AppRoutes.tickets),
                  ),
                  StaffTicketsPreview(
                    load: (w) => w.getQueue(pageSize: 3),
                    emptyMessage: context.l10n.queueEmpty,
                  ),
                  const SizedBox(height: AppSpacing.xl),
                  _SectionHeader(
                    title: context.l10n.dueWork,
                    actionLabel: context.l10n.open,
                    onAction: () => context.push(AppRoutes.dueWork),
                  ),
                  const DueWorkSummary(),
                  const SizedBox(height: AppSpacing.xl),
                ],
                _SectionHeader(
                  title: isStaff
                      ? context.l10n.ticketsIReported
                      : context.l10n.recentTickets,
                  actionLabel: context.l10n.seeAll,
                  onAction: () => context.go(AppRoutes.tickets),
                ),
                const _RecentTicketsSection(),
                const SizedBox(height: AppSpacing.xl),
                _SectionHeader(
                  title: context.l10n.notifications,
                  actionLabel: context.l10n.seeAll,
                  onAction: () => context.push(AppRoutes.notifications),
                ),
                const _NotificationsPreview(),
                const SizedBox(height: AppSpacing.lg),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _SectionHeader extends StatelessWidget {
  const _SectionHeader({required this.title, this.actionLabel, this.onAction});
  final String title;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Row(
        children: [
          Expanded(
            child: Text(
              title,
              style: Theme.of(context).textTheme.titleMedium
                  ?.copyWith(fontWeight: FontWeight.w600),
            ),
          ),
          if (actionLabel != null)
            TextButton(onPressed: onAction, child: Text(actionLabel!)),
        ],
      ),
    );
  }
}

class _QuickActionCard extends StatelessWidget {
  const _QuickActionCard({
    required this.icon,
    required this.label,
    required this.onTap,
  });
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.md),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Container(
                padding: const EdgeInsets.all(AppSpacing.md),
                decoration: BoxDecoration(
                  color: scheme.primaryContainer,
                  shape: BoxShape.circle,
                ),
                child: Icon(icon, color: scheme.onPrimaryContainer),
              ),
              const SizedBox(height: AppSpacing.sm),
              Flexible(
                child: Text(
                  label,
                  textAlign: TextAlign.center,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.titleSmall,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _InfoCard extends StatelessWidget {
  const _InfoCard({required this.icon, required this.message});
  final IconData icon;
  final String message;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Row(
          children: [
            Icon(icon, color: scheme.onSurfaceVariant),
            const SizedBox(width: AppSpacing.md),
            Expanded(
              child: Text(
                message,
                style: TextStyle(color: scheme.onSurfaceVariant),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _RecentTicketsSection extends StatefulWidget {
  const _RecentTicketsSection();

  @override
  State<_RecentTicketsSection> createState() => _RecentTicketsSectionState();
}

class _RecentTicketsSectionState extends State<_RecentTicketsSection> {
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
    switch (c.status) {
      case LoadStatus.idle:
      case LoadStatus.loading:
        return Padding(
          padding: EdgeInsets.symmetric(vertical: AppSpacing.lg),
          child: LoadingView(message: context.l10n.loadingTickets),
        );
      case LoadStatus.error:
        return ErrorView(
          message: c.error ?? context.l10n.msgLoadTickets,
          onRetry: () => c.load(),
        );
      case LoadStatus.loaded:
        if (c.tickets.isEmpty) {
          return _InfoCard(
            icon: Icons.confirmation_number_outlined,
            message: context.l10n.noTicketsYet,
          );
        }
        return Column(
          children: [for (final t in c.tickets.take(3)) TicketTile(ticket: t)],
        );
    }
  }
}

class _NotificationBell extends StatelessWidget {
  const _NotificationBell();

  @override
  Widget build(BuildContext context) {
    final unread = context.watch<NotificationsController>().unreadCount;
    return IconButton(
      tooltip: unread > 0
          ? context.l10n.notificationsUnread('$unread')
          : context.l10n.notifications,
      onPressed: () => context.push(AppRoutes.notifications),
      icon: Badge(
        isLabelVisible: unread > 0,
        label: Text(unread > 99 ? '99+' : '$unread'),
        child: const Icon(Icons.notifications_outlined),
      ),
    );
  }
}

class _NotificationsPreview extends StatefulWidget {
  const _NotificationsPreview();

  @override
  State<_NotificationsPreview> createState() => _NotificationsPreviewState();
}

class _NotificationsPreviewState extends State<_NotificationsPreview> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<NotificationsController>().ensureLoaded();
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.watch<NotificationsController>();
    switch (c.status) {
      case LoadStatus.idle:
      case LoadStatus.loading:
        return Padding(
          padding: EdgeInsets.symmetric(vertical: AppSpacing.lg),
          child: LoadingView(message: context.l10n.loadingNotifications),
        );
      case LoadStatus.error:
        return ErrorView(
          message: c.error ?? context.l10n.msgLoadNotifications,
          onRetry: () => c.load(),
        );
      case LoadStatus.loaded:
        if (c.items.isEmpty) {
          return const _InfoCard(
            icon: Icons.notifications_none,
            message: "You're all caught up.",
          );
        }
        return Card(
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              for (final n in c.items.take(3))
                NotificationTile(notification: n),
            ],
          ),
        );
    }
  }
}
