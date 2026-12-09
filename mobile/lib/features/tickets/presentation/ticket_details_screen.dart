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
  Future<void> _run(Future<Ticket> Function() action,
      {required String success, Ticket? ticket}) async {
    final tickets = context.read<TicketsController?>();
    final messenger = ScaffoldMessenger.of(context);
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
      messenger.showSnackBar(SnackBar(
        content: Text(f.message),
        action: needsRecord && ticket != null
            ? SnackBarAction(
                label: 'Record work', onPressed: () => _recordWork(ticket))
            : null,
      ));
      if (f is ForbiddenFailure || f is ConflictFailure || f is NotFoundFailure) {
        _reload();
        tickets?.load(silent: true);
      }
    } catch (_) {
      if (!mounted) return;
      setState(() => _busy = false);
      messenger.showSnackBar(
          const SnackBar(content: Text('Something went wrong. Try again.')));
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
              child: const Text('Back')),
          FilledButton(
              onPressed: () => Navigator.of(c).pop(true), child: Text(action)),
        ],
      ),
    );
    return ok == true && mounted;
  }

  Future<void> _cancel(Ticket ticket) async {
    if (!await _confirm(
        'Cancel this ticket?',
        '${ticket.number} will be closed as cancelled. This cannot be undone.',
        'Cancel ticket')) {
      return;
    }
    if (!mounted) return;
    final repo = context.read<TicketRepository>();
    await _run(() => repo.cancelTicket(ticket.id),
        success: 'Ticket cancelled.');
  }

  Future<void> _take(Ticket t, String userId) {
    final repo = context.read<TicketWorkflowRepository>();
    return _run(() => repo.assign(t.id, userId),
        success: 'You took ${t.number}.');
  }

  Future<void> _leave(Ticket t, String userId) async {
    if (!await _confirm('Leave this ticket?',
        'You will no longer be assigned to ${t.number}.', 'Leave')) {
      return;
    }
    if (!mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(() => repo.unassign(t.id, userId),
        success: 'You left ${t.number}.');
  }

  Future<void> _assignOther(Ticket t) async {
    final person = await showStaffPicker(context,
        hospitalId: t.hospitalId,
        exclude: {for (final a in t.assignees) if (a.id != null) a.id!});
    if (person == null || !mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(() => repo.assign(t.id, person.id),
        success: '${person.fullName} assigned to ${t.number}.');
  }

  Future<void> _unassignOther(Ticket t) async {
    final who = await showModalBottomSheet<TicketAssignee>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          const ListTile(title: Text('Remove from the ticket')),
          for (final a in t.assignees)
            ListTile(
              leading: const Icon(Icons.person_remove_outlined),
              title: Text(a.name),
              subtitle: Text(a.role.replaceAll('_', ' ')),
              onTap: () => Navigator.of(c).pop(a),
            ),
        ]),
      ),
    );
    if (who == null || who.id == null || !mounted) return;
    if (!await _confirm('Unassign ${who.name}?',
        '${who.name} will no longer be assigned to ${t.number}.', 'Unassign')) {
      return;
    }
    if (!mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(() => repo.unassign(t.id, who.id!),
        success: '${who.name} unassigned.');
  }

  Future<void> _priority(Ticket t) async {
    final picked = await showDialog<TicketPriority>(
      context: context,
      builder: (c) => SimpleDialog(
        title: const Text('Priority'),
        children: [
          for (final p in TicketPriority.values)
            SimpleDialogOption(
              onPressed: () => Navigator.of(c).pop(p),
              child: Row(children: [
                Icon(p == t.priority
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked),
                const SizedBox(width: 12),
                Text(p.label),
              ]),
            ),
        ],
      ),
    );
    if (picked == null || picked == t.priority || !mounted) return;
    final repo = context.read<TicketWorkflowRepository>();
    await _run(() => repo.changePriority(t.id, picked),
        success: 'Priority changed to ${picked.label}.');
  }

  Future<void> _close(Ticket t) async {
    if (!await _confirm('Close this ticket?',
        '${t.number} will be closed. Closed tickets cannot change.', 'Close')) {
      return;
    }
    await _status(t, TicketStatus.closed);
  }

  Future<void> _reopen(Ticket t) async {
    if (!await _confirm('Reopen this ticket?',
        '${t.number} goes back to In progress for its assignees.', 'Reopen')) {
      return;
    }
    await _status(t, TicketStatus.inProgress);
  }

  Future<void> _status(Ticket t, TicketStatus to) {
    final repo = context.read<TicketWorkflowRepository>();
    return _run(() => repo.changeStatus(t.id, to),
        success: 'Status changed to ${to.label}.', ticket: t);
  }

  Future<void> _resolve(Ticket t) async {
    final maintenance = context.read<MaintenanceRepository>();
    setState(() => _busy = true);
    var hasRecord = true; // unknown: let the server decide
    try {
      hasRecord =
          (await maintenance.listRecords(ticketId: t.id, pageSize: 1)).total > 0;
    } catch (_) {}
    if (!mounted) return;
    setState(() => _busy = false);
    if (!hasRecord) {
      if (await _confirm(
          'Record the work first',
          'A ticket can be resolved only after the maintenance work is '
              'recorded on it.',
          'Record work')) {
        await _recordWork(t);
      }
      return;
    }
    if (!await _confirm('Resolve this ticket?',
        '${t.number} will be marked as resolved.', 'Resolve')) {
      return;
    }
    await _status(t, TicketStatus.resolved);
  }

  Future<void> _recordWork(Ticket t) async {
    await context.push(
        AppRoutes.recordWorkPath(deviceId: t.deviceId, ticketId: t.id));
    if (mounted) _reload();
  }

  Future<void> _addPhoto(Ticket t) async {
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(
            leading: const Icon(Icons.photo_camera_outlined),
            title: const Text('Take a photo'),
            onTap: () => Navigator.of(c).pop(ImageSource.camera),
          ),
          ListTile(
            leading: const Icon(Icons.photo_library_outlined),
            title: const Text('Choose from gallery'),
            onTap: () => Navigator.of(c).pop(ImageSource.gallery),
          ),
        ]),
      ),
    );
    if (source == null || !mounted) return;
    final XFile? file;
    try {
      file = await ImagePicker()
          .pickImage(source: source, maxWidth: 1600, imageQuality: 80);
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Could not open the camera or gallery.')));
      }
      return;
    }
    if (file == null || !mounted) return;
    final repo = context.read<TicketRepository>();
    final path = file.path;
    await _run(() async {
      await repo.uploadTicketPhoto(t.id, path);
      return repo.getTicketById(t.id);
    }, success: 'Photo added.');
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final user = auth.user;
    final role = user?.userRole ?? UserRole.unknown;
    return Scaffold(
      appBar: AppBar(title: const Text('Ticket')),
      body: FutureBuilder<Ticket>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const LoadingView(message: 'Loading ticket...');
          }
          if (snap.hasError) {
            final e = snap.error;
            if (e is NotFoundFailure) {
              return const EmptyView(
                icon: Icons.search_off,
                message: 'This ticket was not found or is not available to you.',
              );
            }
            return ErrorView(
              message: e is Failure ? e.message : 'Unable to load ticket.',
              onRetry: _reload,
            );
          }
          final t = snap.data!;
          final a = TicketActions.compute(t,
              userId: user?.id, role: role, hospitalId: user?.hospitalId);
          final me = user?.id;
          return _TicketBody(
            ticket: t,
            cancelling: _busy,
            onCancel: a.cancel ? () => _cancel(t) : null,
            actions: !a.hasWorkActions && !a.addPhoto
                ? null
                : _ActionBar(busy: _busy, children: [
                    if (a.take && me != null)
                      _Action(Icons.pan_tool_outlined, 'Take ticket',
                          () => _take(t, me), primary: true),
                    if (a.start)
                      _Action(Icons.play_arrow, 'Start work',
                          () => _status(t, TicketStatus.inProgress),
                          primary: true),
                    if (a.resume)
                      _Action(Icons.play_arrow, 'Resume work',
                          () => _status(t, TicketStatus.inProgress),
                          primary: true),
                    if (a.recordWork)
                      _Action(Icons.build_outlined, 'Record work',
                          () => _recordWork(t)),
                    if (a.waitForParts)
                      _Action(Icons.hourglass_empty, 'Waiting for parts',
                          () => _status(t, TicketStatus.waitingForParts)),
                    if (a.resolve)
                      _Action(Icons.check_circle_outline, 'Resolve',
                          () => _resolve(t)),
                    if (a.addPhoto)
                      _Action(Icons.add_a_photo_outlined, 'Add photo',
                          () => _addPhoto(t)),
                    if (a.close)
                      _Action(Icons.task_alt, 'Close ticket', () => _close(t),
                          primary: true),
                    if (a.reopen)
                      _Action(Icons.replay, 'Reopen', () => _reopen(t)),
                    if (a.assignOthers)
                      _Action(Icons.person_add_alt_1_outlined, 'Assign staff',
                          () => _assignOther(t)),
                    if (a.unassignOthers)
                      _Action(Icons.person_remove_outlined, 'Unassign',
                          () => _unassignOther(t)),
                    if (a.changePriority)
                      _Action(Icons.flag_outlined, 'Priority',
                          () => _priority(t)),
                    if (a.leave && me != null && !a.unassignOthers)
                      _Action(Icons.logout, 'Leave ticket', () => _leave(t, me)),
                  ]),
            records: role.isTechnicalStaff
                ? _TicketRecords(
                    key: ValueKey(_version), ticketId: t.id)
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
        padding: const EdgeInsets.all(12),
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
                padding: EdgeInsets.all(8),
                child: SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2)),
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
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const _SectionTitle('Work records'),
            FutureBuilder<List<MaintenanceRecord>>(
              future: _future,
              builder: (context, snap) {
                if (snap.connectionState != ConnectionState.done) {
                  return const LinearProgressIndicator();
                }
                if (snap.hasError) {
                  final e = snap.error;
                  return Text(e is Failure ? e.message : 'Unable to load records.');
                }
                final list = snap.data!;
                if (list.isEmpty) {
                  return Text('No work recorded yet.',
                      style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant));
                }
                return Column(children: [
                  for (final r in list)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.build_outlined),
                      title: Text('${r.type.label} - ${r.performedBy.name}'),
                      subtitle: Text(
                          '${formatDateTime(r.performedAt)}'
                          '${r.parts.isEmpty ? '' : ' - ${r.parts.length} part(s)'}'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () =>
                          context.push(AppRoutes.maintenanceRecordPath(r.id)),
                    ),
                ]);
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
      padding: const EdgeInsets.all(16),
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
                        Text(ticket.number,
                            style: theme.textTheme.titleLarge
                                ?.copyWith(fontWeight: FontWeight.w700)),
                        const SizedBox(height: 4),
                        Text('Reported ${formatDateTime(ticket.createdAt)}',
                            style: theme.textTheme.bodyMedium
                                ?.copyWith(color: scheme.onSurfaceVariant)),
                        if (ticket.resolvedAt != null)
                          Text('Resolved ${formatDateTime(ticket.resolvedAt!)}',
                              style: theme.textTheme.bodyMedium
                                  ?.copyWith(color: scheme.onSurfaceVariant)),
                        const SizedBox(height: 12),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            TicketStatusChip(status: ticket.status),
                            TicketPriorityChip(priority: ticket.priority),
                          ],
                        ),
                        if (ticket.reportedBy case final r?) ...[
                          const SizedBox(height: 12),
                          Text('Reported by ${r.name}',
                              style: theme.textTheme.bodyMedium),
                        ],
                        if (ticket.assignees.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text(
                              'Assigned to ${ticket.assignees.map((a) => a.name).join(', ')}',
                              style: theme.textTheme.bodyMedium),
                        ],
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                if (actions case final bar?) ...[
                  bar,
                  const SizedBox(height: 12),
                ],
                // Device (tap to open its overview)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.monitor_heart_outlined),
                    title: Text(ticket.deviceName),
                    subtitle: Text('Device code: ${ticket.deviceCode}'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () =>
                        context.push(AppRoutes.devicePath(ticket.deviceId)),
                  ),
                ),
                const SizedBox(height: 12),
                // Problem
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const _SectionTitle('Problem'),
                        Text(ticket.category.label,
                            style: theme.textTheme.labelLarge
                                ?.copyWith(color: scheme.primary)),
                        const SizedBox(height: 6),
                        Text(ticket.description,
                            style: theme.textTheme.bodyLarge),
                      ],
                    ),
                  ),
                ),
                if (ticket.attachments.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const _SectionTitle('Attachments'),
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
                const SizedBox(height: 12),
                if (records case final r?) ...[
                  r,
                  const SizedBox(height: 12),
                ],
                // Updates / history (newest first)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const _SectionTitle('Updates'),
                        if (updates.isEmpty)
                          Text('No updates yet.',
                              style: theme.textTheme.bodyMedium
                                  ?.copyWith(color: scheme.onSurfaceVariant))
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
                  const SizedBox(height: 16),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                      foregroundColor: scheme.error,
                      minimumSize: const Size.fromHeight(48),
                    ),
                    icon: cancelling
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.cancel_outlined),
                    label: const Text('Cancel ticket'),
                    onPressed: cancelling ? null : onCancel,
                  ),
                ],
                if (records == null) ...[
                const SizedBox(height: 16),
                Text(
                  'You can follow this ticket here. The biomedical team will update its status.',
                  textAlign: TextAlign.center,
                  style: theme.textTheme.bodySmall
                      ?.copyWith(color: scheme.onSurfaceVariant),
                ),
                ],
                const SizedBox(height: 16),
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
      padding: const EdgeInsets.only(bottom: 8),
      child: Text(text,
          style: Theme.of(context)
              .textTheme
              .titleSmall
              ?.copyWith(fontWeight: FontWeight.w700)),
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
                const SizedBox(height: 4),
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
          const SizedBox(width: 12),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: isLast ? 0 : 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(update.status.label,
                      style: theme.textTheme.titleSmall
                          ?.copyWith(fontWeight: FontWeight.w600)),
                  const SizedBox(height: 2),
                  Text(update.message, style: theme.textTheme.bodyMedium),
                  const SizedBox(height: 2),
                  Text(formatDateTime(update.at),
                      style: theme.textTheme.bodySmall
                          ?.copyWith(color: scheme.onSurfaceVariant)),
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
                      url: attachment.fileUrl, fit: BoxFit.contain),
                ),
              ),
            ),
            Positioned(
              top: 4,
              right: 4,
              child: IconButton(
                tooltip: 'Close',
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
      label: 'Open photo ${attachment.fileName}',
      child: InkWell(
        onTap: () => _open(context),
        borderRadius: BorderRadius.circular(12),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: SizedBox(
            width: 84,
            height: 84,
            child: AuthenticatedImage(url: attachment.fileUrl, fit: BoxFit.cover),
          ),
        ),
      ),
    );
  }
}
