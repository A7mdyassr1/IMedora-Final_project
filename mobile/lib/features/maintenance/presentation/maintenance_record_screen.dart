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
import '../../devices/domain/device_repository.dart';
import '../../inventory/presentation/part_picker_sheet.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/maintenance.dart';
import '../domain/maintenance_repository.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// One maintenance record: parts used and documents (service reports,
/// photos). The performer (or an engineer / admin) can add parts and
/// documents. Engineers (own hospital) and administrators can also correct
/// the description / work date and the quantity of each part used.
class MaintenanceRecordScreen extends StatefulWidget {
  const MaintenanceRecordScreen({super.key, required this.recordId});
  final String recordId;

  @override
  State<MaintenanceRecordScreen> createState() =>
      _MaintenanceRecordScreenState();
}

class _MaintenanceRecordScreenState extends State<MaintenanceRecordScreen> {
  late Future<(MaintenanceRecord, List<TicketAttachment>)> _future;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  void _load() {
    final repo = context.read<MaintenanceRepository>();
    _future = () async {
      final record = await repo.getRecord(widget.recordId);
      List<TicketAttachment> docs = const [];
      try {
        docs = await repo.getRecordDocuments(widget.recordId);
      } on ForbiddenFailure {
        // Documents hidden for this user; the record itself is shown.
      }
      return (record, docs);
    }();
  }

  void _reload() => setState(_load);

  Future<void> _write(Future<void> Function() action, String success) async {
    final messenger = ScaffoldMessenger.of(context);
    final l10n = context.l10n;
    setState(() => _busy = true);
    try {
      await action();
      if (!mounted) return;
      messenger.showSnackBar(SnackBar(content: Text(success)));
    } on Failure catch (f) {
      if (!mounted) return;
      messenger.showSnackBar(SnackBar(content: Text(l10n.msg(f.message))));
    } catch (_) {
      if (!mounted) return;
      messenger.showSnackBar(SnackBar(content: Text(l10n.somethingWrongShort)));
    }
    if (!mounted) return;
    setState(() => _busy = false);
    _reload(); // after success AND after 403 / 409: show the server's state
  }

  Future<void> _addPart(MaintenanceRecord r) async {
    String? hospitalId = r.hospitalId;
    if (hospitalId == null) {
      try {
        hospitalId = (await context.read<DeviceRepository>().getById(
          r.device.id,
        )).hospitalId;
      } catch (_) {}
    }
    if (!mounted) return;
    final p = await showPartPicker(context, hospitalId: hospitalId);
    if (p == null || !mounted) return;
    final repo = context.read<MaintenanceRepository>();
    await _write(
      () =>
          repo.addPart(r.id, PartUse(partId: p.part.id, quantity: p.quantity)),
      context.l10n.partAdded,
    );
  }

  Future<void> _correct(MaintenanceRecord r) async {
    final result = await showDialog<(String, DateTime?)>(
      context: context,
      builder: (_) => _CorrectRecordDialog(record: r),
    );
    if (result == null || !mounted) return;
    final (description, performedAt) = result;
    final changedText = description.trim() != r.description.trim();
    if (!changedText && performedAt == null) return;
    final repo = context.read<MaintenanceRepository>();
    await _write(
      () => repo.correctRecord(
        r.id,
        description: changedText ? description : null,
        performedAt: performedAt,
      ),
      context.l10n.recordCorrected,
    );
  }

  Future<void> _changeQuantity(MaintenanceRecord r, UsedPart p) async {
    final controller = TextEditingController(text: '${p.quantity}');
    final qty = await showDialog<int>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(context.l10n.quantityOf(p.part.name)),
        content: TextField(
          controller: controller,
          autofocus: true,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(suffixText: p.part.unit),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(c).pop(),
            child: Text(context.l10n.back),
          ),
          FilledButton(
            onPressed: () {
              final v = int.tryParse(controller.text.trim());
              if (v != null && v >= 1) Navigator.of(c).pop(v);
            },
            child: Text(context.l10n.save),
          ),
        ],
      ),
    );
    controller.dispose();
    if (qty == null || qty == p.quantity || !mounted) return;
    final repo = context.read<MaintenanceRepository>();
    await _write(
      () => repo.changePartQuantity(r.id, p.part.id, qty),
      context.l10n.quantityChanged,
    );
  }

  Future<void> _removePart(MaintenanceRecord r, UsedPart p) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(context.l10n.removePartQuestion(p.part.name)),
        content: Text(
          context.l10n.removePartBody('${p.quantity}', p.part.unit),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(c).pop(false),
            child: Text(context.l10n.back),
          ),
          FilledButton(
            onPressed: () => Navigator.of(c).pop(true),
            child: Text(context.l10n.remove),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    final repo = context.read<MaintenanceRepository>();
    await _write(
      () => repo.removePart(r.id, p.part.id),
      context.l10n.partRemoved,
    );
  }

  Future<void> _addPhoto(MaintenanceRecord r, ImageSource source) async {
    final XFile? file;
    try {
      file = await ImagePicker().pickImage(
        source: source,
        maxWidth: 1600,
        imageQuality: 80,
      );
    } catch (_) {
      return;
    }
    if (file == null || !mounted) return;
    final repo = context.read<MaintenanceRepository>();
    final path = file.path;
    await _write(
      () => repo.uploadRecordDocument(r.id, path),
      context.l10n.photoAdded,
    );
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthController>().user;
    final role = user?.userRole ?? UserRole.unknown;
    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.workRecord)),
      body: FutureBuilder<(MaintenanceRecord, List<TicketAttachment>)>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const LoadingView();
          }
          if (snap.hasError) {
            final e = snap.error;
            if (e is NotFoundFailure) {
              return EmptyView(message: context.l10n.recordNotFound);
            }
            if (e is ForbiddenFailure) {
              return EmptyView(icon: Icons.lock_outline, message: e.message);
            }
            return ErrorView(
              message: e is Failure ? e.message : context.l10n.loadRecordFailed,
              onRetry: _reload,
            );
          }
          final (r, docs) = snap.data!;
          final canEdit =
              role == UserRole.admin ||
              role == UserRole.biomedicalEngineer ||
              (user != null && r.performedBy.id == user.id);
          return _body(r, docs, canEdit, role.canManage);
        },
      ),
    );
  }

  Widget _body(
    MaintenanceRecord r,
    List<TicketAttachment> docs,
    bool canEdit,
    bool manages,
  ) {
    final theme = Theme.of(context);
    final muted = theme.textTheme.bodyMedium?.copyWith(
      color: theme.colorScheme.onSurfaceVariant,
    );
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.lg),
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                context.l10n.typeMaintenance(
                                  r.type.labelOf(context),
                                ),
                                style: theme.textTheme.titleLarge?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            if (manages)
                              IconButton(
                                tooltip: context.l10n.correctRecord,
                                onPressed: _busy ? null : () => _correct(r),
                                icon: const Icon(Icons.edit_outlined),
                              ),
                          ],
                        ),
                        const SizedBox(height: AppSpacing.xs),
                        Text(
                          '${formatDateTime(r.performedAt)} - ${r.performedBy.name}',
                          style: muted,
                        ),
                        const SizedBox(height: AppSpacing.md),
                        Text(r.description, style: theme.textTheme.bodyLarge),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                Card(
                  child: Column(
                    children: [
                      ListTile(
                        leading: const Icon(Icons.monitor_heart_outlined),
                        title: Text(r.device.name),
                        subtitle: Text(r.device.deviceCode),
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () =>
                            context.push(AppRoutes.devicePath(r.device.id)),
                      ),
                      if (r.ticketId case final id?) ...[
                        const Divider(height: 1),
                        ListTile(
                          leading: const Icon(
                            Icons.confirmation_number_outlined,
                          ),
                          title: Text(r.ticketNumber ?? context.l10n.ticket),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () => context.push(AppRoutes.ticketPath(id)),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          alignment: WrapAlignment.spaceBetween,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(
                              context.l10n.spareParts,
                              style: theme.textTheme.titleSmall,
                            ),
                            if (canEdit && !r.device.isArchived)
                              TextButton.icon(
                                onPressed: _busy ? null : () => _addPart(r),
                                icon: const Icon(Icons.add),
                                label: Text(context.l10n.addPart),
                              ),
                          ],
                        ),
                        if (r.parts.isEmpty)
                          Text(context.l10n.none, style: muted),
                        for (final p in r.parts)
                          ListTile(
                            contentPadding: EdgeInsets.zero,
                            leading: const Icon(Icons.inventory_2_outlined),
                            title: Text(p.part.name),
                            subtitle: Text(
                              '${p.part.partNumber} - ${p.quantity} ${p.part.unit}',
                            ),
                            trailing: manages
                                ? PopupMenuButton<String>(
                                    tooltip: context.l10n.correctPart,
                                    enabled: !_busy,
                                    onSelected: (v) => v == 'qty'
                                        ? _changeQuantity(r, p)
                                        : _removePart(r, p),
                                    itemBuilder: (_) => [
                                      PopupMenuItem(
                                        value: 'qty',
                                        child: Text(
                                          context.l10n.changeQuantity,
                                        ),
                                      ),
                                      PopupMenuItem(
                                        value: 'remove',
                                        child: Text(context.l10n.removePart),
                                      ),
                                    ],
                                  )
                                : null,
                          ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.lg),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                context.l10n.photosAndDocuments,
                                style: theme.textTheme.titleSmall,
                              ),
                            ),
                            if (canEdit) ...[
                              IconButton(
                                tooltip: context.l10n.takePhoto,
                                onPressed: _busy
                                    ? null
                                    : () => _addPhoto(r, ImageSource.camera),
                                icon: const Icon(Icons.photo_camera_outlined),
                              ),
                              IconButton(
                                tooltip: context.l10n.choosePhoto,
                                onPressed: _busy
                                    ? null
                                    : () => _addPhoto(r, ImageSource.gallery),
                                icon: const Icon(Icons.photo_library_outlined),
                              ),
                            ],
                          ],
                        ),
                        if (_busy) const LinearProgressIndicator(),
                        if (docs.isEmpty) Text(context.l10n.none, style: muted),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            for (final d in docs) DocumentThumb(document: d),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _CorrectRecordDialog extends StatefulWidget {
  const _CorrectRecordDialog({required this.record});
  final MaintenanceRecord record;

  @override
  State<_CorrectRecordDialog> createState() => _CorrectRecordDialogState();
}

class _CorrectRecordDialogState extends State<_CorrectRecordDialog> {
  late final _text = TextEditingController(text: widget.record.description);
  DateTime? _performedAt; // null: unchanged

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final initial = _performedAt ?? widget.record.performedAt;
    final day = await showDatePicker(
      context: context,
      initialDate: initial.isAfter(now) ? now : initial,
      firstDate: now.subtract(const Duration(days: 3650)),
      lastDate: now,
    );
    if (day == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(initial),
    );
    if (!mounted) return;
    final t = time ?? TimeOfDay.fromDateTime(initial);
    var picked = DateTime(day.year, day.month, day.day, t.hour, t.minute);
    if (picked.isAfter(DateTime.now())) picked = DateTime.now();
    setState(() => _performedAt = picked);
  }

  @override
  Widget build(BuildContext context) {
    final scheduled = widget.record.scheduleId != null;
    return AlertDialog(
      title: Text(context.l10n.correctRecord),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: _text,
              minLines: 3,
              maxLines: 6,
              maxLength: 4000,
              decoration: InputDecoration(labelText: context.l10n.whatWasDone),
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(context.l10n.performedAt),
              subtitle: Text(
                scheduled
                    ? context.l10n.scheduledDateFixed(
                        formatDateTime(widget.record.performedAt),
                      )
                    : formatDateTime(_performedAt ?? widget.record.performedAt),
              ),
              trailing: scheduled
                  ? null
                  : TextButton(
                      onPressed: _pickDate,
                      child: Text(context.l10n.change),
                    ),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(context.l10n.back),
        ),
        FilledButton(
          onPressed: () {
            if (_text.text.trim().isEmpty) return;
            Navigator.of(context).pop((_text.text, _performedAt));
          },
          child: Text(context.l10n.save),
        ),
      ],
    );
  }
}

/// A photo thumbnail, or a file chip for PDFs (opened in the web app).
/// [onDelete] adds a delete button (engineers and administrators).
class DocumentThumb extends StatelessWidget {
  const DocumentThumb({super.key, required this.document, this.onDelete});
  final TicketAttachment document;
  final VoidCallback? onDelete;

  bool get _isImage {
    final m = document.mimeType;
    if (m != null) return m.startsWith('image/');
    final n = document.fileName.toLowerCase();
    return n.endsWith('.jpg') || n.endsWith('.jpeg') || n.endsWith('.png');
  }

  @override
  Widget build(BuildContext context) {
    if (!_isImage) {
      return Chip(
        avatar: const Icon(Icons.picture_as_pdf_outlined, size: 18),
        label: Text(document.fileName),
        onDeleted: onDelete,
        deleteButtonTooltipMessage: context.l10n.delete,
      );
    }
    final thumb = _thumb(context);
    if (onDelete == null) return thumb;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        thumb,
        PositionedDirectional(
          top: -8,
          end: -8,
          child: IconButton.filledTonal(
            tooltip: context.l10n.delete,
            iconSize: 16,
            visualDensity: VisualDensity.compact,
            onPressed: onDelete,
            icon: const Icon(Icons.delete_outline),
          ),
        ),
      ],
    );
  }

  Widget _thumb(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(AppRadius.input),
      onTap: () => showDialog<void>(
        context: context,
        builder: (c) => Dialog(
          child: InteractiveViewer(
            child: AuthenticatedImage(
              url: document.fileUrl,
              fit: BoxFit.contain,
            ),
          ),
        ),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(AppRadius.input),
        child: SizedBox(
          width: 84,
          height: 84,
          child: AuthenticatedImage(url: document.fileUrl, fit: BoxFit.cover),
        ),
      ),
    );
  }
}
