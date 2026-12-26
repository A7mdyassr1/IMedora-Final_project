import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../../../core/auth/user_role.dart';
import '../../../core/errors/failures.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/authenticated_image.dart';
import '../../../core/widgets/state_views.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../maintenance/domain/maintenance.dart';
import '../../maintenance/domain/maintenance_repository.dart';
import '../domain/ticket.dart';
import '../domain/ticket_actions.dart';
import '../domain/ticket_repository.dart';
import '../domain/ticket_workflow_repository.dart';
import 'staff_picker_sheet.dart';
import 'ticket_badges.dart';
import 'tickets_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';
import '../../../l10n/ticket_timeline.dart';

/// Ticket details with the actions the signed-in user may take
/// ([TicketActions], approved prompt §6.2). The server still decides: every
/// action handles 403 / 404 / 409 and reloads the ticket afterwards.
class TicketDetailsScreen extends StatefulWidget {
  const TicketDetailsScreen({super.key, required this.ticketId});
  final String ticketId;

  @override
  State<TicketDetailsScreen> createState() => _TicketDetailsScreenState();
}

class _TicketDetailsScreenState extends State<TicketDetailsScreen> {
  late Future<Ticket> _future;
  bool _busy = false;

  /// Bumped after every change so the work-records section reloads.
  int _version = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  void _load() {
    _future = context.read<TicketRepository>().getTicketById(widget.ticketId);
    _version++;
  }

  void _reload() => setState(_load);

  /// Runs one write ONCE (never retried). On success shows the returned
  /// ticket; on 403 / 409 shows the server's message and reloads.
  Future<void> _run(
    Future<Ticket> Function() action, {
    required String success,
    Ticket? ticket,
  }) async {
    final tickets = context.read<TicketsController?>();
    final messenger = ScaffoldMessenger.of(context);
    final l10n = context.l10n;
    setState(() => _busy = true);
    try {
      final updated = await action();
      if (!mounted) return;
      setState(() {
        _busy = false;
        _future = Future.value(updated);
        _version++;
      });
      messenger.showSnackBar(SnackBar(content: Text(success)));
      tickets?.load(silent: true);
    } on Failure catch (f) {
      if (!mounted) return;
      setState(() => _busy = false);
      final needsRecord = f.code == 'maintenance_record_required';
      messenger.showSnackBar(
        SnackBar(
          content: Text(l10n.msg(f.message)),
          action: needsRecord && ticket != null
              ? SnackBarAction(
                  label: l10n.recordWork,
                  onPressed: () => _recordWork(ticket),
                )
              : null,
        ),
      );
      if (f is ForbiddenFailure ||
          f is ConflictFailure ||
          f is NotFoundFailure) {
        _reload();
        tickets?.load(silent: true);
      }
    } catch (_) {
      if (!mounted) return;
      setState(() => _busy = false);
      messenger.showSnackBar(SnackBar(content: Text(l10n.somethingWrongShort)));
    }
  }

  Future<bool> _confirm(String title, String message, String action) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(c).pop(false),
            child: Text(context.l10n.back),
          ),
          FilledButton(
            onPressed: () => Navigator.of(c).pop(true),
            child: Text(action),
          ),
        ],
      ),
    );
    return ok == true && mounted;
  }

  Future<void> _cancel(Ticket ticket) async {
    if (!await _confirm(
      context.l10n.cancelTicketQuestion,
      context.l10n.cancelTicketBody(ticket.number),
      context.l10n.cancelTicket,
    )) {
      return;
    }
    if (!mounted) return;
    final repo = context.read<TicketRepository>();
    await _run(
      () => repo.cancelTicket(ticket.id),
      success: context.l10n.ticketCancelled,
    );
  }

  Future<void> _take(Ticket t, String userId) {
    final repo = context.read<TicketWorkflowRepository>();
    return _run(
      () => repo.assign(t.id, userId),
      success: context.l10n.youTook(t.number),
    );
  }

  Future<void> _leave(Ticket t, String userId) async {
    if (!await _confirm(
      context.l10n.leaveTicketQuestion,
      context.l10n.leaveTicketBody(t.number),
      context.l10n.leave,
    )) {
      return;
    }
    if (!mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(
      () => repo.unassign(t.id, userId),
      success: context.l10n.youLeft(t.number),
    );
  }

  Future<void> _assignOther(Ticket t) async {
    final person = await showStaffPicker(
      context,
      hospitalId: t.hospitalId,
      exclude: {
        for (final a in t.assignees)
          if (a.id != null) a.id!,
      },
    );
    if (person == null || !mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(
      () => repo.assign(t.id, person.id),
      success: context.l10n.personAssigned(person.fullName, t.number),
    );
  }

  Future<void> _unassignOther(Ticket t) async {
    final who = await showModalBottomSheet<TicketAssignee>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(title: Text(context.l10n.removeFromTicket)),
            for (final a in t.assignees)
              ListTile(
                leading: const Icon(Icons.person_remove_outlined),
                title: Text(a.name),
                subtitle: Text(a.role.replaceAll('_', ' ')),
                onTap: () => Navigator.of(c).pop(a),
              ),
          ],
        ),
      ),
    );
    if (who == null || who.id == null || !mounted) return;
    if (!await _confirm(
      context.l10n.unassignQuestion(who.name),
      context.l10n.unassignBody(who.name, t.number),
      context.l10n.unassign,
    )) {
      return;
    }
    if (!mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(
      () => repo.unassign(t.id, who.id!),
      success: context.l10n.personUnassigned(who.name),
    );
  }

  Future<void> _priority(Ticket t) async {
    final picked = await showDialog<TicketPriority>(
      context: context,
      builder: (c) => SimpleDialog(
        title: Text(context.l10n.priority),
        children: [
          for (final p in TicketPriority.values)
            SimpleDialogOption(
              onPressed: () => Navigator.of(c).pop(p),
              child: Row(
                children: [
                  Icon(
                    p == t.priority
                        ? Icons.radio_button_checked
                        : Icons.radio_button_unchecked,
                  ),
                  const SizedBox(width: AppSpacing.md),
                  Text(p.labelOf(context)),
                ],
              ),
            ),
        ],
      ),
    );
    if (picked == null || picked == t.priority || !mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(
      () => repo.changePriority(t.id, picked),
      success: context.l10n.priorityChanged(picked.labelOf(context)),
    );
  }

  Future<void> _close(Ticket t) async {
    if (!await _confirm(
      context.l10n.closeTicketQuestion,
      context.l10n.closeTicketBody(t.number),
      context.l10n.close,
    )) {
      return;
    }
    await _status(t, TicketStatus.closed);
  }

  Future<void> _reopen(Ticket t) async {
    if (!await _confirm(
      context.l10n.reopenQuestion,
      context.l10n.reopenBody(t.number),
      context.l10n.reopen,
    )) {
      return;
    }
    await _status(t, TicketStatus.inProgress);
  }

  Future<void> _status(Ticket t, TicketStatus to) {
    final repo = context.read<TicketWorkflowRepository>();
    return _run(
      () => repo.changeStatus(t.id, to),
      success: context.l10n.statusChanged(to.labelOf(context)),
      ticket: t,
    );
  }

  Future<void> _resolve(Ticket t) async {
    final maintenance = context.read<MaintenanceRepository>();
    setState(() => _busy = true);
    var hasRecord = true; // unknown: let the server decide
    try {
      hasRecord =
          (await maintenance.listRecords(ticketId: t.id, pageSize: 1)).total >
          0;
    } catch (_) {}
    if (!mounted) return;
    setState(() => _busy = false);
    if (!hasRecord) {
      if (await _confirm(
        context.l10n.recordWorkFirst,
        context.l10n.recordWorkFirstBody,
        context.l10n.recordWork,
      )) {
        await _recordWork(t);
      }
      return;
    }
    if (!await _confirm(
      context.l10n.resolveQuestion,
      context.l10n.resolveBody(t.number),
      context.l10n.resolve,
    )) {
      return;
    }
    await _status(t, TicketStatus.resolved);
  }

  Future<void> _recordWork(Ticket t) async {
    await context.push(
      AppRoutes.recordWorkPath(deviceId: t.deviceId, ticketId: t.id),
    );
    if (mounted) _reload();
  }

  Future<void> _addPhoto(Ticket t) async {
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.photo_camera_outlined),
              title: Text(context.l10n.takePhoto),
              onTap: () => Navigator.of(c).pop(ImageSource.camera),
            ),
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: Text(context.l10n.chooseFromGallery),
              onTap: () => Navigator.of(c).pop(ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (source == null || !mounted) return;
    final XFile? file;
    try {
      file = await ImagePicker().pickImage(
        source: source,
        maxWidth: 1600,
        imageQuality: 80,
      );
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(context.l10n.cameraFailed)));
      }
      return;
    }
    if (file == null || !mounted) return;
    final repo = context.read<TicketRepository>();
    final path = file.path;
    await _run(() async {
      await repo.uploadTicketPhoto(t.id, path);
      return repo.getTicketById(t.id);
    }, success: context.l10n.photoAdded);
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final user = auth.user;
    final role = user?.userRole ?? UserRole.unknown;
    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.ticket)),
      body: FutureBuilder<Ticket>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return LoadingView(message: context.l10n.loadingTicket);
          }
          if (snap.hasError) {
            final e = snap.error;
            if (e is NotFoundFailure) {
              return EmptyView(
                icon: Icons.search_off,
                message: context.l10n.ticketNotFound,
              );
            }
            return ErrorView(
              message: e is Failure ? e.message : context.l10n.loadTicketFailed,
              onRetry: _reload,
            );
          }
          final t = snap.data!;
          final a = TicketActions.compute(
            t,
            userId: user?.id,
            role: role,
            hospitalId: user?.hospitalId,
          );
          final me = user?.id;
          return _TicketBody(
            ticket: t,
            cancelling: _busy,
            onCancel: a.cancel ? () => _cancel(t) : null,
            actions: !a.hasWorkActions && !a.addPhoto
                ? null
                : _ActionBar(
                    busy: _busy,
                    children: [
                      if (a.take && me != null)
                        _Action(
                          Icons.pan_tool_outlined,
                          context.l10n.takeTicket,
                          () => _take(t, me),
                          primary: true,
                        ),
                      if (a.start)
                        _Action(
                          Icons.play_arrow,
                          context.l10n.startWork,
                          () => _status(t, TicketStatus.inProgress),
                          primary: true,
                        ),
                      if (a.resume)
                        _Action(
                          Icons.play_arrow,
                          context.l10n.resumeWork,
                          () => _status(t, TicketStatus.inProgress),
                          primary: true,
                        ),
                      if (a.recordWork)
                        _Action(
                          Icons.build_outlined,
                          context.l10n.recordWork,
                          () => _recordWork(t),
                        ),
                      if (a.waitForParts)
                        _Action(
                          Icons.hourglass_empty,
                          context.l10n.waitingForParts,
                          () => _status(t, TicketStatus.waitingForParts),
                        ),
                      if (a.resolve)
                        _Action(
                          Icons.check_circle_outline,
                          context.l10n.resolve,
                          () => _resolve(t),
                        ),
                      if (a.addPhoto)
                        _Action(
                          Icons.add_a_photo_outlined,
                          context.l10n.addPhoto,
                          () => _addPhoto(t),
                        ),
                      if (a.close)
                        _Action(
                          Icons.task_alt,
                          context.l10n.closeTicket,
                          () => _close(t),
                          primary: true,
                        ),
                      if (a.reopen)
                        _Action(
                          Icons.replay,
                          context.l10n.reopen,
                          () => _reopen(t),
                        ),
                      if (a.assignOthers)
                        _Action(
                          Icons.person_add_alt_1_outlined,
                          context.l10n.assignStaff,
                          () => _assignOther(t),
                        ),
                      if (a.unassignOthers)
                        _Action(
                          Icons.person_remove_outlined,
                          context.l10n.unassign,
                          () => _unassignOther(t),
                        ),
                      if (a.changePriority)
                        _Action(
                          Icons.flag_outlined,
                          context.l10n.priority,
                          () => _priority(t),
                        ),
                      if (a.leave && me != null && !a.unassignOthers)
                        _Action(
                          Icons.logout,
                          context.l10n.leaveTicket,
                          () => _leave(t, me),
                        ),
                    ],
                  ),
            records: role.isTechnicalStaff
                ? _TicketRecords(key: ValueKey(_version), ticketId: t.id)
                : null,
          );
        },
      ),
    );
  }
}

class _Action {
  const _Action(this.icon, this.label, this.onPressed, {this.primary = false});
  final IconData icon;
  final String label;
  final VoidCallback onPressed;
  final bool primary;
}

class _ActionBar extends StatelessWidget {
  const _ActionBar({required this.busy, required this.children});
  final bool busy;
  final List<_Action> children;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final a in children)
              a.primary
                  ? FilledButton.icon(
                      onPressed: busy ? null : a.onPressed,
                      icon: Icon(a.icon),
                      label: Text(a.label),
                    )
                  : OutlinedButton.icon(
                      onPressed: busy ? null : a.onPressed,
                      icon: Icon(a.icon),
                      label: Text(a.label),
                    ),
            if (busy)
              const Padding(
                padding: EdgeInsets.all(AppSpacing.sm),
                child: SizedBox(
                  width: 20,
                  height: 20,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// Maintenance records linked to the ticket (technical staff).
class _TicketRecords extends StatefulWidget {
  const _TicketRecords({super.key, required this.ticketId});
  final String ticketId;

  @override
  State<_TicketRecords> createState() => _TicketRecordsState();
}

class _TicketRecordsState extends State<_TicketRecords> {
  late final Future<List<MaintenanceRecord>> _future = context
      .read<MaintenanceRepository>()
      .listRecords(ticketId: widget.ticketId, pageSize: 50)
      .then((p) => p.items);

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _SectionTitle(context.l10n.workRecords),
            FutureBuilder<List<MaintenanceRecord>>(
              future: _future,
              builder: (context, snap) {
                if (snap.connectionState != ConnectionState.done) {
                  return const LinearProgressIndicator();
                }
                if (snap.hasError) {
                  final e = snap.error;
                  return Text(
                    e is Failure ? e.message : context.l10n.loadRecordsFailed,
                  );
                }
                final list = snap.data!;
                if (list.isEmpty) {
                  return Text(
                    context.l10n.noWorkYet,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  );
                }
                return Column(
                  children: [
                    for (final r in list)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        leading: const Icon(Icons.build_outlined),
                        title: Text(
                          '${r.type.labelOf(context)} - ${r.performedBy.name}',
                        ),
                        subtitle: Text(
                          '${formatDateTime(r.performedAt)}'
                          '${r.parts.isEmpty ? '' : context.l10n.partsCount('${r.parts.length}')}',
                        ),
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () =>
                            context.push(AppRoutes.maintenanceRecordPath(r.id)),
                      ),
                  ],
                );
              },
            ),
          ],
        ),
      ),
    );
  }
}

class _TicketBody extends StatelessWidget {
  const _TicketBody({
    required this.ticket,
    required this.cancelling,
    required this.onCancel,
    this.actions,
    this.records,
  });
  final Ticket ticket;
  final bool cancelling;
  final VoidCallback? onCancel;
  final Widget? actions;
  final Widget? records;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final updates = [...ticket.updates]..sort((a, b) => b.at.compareTo(a.at));

    return ListView(
      padding: const EdgeInsets.all(AppSpacing.lg),
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                // Header: id, status, priority, created date
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          ticket.number,
                          style: theme.textTheme.titleLarge?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.xs),
                        Text(
                          context.l10n.reportedAt(
                            formatDateTime(ticket.createdAt),
                          ),
                          style: theme.textTheme.bodyMedium?.copyWith(
                            color: scheme.onSurfaceVariant,
                          ),
                        ),
                        if (ticket.resolvedAt != null)
                          Text(
                            context.l10n.resolvedAt(
                              formatDateTime(ticket.resolvedAt!),
                            ),
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: scheme.onSurfaceVariant,
                            ),
                          ),
                        const SizedBox(height: AppSpacing.md),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            TicketStatusChip(status: ticket.status),
                            TicketPriorityChip(priority: ticket.priority),
                          ],
                        ),
                        if (ticket.reportedBy case final r?) ...[
                          const SizedBox(height: AppSpacing.md),
                          Text(
                            context.l10n.reportedBy(r.name),
                            style: theme.textTheme.bodyMedium,
                          ),
                        ],
                        if (ticket.assignees.isNotEmpty) ...[
                          const SizedBox(height: AppSpacing.xs),
                          Text(
                            context.l10n.assignedToNames(
                              ticket.assignees.map((a) => a.name).join(', '),
                            ),
                            style: theme.textTheme.bodyMedium,
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                if (actions case final bar?) ...[
                  bar,
                  const SizedBox(height: AppSpacing.md),
                ],
                // Device (tap to open its overview)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.monitor_heart_outlined),
                    title: Text(ticket.deviceName),
                    subtitle: Text(
                      context.l10n.deviceCodeLine(ticket.deviceCode),
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () =>
                        context.push(AppRoutes.devicePath(ticket.deviceId)),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                // Problem
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _SectionTitle(context.l10n.problem),
                        Text(
                          ticket.category.labelOf(context),
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: scheme.primary,
                          ),
                        ),
                        const SizedBox(height: AppSpacing.sm),
                        Text(
                          ticket.description,
                          style: theme.textTheme.bodyLarge,
                        ),
                      ],
                    ),
                  ),
                ),
                if (ticket.attachments.isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.md),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(AppSpacing.lg),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          _SectionTitle(context.l10n.attachments),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: [
                              for (final a in ticket.attachments)
                                _AttachmentThumb(attachment: a),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: AppSpacing.md),
                if (records case final r?) ...[
                  r,
                  const SizedBox(height: AppSpacing.md),
                ],
                // Updates / history (newest first)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _SectionTitle(context.l10n.updates),
                        if (updates.isEmpty)
                          Text(
                            context.l10n.noUpdates,
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: scheme.onSurfaceVariant,
                            ),
                          )
                        else
                          for (var i = 0; i < updates.length; i++)
                            _UpdateRow(
                              update: updates[i],
                              isFirst: i == 0,
                              isLast: i == updates.length - 1,
                            ),
                      ],
                    ),
                  ),
                ),
                if (onCancel != null) ...[
                  const SizedBox(height: AppSpacing.lg),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                      foregroundColor: scheme.error,
                      minimumSize: const Size.fromHeight(48),
                    ),
                    icon: cancelling
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.cancel_outlined),
                    label: Text(context.l10n.cancelTicket),
                    onPressed: cancelling ? null : onCancel,
                  ),
                ],
                if (records == null) ...[
                  const SizedBox(height: AppSpacing.lg),
                  Text(
                    context.l10n.followTicket,
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
                ],
                const SizedBox(height: AppSpacing.lg),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Text(
        text,
        style: Theme.of(context).textTheme.titleSmall
            ?.copyWith(fontWeight: FontWeight.w700),
      ),
    );
  }
}

class _UpdateRow extends StatelessWidget {
  const _UpdateRow({
    required this.update,
    required this.isFirst,
    required this.isLast,
  });
  final TicketUpdate update;
  final bool isFirst;
  final bool isLast;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            width: 20,
            child: Column(
              children: [
                const SizedBox(height: AppSpacing.xs),
                Container(
                  width: 12,
                  height: 12,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: isFirst ? scheme.primary : scheme.outlineVariant,
                  ),
                ),
                if (!isLast)
                  Expanded(
                    child: Container(width: 2, color: scheme.outlineVariant),
                  ),
              ],
            ),
          ),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: isLast ? 0 : AppSpacing.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    update.status.labelOf(context),
                    style: theme.textTheme.titleSmall?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(ticketTimelineText(context, update),
                      style: theme.textTheme.bodyMedium),
                  const SizedBox(height: 2),
                  Text(
                    formatDateTime(update.at),
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: scheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _AttachmentThumb extends StatelessWidget {
  const _AttachmentThumb({required this.attachment});
  final TicketAttachment attachment;

  void _open(BuildContext context) {
    showDialog<void>(
      context: context,
      builder: (dialogContext) => Dialog(
        child: Stack(
          children: [
            SizedBox(
              height: MediaQuery.sizeOf(dialogContext).height * 0.6,
              child: InteractiveViewer(
                child: Center(
                  child: AuthenticatedImage(
                    url: attachment.fileUrl,
                    fit: BoxFit.contain,
                  ),
                ),
              ),
            ),
            PositionedDirectional(
              top: 4,
              end: 4,
              child: IconButton(
                tooltip: context.l10n.close,
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.of(dialogContext).pop(),
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: context.l10n.openPhoto(attachment.fileName),
      child: InkWell(
        onTap: () => _open(context),
        borderRadius: BorderRadius.circular(AppRadius.input),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(AppRadius.input),
          child: SizedBox(
            width: 84,
            height: 84,
            child: AuthenticatedImage(
              url: attachment.fileUrl,
              fit: BoxFit.cover,
            ),
          ),
        ),
      ),
    );
  }
}
