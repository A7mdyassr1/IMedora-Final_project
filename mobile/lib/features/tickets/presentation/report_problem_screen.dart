import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/storage/draft_store.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/widgets/state_views.dart';
import '../../devices/domain/device.dart';
import '../../devices/domain/device_repository.dart';
import '../../notifications/presentation/notifications_controller.dart';
import '../domain/ticket.dart';
import '../domain/ticket_repository.dart';
import 'tickets_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

const int _maxPhotos = 3;

/// Opened from Device Overview (device preselected) or from Home
/// (user picks the device).
class ReportProblemScreen extends StatefulWidget {
  const ReportProblemScreen({super.key, this.deviceId, this.initialDevice});
  final String? deviceId;

  /// The device as already loaded (needed for a limited-view device, which
  /// cannot be loaded again by id).
  final Device? initialDevice;

  @override
  State<ReportProblemScreen> createState() => _ReportProblemScreenState();
}

class _ReportProblemScreenState extends State<ReportProblemScreen> {
  final _formKey = GlobalKey<FormState>();
  final _descCtrl = TextEditingController();
  final _picker = ImagePicker();

  Device? _device;
  bool _loadingDevice = false;
  String? _deviceLoadError;
  ProblemCategory? _category;
  TicketPriority? _priority;
  final List<String> _photos = [];
  bool _submitting = false;
  String? _error;

  /// Set once POST /tickets succeeded. From then on the ticket is NEVER
  /// posted again; only the photos are (re)uploaded.
  Ticket? _created;
  List<_PhotoUpload> _uploads = const [];

  /// The unsent report is kept on the device until it is submitted.
  DraftSaver? _draft;
  bool _draftRestored = false;

  @override
  void initState() {
    super.initState();
    final initial = widget.initialDevice;
    final id = widget.deviceId;
    if (initial != null && (id == null || initial.id == id)) {
      _device = initial;
    } else if (id != null) {
      _loadingDevice = true;
      _fetchDevice(id);
    }
    _initDraft();
  }

  Future<void> _initDraft() async {
    DraftStore? store;
    String? userId;
    try {
      store = context.read<DraftStore?>();
      userId = context.read<AuthController>().user?.id;
    } on ProviderNotFoundException {
      return; // screen tests without drafts
    }
    if (store == null || userId == null) return;
    final deviceKey = widget.deviceId ?? widget.initialDevice?.id ?? 'any';
    final saver = DraftSaver(store, 'report.$userId.$deviceKey');
    final d = await store.read(saver.key);
    if (!mounted) return;
    _draft = saver;
    if (d == null || _descCtrl.text.isNotEmpty || _created != null) return;
    setState(() {
      _descCtrl.text = d['description'] as String? ?? '';
      _category = ProblemCategory.values
          .where((c) => c.name == d['category'])
          .firstOrNull;
      _priority = TicketPriority.values
          .where((p) => p.name == d['priority'])
          .firstOrNull;
      _photos
        ..clear()
        ..addAll(
          [
            for (final p in (d['photos'] as List? ?? const []))
              if (p is String && File(p).existsSync()) p,
          ].take(_maxPhotos),
        );
      _draftRestored = true;
    });
    final draftDevice = d['device_id'];
    if (_device == null && !_loadingDevice && draftDevice is String) {
      setState(() => _loadingDevice = true);
      _fetchDevice(draftDevice);
    }
  }

  Map<String, dynamic>? _snapshot() {
    final empty =
        _descCtrl.text.trim().isEmpty &&
        _category == null &&
        _priority == null &&
        _photos.isEmpty;
    if (empty || _created != null) return null;
    return {
      'device_id': _device?.id,
      'description': _descCtrl.text,
      'category': _category?.name,
      'priority': _priority?.name,
      'photos': List.of(_photos),
    };
  }

  /// Every change of the form is saved shortly after (see [DraftSaver]).
  @override
  void setState(VoidCallback fn) {
    super.setState(fn);
    _draft?.schedule(_snapshot);
  }

  Future<void> _discardDraft() async {
    await _draft?.discard();
    if (!mounted) return;
    setState(() {
      _descCtrl.clear();
      _category = null;
      _priority = null;
      _photos.clear();
      _draftRestored = false;
    });
    _initDraft(); // a fresh, empty draft from now on
  }

  @override
  void dispose() {
    if (_created == null) _draft?.flush(_snapshot);
    _draft?.dispose();
    _descCtrl.dispose();
    super.dispose();
  }

  Future<void> _fetchDevice(String id) async {
    final repo = context.read<DeviceRepository>();
    try {
      final d = await repo.getById(id);
      if (!mounted) return;
      setState(() {
        _device = d;
        _loadingDevice = false;
      });
    } on Failure catch (f) {
      _deviceFailed(f.message);
    } catch (_) {
      _deviceFailed(context.l10n.loadDeviceFailed);
    }
  }

  void _deviceFailed(String message) {
    if (!mounted) return;
    setState(() {
      _loadingDevice = false;
      _deviceLoadError = message;
    });
  }

  void _snack(String message) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _pickDevice() async {
    final device = await showModalBottomSheet<Device>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => const _DevicePickerSheet(),
    );
    if (device != null && mounted) {
      setState(() {
        _device = device;
        _deviceLoadError = null;
      });
    }
  }

  Future<void> _addPhoto() async {
    if (_photos.length >= _maxPhotos) {
      _snack(context.l10n.maxPhotos('$_maxPhotos'));
      return;
    }
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.photo_camera_outlined),
              title: Text(context.l10n.takePhoto),
              onTap: () => Navigator.of(sheetContext).pop(ImageSource.camera),
            ),
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: Text(context.l10n.chooseFromGallery),
              onTap: () => Navigator.of(sheetContext).pop(ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (source == null) return;
    try {
      final file = await _picker.pickImage(
        source: source,
        maxWidth: 1600,
        imageQuality: 80,
      );
      if (file == null || !mounted) return;
      setState(() => _photos.add(file.path));
    } catch (_) {
      if (mounted) _snack(context.l10n.cameraFailedReport);
    }
  }

  Future<void> _submit() async {
    if (_submitting || _created != null) return;
    if (!_formKey.currentState!.validate()) return;
    if (_device!.isArchived) {
      setState(() => _error = context.l10n.deviceArchived);
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() {
      _submitting = true;
      _error = null;
    });
    final repo = context.read<TicketRepository>();
    try {
      final ticket = await repo.createTicket(
        NewTicketRequest(
          deviceId: _device!.id,
          category: _category!,
          description: _descCtrl.text.trim(),
          priority: _priority,
        ),
      );
      await _draft?.discard(); // sent: the draft is no longer needed
      if (!mounted) return;
      context.read<TicketsController>().load(silent: true);
      context.read<NotificationsController>().load(silent: true);
      setState(() {
        _created = ticket;
        _uploads = [for (final p in _photos) _PhotoUpload(p)];
        _submitting = false;
      });
      await _uploadPending();
    } on Failure catch (f) {
      if (!mounted) return;
      setState(() {
        _error = f.message;
        _submitting = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = context.l10n.sendReportFailed;
        _submitting = false;
      });
    }
  }

  /// Uploads every photo that is not uploaded yet, one per request, in order.
  Future<void> _uploadPending() async {
    final ticket = _created;
    if (ticket == null) return;
    final repo = context.read<TicketRepository>();
    for (final u in _uploads) {
      if (u.state == _UploadState.done ||
          u.state == _UploadState.uploading ||
          (u.state == _UploadState.failed && !u.canRetry)) {
        continue;
      }
      setState(() {
        u.state = _UploadState.uploading;
        u.error = null;
      });
      try {
        await repo.uploadTicketPhoto(ticket.id, u.path);
        if (!mounted) return;
        setState(() => u.state = _UploadState.done);
      } on Failure catch (f) {
        if (!mounted) return;
        setState(() {
          u.state = _UploadState.failed;
          u.error = f.message;
          // 3 photos already, or the ticket is closed: retrying cannot help.
          u.canRetry = f is! ConflictFailure;
        });
      } catch (_) {
        if (!mounted) return;
        setState(() {
          u.state = _UploadState.failed;
          u.error = context.l10n.uploadFailedDot;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final created = _created;
    if (created != null) {
      return _SuccessView(
        ticket: created,
        uploads: _uploads,
        onRetry: _uploadPending,
      );
    }

    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.reportProblem)),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(AppSpacing.lg),
          children: [
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 640),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (_draftRestored)
                      Card(
                        color: scheme.secondaryContainer,
                        child: ListTile(
                          leading: const Icon(Icons.restore),
                          title: Text(context.l10n.draftRestored),
                          subtitle: Text(context.l10n.draftRestoredBody),
                          trailing: TextButton(
                            onPressed: _discardDraft,
                            child: Text(context.l10n.discard),
                          ),
                        ),
                      ),
                    _FieldLabel(context.l10n.device),
                    FormField<Device>(
                      validator: (_) => _device == null
                          ? context.l10n.selectDeviceError
                          : null,
                      builder: (state) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Card(child: _deviceTile()),
                          if (state.hasError)
                            Padding(
                              padding: const EdgeInsetsDirectional.only(
                                start: AppSpacing.lg,
                                top: AppSpacing.sm,
                              ),
                              child: Text(
                                state.errorText!,
                                style: Theme.of(context).textTheme.bodySmall
                                    ?.copyWith(color: scheme.error),
                              ),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 20),
                    _FieldLabel(context.l10n.whatProblem),
                    FormField<ProblemCategory>(
                      validator: (_) => _category == null
                          ? context.l10n.chooseCategory
                          : null,
                      builder: (state) => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: [
                              for (final c in ProblemCategory.values)
                                ChoiceChip(
                                  label: Text(c.labelOf(context)),
                                  selected: _category == c,
                                  onSelected: (_) {
                                    setState(() => _category = c);
                                    state.didChange(c);
                                  },
                                ),
                            ],
                          ),
                          if (state.hasError)
                            Padding(
                              padding: const EdgeInsets.only(
                                top: AppSpacing.sm,
                              ),
                              child: Text(
                                state.errorText!,
                                style: Theme.of(context).textTheme.bodySmall
                                    ?.copyWith(color: scheme.error),
                              ),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 20),
                    _FieldLabel(context.l10n.description),
                    TextFormField(
                      controller: _descCtrl,
                      minLines: 4,
                      onChanged: (_) => _draft?.schedule(_snapshot),
                      maxLines: 6,
                      maxLength: 500,
                      textCapitalization: TextCapitalization.sentences,
                      decoration: InputDecoration(
                        hintText: context.l10n.descriptionHint,
                      ),
                      validator: (v) => (v == null || v.trim().length < 10)
                          ? context.l10n.descriptionError
                          : null,
                    ),
                    const SizedBox(height: AppSpacing.md),
                    _FieldLabel(context.l10n.priorityOptional),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final p in TicketPriority.values)
                          ChoiceChip(
                            label: Text(p.labelOf(context)),
                            selected: _priority == p,
                            onSelected: (sel) =>
                                setState(() => _priority = sel ? p : null),
                          ),
                      ],
                    ),
                    Padding(
                      padding: const EdgeInsets.only(top: AppSpacing.sm),
                      child: Text(
                        context.l10n.priorityHint,
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: scheme.onSurfaceVariant,
                        ),
                      ),
                    ),
                    const SizedBox(height: 20),
                    _FieldLabel(context.l10n.photosOptional),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (var i = 0; i < _photos.length; i++)
                          _PhotoThumb(
                            path: _photos[i],
                            onRemove: () => setState(() => _photos.removeAt(i)),
                          ),
                        if (_photos.length < _maxPhotos)
                          _AddPhotoTile(onTap: _addPhoto),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.xl),
                    if (_error != null) ...[
                      Container(
                        padding: const EdgeInsets.all(AppSpacing.md),
                        decoration: BoxDecoration(
                          color: scheme.errorContainer,
                          borderRadius: BorderRadius.circular(AppRadius.input),
                        ),
                        child: Row(
                          children: [
                            Icon(
                              Icons.error_outline,
                              color: scheme.onErrorContainer,
                            ),
                            const SizedBox(width: AppSpacing.sm),
                            Expanded(
                              child: Text(
                                context.l10n.msg(_error!),
                                style: TextStyle(
                                  color: scheme.onErrorContainer,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpacing.md),
                    ],
                    FilledButton.icon(
                      onPressed: _submitting ? null : _submit,
                      icon: _submitting
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(
                                strokeWidth: 2.5,
                              ),
                            )
                          : const Icon(Icons.send_outlined),
                      label: Text(
                        _submitting
                            ? context.l10n.sending
                            : context.l10n.submitReport,
                      ),
                    ),
                    const SizedBox(height: AppSpacing.lg),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _deviceTile() {
    if (_loadingDevice) {
      return ListTile(
        leading: SizedBox(
          width: 24,
          height: 24,
          child: CircularProgressIndicator(strokeWidth: 2.5),
        ),
        title: Text(context.l10n.loadingDevice),
      );
    }
    final d = _device;
    if (d != null) {
      return ListTile(
        leading: const Icon(Icons.monitor_heart_outlined),
        title: Text(d.name),
        subtitle: Text('${d.deviceCode} - ${d.department}'),
        trailing: TextButton(
          onPressed: _pickDevice,
          child: Text(context.l10n.change),
        ),
      );
    }
    return ListTile(
      leading: const Icon(Icons.search),
      title: Text(context.l10n.selectDevice),
      subtitle: Text(_deviceLoadError == null
          ? context.l10n.chooseDeviceHint
          : context.l10n.msg(_deviceLoadError!)),
      trailing: const Icon(Icons.chevron_right),
      onTap: _pickDevice,
    );
  }
}

class _FieldLabel extends StatelessWidget {
  const _FieldLabel(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Text(
        text,
        style: Theme.of(context).textTheme.titleSmall
            ?.copyWith(fontWeight: FontWeight.w600),
      ),
    );
  }
}

class _AddPhotoTile extends StatelessWidget {
  const _AddPhotoTile({required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Semantics(
      button: true,
      label: context.l10n.addPhoto,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(AppRadius.input),
        child: Container(
          width: 84,
          height: 84,
          decoration: BoxDecoration(
            border: Border.all(color: scheme.outline),
            borderRadius: BorderRadius.circular(AppRadius.input),
          ),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(Icons.add_a_photo_outlined, color: scheme.primary),
              const SizedBox(height: AppSpacing.xs),
              // Fixed 84 px tile: the word shrinks instead of overflowing
              // (large text, Arabic line height). The tile is labelled above.
              Flexible(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(
                    context.l10n.add,
                    style: Theme.of(context).textTheme.labelSmall,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _PhotoThumb extends StatelessWidget {
  const _PhotoThumb({required this.path, required this.onRemove});
  final String path;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return SizedBox(
      width: 84,
      height: 84,
      child: Stack(
        fit: StackFit.expand,
        children: [
          ClipRRect(
            borderRadius: BorderRadius.circular(AppRadius.input),
            child: Image.file(
              File(path),
              fit: BoxFit.cover,
              errorBuilder: (_, _, _) => Container(
                color: scheme.surfaceContainerHighest,
                child: const Icon(Icons.broken_image_outlined),
              ),
            ),
          ),
          PositionedDirectional(
            top: 2,
            end: 2,
            child: Semantics(
              button: true,
              label: context.l10n.removePhoto,
              child: GestureDetector(
                onTap: onRemove,
                child: const CircleAvatar(
                  radius: 12,
                  backgroundColor: Colors.black54,
                  child: Icon(Icons.close, size: 14, color: Colors.white),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DevicePickerSheet extends StatefulWidget {
  const _DevicePickerSheet();

  @override
  State<_DevicePickerSheet> createState() => _DevicePickerSheetState();
}

class _DevicePickerSheetState extends State<_DevicePickerSheet> {
  late Future<List<Device>> _future;
  Timer? _debounce;
  String _query = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  /// Server-side search (first 50 matches); the user narrows by typing.
  void _load() {
    _future = context
        .read<DeviceRepository>()
        .searchDevices(query: _query, pageSize: 50)
        .then((page) => page.items);
  }

  void _onQueryChanged(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 400), () {
      if (!mounted) return;
      setState(() {
        _query = value.trim();
        _load();
      });
    });
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: SizedBox(
        height: MediaQuery.sizeOf(context).height * 0.7,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(
                AppSpacing.lg,
                0,
                AppSpacing.lg,
                AppSpacing.sm,
              ),
              child: TextField(
                onChanged: _onQueryChanged,
                decoration: InputDecoration(
                  hintText: context.l10n.searchNameOrCode,
                  prefixIcon: Icon(Icons.search),
                ),
              ),
            ),
            Expanded(
              child: FutureBuilder<List<Device>>(
                future: _future,
                builder: (context, snap) {
                  if (snap.connectionState != ConnectionState.done) {
                    return LoadingView(message: context.l10n.loadingDevices);
                  }
                  if (snap.hasError) {
                    final e = snap.error;
                    return ErrorView(
                      message: e is Failure
                          ? e.message
                          : context.l10n.loadDevicesFailed,
                      onRetry: () => setState(_load),
                    );
                  }
                  final devices = snap.data ?? const <Device>[];
                  if (devices.isEmpty) {
                    return EmptyView(message: context.l10n.noDevicesSearch);
                  }
                  return ListView.builder(
                    itemCount: devices.length,
                    itemBuilder: (context, i) {
                      final d = devices[i];
                      return ListTile(
                        leading: const Icon(Icons.monitor_heart_outlined),
                        title: Text(d.name),
                        subtitle: Text('${d.deviceCode} - ${d.department}'),
                        onTap: () => Navigator.of(context).pop(d),
                      );
                    },
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

enum _UploadState { pending, uploading, done, failed }

class _PhotoUpload {
  _PhotoUpload(this.path);
  final String path;
  _UploadState state = _UploadState.pending;
  String? error;
  bool canRetry = true;
}

class _SuccessView extends StatelessWidget {
  const _SuccessView({
    required this.ticket,
    required this.uploads,
    required this.onRetry,
  });
  final Ticket ticket;
  final List<_PhotoUpload> uploads;
  final Future<void> Function() onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final busy = uploads.any(
      (u) =>
          u.state == _UploadState.uploading || u.state == _UploadState.pending,
    );
    final retryable =
        !busy &&
        uploads.any((u) => u.state == _UploadState.failed && u.canRetry);
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(AppSpacing.xl),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Icon(
                    Icons.check_circle_outline,
                    size: 80,
                    color: theme.colorScheme.primary,
                  ),
                  const SizedBox(height: AppSpacing.lg),
                  Text(
                    context.l10n.problemReported,
                    textAlign: TextAlign.center,
                    style: theme.textTheme.headlineSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    context.l10n.ticketCreated(
                      ticket.number,
                      ticket.deviceName,
                      ticket.deviceCode,
                    ),
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                  if (uploads.isNotEmpty) ...[
                    const SizedBox(height: 20),
                    Card(
                      child: Column(
                        children: [
                          for (var i = 0; i < uploads.length; i++)
                            _UploadRow(index: i, upload: uploads[i]),
                        ],
                      ),
                    ),
                    if (retryable)
                      TextButton.icon(
                        onPressed: onRetry,
                        icon: const Icon(Icons.refresh),
                        label: Text(context.l10n.retryFailedPhotos),
                      ),
                  ],
                  const SizedBox(height: AppSpacing.xxl),
                  if (busy)
                    Padding(
                      padding: const EdgeInsets.only(bottom: AppSpacing.md),
                      child: Text(
                        context.l10n.uploadingKeepOpen,
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodySmall,
                      ),
                    ),
                  FilledButton(
                    onPressed: busy ? null : () => context.go(AppRoutes.home),
                    child: Text(context.l10n.backToHome),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  OutlinedButton(
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size.fromHeight(52),
                    ),
                    onPressed: busy
                        ? null
                        : () => context.go(AppRoutes.tickets),
                    child: Text(context.l10n.viewMyTickets),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _UploadRow extends StatelessWidget {
  const _UploadRow({required this.index, required this.upload});
  final int index;
  final _PhotoUpload upload;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final (Widget icon, String text) = switch (upload.state) {
      _UploadState.pending => (
        Icon(Icons.schedule, color: scheme.onSurfaceVariant),
        context.l10n.waiting,
      ),
      _UploadState.uploading => (
        const SizedBox(
          width: 20,
          height: 20,
          child: CircularProgressIndicator(strokeWidth: 2),
        ),
        context.l10n.uploading,
      ),
      _UploadState.done => (
        Icon(Icons.check_circle_outline, color: scheme.primary),
        context.l10n.uploaded,
      ),
      _UploadState.failed => (
        Icon(Icons.error_outline, color: scheme.error),
        upload.error == null
            ? context.l10n.uploadFailed
            : context.l10n.msg(upload.error!),
      ),
    };
    return ListTile(
      leading: icon,
      title: Text(context.l10n.photoN('${index + 1}')),
      subtitle: Text(text),
    );
  }
}
