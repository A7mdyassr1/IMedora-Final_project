import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/storage/draft_store.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/state_views.dart';
import '../../devices/domain/device.dart';
import '../../devices/domain/device_repository.dart';
import '../../inventory/presentation/part_picker_sheet.dart';
import '../domain/maintenance.dart';
import '../domain/maintenance_repository.dart';

/// Record maintenance work on a device, optionally for a ticket (corrective)
/// or a schedule (preventive), with the spare parts used.
///
/// `POST /maintenance-records` is sent ONCE: the button is disabled while it
/// runs and the screen switches to a success view afterwards, so the record
/// (and its stock usage) can never be sent twice.
class RecordWorkScreen extends StatefulWidget {
  const RecordWorkScreen({
    super.key,
    required this.deviceId,
    this.ticketId,
    this.scheduleId,
    this.typeId,
  });
  final String deviceId;
  final String? ticketId;
  final String? scheduleId;
  final String? typeId;

  @override
  State<RecordWorkScreen> createState() => _RecordWorkScreenState();
}

class _RecordWorkScreenState extends State<RecordWorkScreen> {
  late Future<(Device, List<MaintenanceType>)> _future;
  final _description = TextEditingController();
  final _formKey = GlobalKey<FormState>();
  final List<PickedPart> _parts = [];
  String? _typeId;
  DateTime? _performedAt; // null: now
  bool _submitting = false;
  String? _error;
  Map<String, String> _fieldErrors = const {};
  MaintenanceRecord? _created;

  /// The unsent record (description, type, date) is kept on the device.
  /// Spare parts are not: stock changes, so they are picked again.
  DraftSaver? _draft;
  bool _draftRestored = false;
  late final Future<void> _draftReady;

  @override
  void initState() {
    super.initState();
    _draftReady = _initDraft();
    _load();
  }

  Future<void> _initDraft() async {
    DraftStore? store;
    String? userId;
    try {
      store = context.read<DraftStore?>();
      userId = context.read<AuthController>().user?.id;
    } on ProviderNotFoundException {
      return;
    }
    if (store == null || userId == null) return;
    final link = widget.ticketId ?? widget.scheduleId ?? '-';
    final saver = DraftSaver(store, 'record.$userId.${widget.deviceId}.$link');
    final d = await store.read(saver.key);
    if (!mounted) return;
    _draft = saver;
    if (d == null) return;
    _description.text = d['description'] as String? ?? '';
    _typeId = d['type_id'] as String? ?? _typeId;
    final at = DateTime.tryParse(d['performed_at'] as String? ?? '');
    if (at != null && !at.isAfter(DateTime.now())) _performedAt = at;
    _draftRestored = true;
  }

  Map<String, dynamic>? _snapshot() {
    if (_created != null || _description.text.trim().isEmpty) return null;
    return {
      'description': _description.text,
      'type_id': _typeId,
      'performed_at': _performedAt?.toIso8601String(),
    };
  }

  @override
  void setState(VoidCallback fn) {
    super.setState(fn);
    _draft?.schedule(_snapshot);
  }

  Future<void> _discardDraft() async {
    await _draft?.discard();
    if (!mounted) return;
    setState(() {
      _description.clear();
      _performedAt = null;
      _draftRestored = false;
    });
    final saver = _draft;
    if (saver != null) {
      _draft = DraftSaver(context.read<DraftStore?>()!, saver.key);
    }
  }

  @override
  void dispose() {
    if (_created == null) _draft?.flush(_snapshot);
    _draft?.dispose();
    _description.dispose();
    super.dispose();
  }

  void _load() {
    final devices = context.read<DeviceRepository>();
    final maintenance = context.read<MaintenanceRepository>();
    _future = () async {
      await _draftReady;
      final results = await Future.wait<Object>([
        devices.getById(widget.deviceId),
        maintenance.getTypes(),
      ]);
      final types = results[1] as List<MaintenanceType>;
      // A draft's type may no longer exist.
      if (!types.any((t) => t.id == _typeId)) _typeId = _defaultType(types);
      return (results[0] as Device, types);
    }();
  }

  String? _defaultType(List<MaintenanceType> types) {
    if (types.any((t) => t.id == widget.typeId)) return widget.typeId;
    final wanted = widget.scheduleId != null ? 'preventive' : 'corrective';
    for (final t in types) {
      if (t.name == wanted) return t.id;
    }
    return types.length == 1 ? types.first.id : null;
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final initial = _performedAt ?? now;
    final day = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: now.subtract(const Duration(days: 365)),
      lastDate: now,
    );
    if (day == null || !mounted) return;
    final time = await showTimePicker(
        context: context, initialTime: TimeOfDay.fromDateTime(initial));
    if (!mounted) return;
    final t = time ?? TimeOfDay.fromDateTime(initial);
    var picked = DateTime(day.year, day.month, day.day, t.hour, t.minute);
    if (picked.isAfter(DateTime.now())) picked = DateTime.now();
    setState(() => _performedAt = picked);
  }

  Future<void> _addPart(Device device) async {
    final p = await showPartPicker(context, hospitalId: device.hospitalId);
    if (p == null || !mounted) return;
    setState(() {
      final i = _parts.indexWhere((x) => x.part.id == p.part.id);
      if (i == -1) {
        _parts.add(p);
      } else {
        _parts[i] = PickedPart(
            stock: p.stock, quantity: _parts[i].quantity + p.quantity);
      }
    });
  }

  Future<void> _submit(Device device) async {
    if (_submitting || _created != null) return;
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _submitting = true;
      _error = null;
      _fieldErrors = const {};
    });
    try {
      final record = await context.read<MaintenanceRepository>().createRecord(
            NewMaintenanceRecord(
              deviceId: device.id,
              maintenanceTypeId: _typeId!,
              description: _description.text,
              performedAt: _performedAt,
              ticketId: widget.ticketId,
              scheduleId: widget.scheduleId,
              parts: [
                for (final p in _parts)
                  PartUse(partId: p.part.id, quantity: p.quantity),
              ],
            ),
          );
      await _draft?.discard(); // saved: the draft is no longer needed
      if (!mounted) return;
      setState(() {
        _submitting = false;
        _created = record;
      });
    } on Failure catch (f) {
      // Nothing was saved (one transaction): the form stays as it was.
      if (!mounted) return;
      setState(() {
        _submitting = false;
        _error = f.message;
        _fieldErrors = f.fieldErrors;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _submitting = false;
        _error = 'Unable to save the work record.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final created = _created;
    return Scaffold(
      appBar: AppBar(title: const Text('Record work')),
      body: created != null
          ? _Saved(record: created)
          : FutureBuilder<(Device, List<MaintenanceType>)>(
              future: _future,
              builder: (context, snap) {
                if (snap.connectionState != ConnectionState.done) {
                  return const LoadingView();
                }
                if (snap.hasError) {
                  final e = snap.error;
                  if (e is NotFoundFailure) {
                    return const EmptyView(
                        message:
                            'This device was not found or is not available to you.');
                  }
                  return ErrorView(
                    message: e is Failure ? e.message : 'Unable to load.',
                    onRetry: () => setState(_load),
                  );
                }
                final (device, types) = snap.data!;
                if (types.isEmpty) {
                  return const EmptyView(
                    icon: Icons.build_outlined,
                    message: 'No maintenance types exist yet. '
                        'Ask an administrator to add them.',
                  );
                }
                if (device.isArchived) {
                  return const EmptyView(
                    icon: Icons.archive_outlined,
                    message: 'This device is archived: work cannot be recorded.',
                  );
                }
                return _form(device, types);
              },
            ),
    );
  }

  Widget _form(Device device, List<MaintenanceType> types) {
    final theme = Theme.of(context);
    return Form(
      key: _formKey,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_draftRestored)
                    Card(
                      color: theme.colorScheme.secondaryContainer,
                      child: ListTile(
                        leading: const Icon(Icons.restore),
                        title: const Text('Draft restored'),
                        subtitle: const Text(
                            'Spare parts are not kept: add them again.'),
                        trailing: TextButton(
                          onPressed: _discardDraft,
                          child: const Text('Discard'),
                        ),
                      ),
                    ),
                  Card(
                    child: ListTile(
                      leading: const Icon(Icons.monitor_heart_outlined),
                      title: Text(device.name),
                      subtitle: Text([
                        device.deviceCode,
                        if (widget.ticketId != null) 'for a ticket',
                        if (widget.scheduleId != null) 'scheduled maintenance',
                      ].join(' - ')),
                    ),
                  ),
                  const SizedBox(height: 16),
                  DropdownButtonFormField<String>(
                    isExpanded: true,
                    initialValue: _typeId,
                    decoration: const InputDecoration(labelText: 'Type of work'),
                    items: [
                      for (final t in types)
                        DropdownMenuItem(value: t.id, child: Text(t.label)),
                    ],
                    onChanged: _submitting
                        ? null
                        : (v) => setState(() => _typeId = v),
                    validator: (v) => v == null ? 'Choose the type of work' : null,
                  ),
                  const SizedBox(height: 16),
                  TextFormField(
                    controller: _description,
                    enabled: !_submitting,
                    onChanged: (_) => _draft?.schedule(_snapshot),
                    minLines: 3,
                    maxLines: 8,
                    maxLength: 4000,
                    decoration: InputDecoration(
                      labelText: 'What was done',
                      alignLabelWithHint: true,
                      errorText: _fieldErrors['description'],
                    ),
                    validator: (v) => (v == null || v.trim().isEmpty)
                        ? 'Describe the work'
                        : null,
                  ),
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.schedule),
                    title: const Text('Performed at'),
                    subtitle: Text(_performedAt == null
                        ? 'Now'
                        : formatDateTime(_performedAt!)),
                    trailing: TextButton(
                      onPressed: _submitting ? null : _pickDate,
                      child: const Text('Change'),
                    ),
                  ),
                  if (_fieldErrors['performed_at'] case final e?)
                    Text(e, style: TextStyle(color: theme.colorScheme.error)),
                  const Divider(),
                  Row(
                    children: [
                      Expanded(
                        child: Text('Spare parts used',
                            style: theme.textTheme.titleSmall),
                      ),
                      TextButton.icon(
                        onPressed: _submitting ? null : () => _addPart(device),
                        icon: const Icon(Icons.add),
                        label: const Text('Add part'),
                      ),
                    ],
                  ),
                  if (_parts.isEmpty)
                    Text('None',
                        style: theme.textTheme.bodyMedium?.copyWith(
                            color: theme.colorScheme.onSurfaceVariant)),
                  for (final p in _parts)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.inventory_2_outlined),
                      title: Text(p.part.name),
                      subtitle: Text(
                          '${p.part.partNumber} - ${p.quantity} ${p.part.unit}'),
                      trailing: IconButton(
                        tooltip: 'Remove',
                        icon: const Icon(Icons.close),
                        onPressed: _submitting
                            ? null
                            : () => setState(() => _parts.remove(p)),
                      ),
                    ),
                  if (_error != null) ...[
                    const SizedBox(height: 12),
                    Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: theme.colorScheme.errorContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(_error!,
                          style: TextStyle(
                              color: theme.colorScheme.onErrorContainer)),
                    ),
                  ],
                  const SizedBox(height: 20),
                  FilledButton.icon(
                    onPressed: _submitting ? null : () => _submit(device),
                    icon: _submitting
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.save_outlined),
                    label: Text(_submitting ? 'Saving...' : 'Save work record'),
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

class _Saved extends StatelessWidget {
  const _Saved({required this.record});
  final MaintenanceRecord record;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Icon(Icons.check_circle, size: 72, color: theme.colorScheme.primary),
              const SizedBox(height: 16),
              Text('Work recorded',
                  textAlign: TextAlign.center,
                  style: theme.textTheme.headlineSmall),
              const SizedBox(height: 8),
              Text(
                '${record.type.label} work on ${record.device.name}'
                '${record.parts.isEmpty ? '' : ' with ${record.parts.length} part(s)'}.',
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              FilledButton.icon(
                onPressed: () =>
                    context.push(AppRoutes.maintenanceRecordPath(record.id)),
                icon: const Icon(Icons.add_a_photo_outlined),
                label: const Text('Add photos or open the record'),
              ),
              const SizedBox(height: 12),
              OutlinedButton(
                onPressed: () => context.pop(true),
                child: const Text('Done'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
