import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/paged_list_view.dart';
import '../../../core/widgets/state_views.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../devices/domain/device_history.dart';
import '../../devices/domain/device_repository.dart';
import '../../quality/domain/quality.dart';
import '../../quality/presentation/quality_forms.dart';
import '../../tickets/domain/ticket.dart';
import '../domain/maintenance.dart';
import '../domain/maintenance_repository.dart';
import 'maintenance_record_screen.dart';
import 'work_tiles.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// A device's technical file for technical staff: history, maintenance
/// records, schedules, risk, QA and documents. Biomedical engineers and
/// administrators can also add risk assessments and QA checks (and their
/// results), and add or delete device documents.
class DeviceTechnicalScreen extends StatefulWidget {
  const DeviceTechnicalScreen({super.key, required this.deviceId});
  final String deviceId;

  @override
  State<DeviceTechnicalScreen> createState() => _DeviceTechnicalScreenState();
}

class _DeviceTechnicalScreenState extends State<DeviceTechnicalScreen> {
  final _riskList = GlobalKey<PagedListViewState<RiskAssessment>>();
  final _qaList = GlobalKey<PagedListViewState<QaRecord>>();
  final _historyList = GlobalKey<PagedListViewState<DeviceHistoryEntry>>();

  void _saved(String message) {
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
    _historyList.currentState?.reload();
  }

  Future<void> _newRisk() async {
    final r = await showRiskDialog(context, deviceId: widget.deviceId);
    if (r == null || !mounted) return;
    _riskList.currentState?.reload();
    _saved(context.l10n.riskSaved(r.riskLevel.labelOf(context)));
  }

  Future<void> _correctRisk(RiskAssessment existing) async {
    final r = await showRiskDialog(context, existing: existing);
    if (r == null || !mounted) return;
    _riskList.currentState?.reload();
    _saved(context.l10n.riskCorrected);
  }

  Future<void> _newQa() async {
    final r = await showNewQaDialog(context, deviceId: widget.deviceId);
    if (r == null || !mounted) return;
    _qaList.currentState?.reload();
    _saved(
      context.l10n.qaSaved(
        r.recordType.labelOf(context),
        r.status.labelOf(context),
      ),
    );
  }

  Future<void> _qaResult(QaRecord existing) async {
    final r = await showQaResultDialog(context, record: existing);
    if (r == null || !mounted) return;
    _qaList.currentState?.reload();
    _saved(context.l10n.qaUpdated(r.status.labelOf(context)));
  }

  @override
  Widget build(BuildContext context) {
    final deviceId = widget.deviceId;
    final manages = context.select<AuthController, bool>(
      (a) => a.user?.userRole.canManage ?? false,
    );
    final devices = context.read<DeviceRepository>();
    final maintenance = context.read<MaintenanceRepository>();
    final quality = context.read<QualityRepository>();
    return DefaultTabController(
      length: 6,
      child: Scaffold(
        appBar: AppBar(
          title: Text(context.l10n.technicalFile),
          bottom: TabBar(
            isScrollable: true,
            tabs: [
              Tab(text: context.l10n.history),
              Tab(text: context.l10n.maintenance),
              Tab(text: context.l10n.schedules),
              Tab(text: context.l10n.risk),
              Tab(text: context.l10n.qa),
              Tab(text: context.l10n.documents),
            ],
          ),
        ),
        body: TabBarView(
          children: [
            PagedListView<DeviceHistoryEntry>(
              key: _historyList,
              load: (page, size) => devices.getDeviceHistory(
                deviceId,
                page: page,
                pageSize: size,
              ),
              itemBuilder: (_, e) => _HistoryTile(entry: e),
              emptyIcon: Icons.history,
              emptyMessage: context.l10n.noHistory,
            ),
            PagedListView<MaintenanceRecord>(
              load: (page, size) => maintenance.listRecords(
                deviceId: deviceId,
                page: page,
                pageSize: size,
              ),
              itemBuilder: (_, r) => RecordTile(record: r),
              emptyIcon: Icons.build_outlined,
              emptyMessage: context.l10n.noMaintenance,
            ),
            PagedListView<MaintenanceSchedule>(
              load: (page, size) => maintenance.getDeviceSchedules(
                deviceId,
                page: page,
                pageSize: size,
              ),
              itemBuilder: (_, s) =>
                  ScheduleTile(schedule: s, showDevice: false),
              emptyIcon: Icons.event_outlined,
              emptyMessage: context.l10n.noSchedules,
            ),
            _WithAction(
              action: manages
                  ? FilledButton.tonalIcon(
                      onPressed: _newRisk,
                      icon: const Icon(Icons.add),
                      label: Text(context.l10n.newRiskAssessment),
                    )
                  : null,
              child: PagedListView<RiskAssessment>(
                key: _riskList,
                load: (page, size) => quality.getDeviceRiskAssessments(
                  deviceId,
                  page: page,
                  pageSize: size,
                ),
                itemBuilder: (_, r) => Card(
                  child: ListTile(
                    leading: const Icon(Icons.shield_outlined),
                    title: Text(
                      context.l10n.riskLine(r.riskLevel.labelOf(context)),
                    ),
                    subtitle: Text(
                      [
                        '${formatDateTime(r.assessedAt)} - ${r.assessedBy.name}',
                        ?r.notes,
                      ].join('\n'),
                    ),
                    trailing: manages ? const Icon(Icons.edit_outlined) : null,
                    onTap: manages ? () => _correctRisk(r) : null,
                  ),
                ),
                emptyIcon: Icons.shield_outlined,
                emptyMessage: context.l10n.noRisk,
              ),
            ),
            _WithAction(
              action: manages
                  ? FilledButton.tonalIcon(
                      onPressed: _newQa,
                      icon: const Icon(Icons.add),
                      label: Text(context.l10n.newQaCheck),
                    )
                  : null,
              child: PagedListView<QaRecord>(
                key: _qaList,
                load: (page, size) => quality.getDeviceQaRecords(
                  deviceId,
                  page: page,
                  pageSize: size,
                ),
                itemBuilder: (_, r) => QaTile(
                  record: r,
                  showDevice: false,
                  onTap: manages ? () => _qaResult(r) : null,
                ),
                emptyIcon: Icons.fact_check_outlined,
                emptyMessage: context.l10n.noQa,
              ),
            ),
            _Documents(deviceId: deviceId, manages: manages),
          ],
        ),
      ),
    );
  }
}

/// A tab with an optional action button above its list.
class _WithAction extends StatelessWidget {
  const _WithAction({required this.child, this.action});
  final Widget child;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    if (action == null) return child;
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.md,
            AppSpacing.md,
            AppSpacing.md,
            0,
          ),
          child: Align(
            alignment: AlignmentDirectional.centerEnd,
            child: action,
          ),
        ),
        Expanded(child: child),
      ],
    );
  }
}

class _HistoryTile extends StatelessWidget {
  const _HistoryTile({required this.entry});
  final DeviceHistoryEntry entry;

  IconData get _icon => switch (entry.type) {
    DeviceHistoryType.ticketReported => Icons.report_problem_outlined,
    DeviceHistoryType.ticketResolved => Icons.check_circle_outline,
    DeviceHistoryType.maintenanceRecord => Icons.build_outlined,
    DeviceHistoryType.riskAssessment => Icons.shield_outlined,
    DeviceHistoryType.qaRecord => Icons.fact_check_outlined,
    DeviceHistoryType.unknown => Icons.history,
  };

  @override
  Widget build(BuildContext context) {
    final e = entry;
    final VoidCallback? open = switch (e) {
      DeviceHistoryEntry(maintenanceRecordId: final id?) => () => context.push(
        AppRoutes.maintenanceRecordPath(id),
      ),
      DeviceHistoryEntry(ticketId: final id?) => () => context.push(
        AppRoutes.ticketPath(id),
      ),
      _ => null,
    };
    return Card(
      child: ListTile(
        leading: Icon(_icon),
        title: Text(e.title),
        subtitle: Text(
          [
            formatDateTime(e.at),
            ?e.subtitle,
          ].where((s) => s.isNotEmpty).join(' - '),
        ),
        trailing: open == null ? null : const Icon(Icons.chevron_right),
        onTap: open,
      ),
    );
  }
}

class _Documents extends StatefulWidget {
  const _Documents({required this.deviceId, required this.manages});
  final String deviceId;
  final bool manages;

  @override
  State<_Documents> createState() => _DocumentsState();
}

class _DocumentsState extends State<_Documents> {
  late Future<List<TicketAttachment>> _future = _fetch();
  bool _busy = false;

  Future<List<TicketAttachment>> _fetch() =>
      context.read<DeviceRepository>().getDeviceDocuments(widget.deviceId);

  // A block body: a setState callback must not return the Future.
  // `ignore`: a failure before the FutureBuilder listens (next frame) is not
  // an uncaught error; the FutureBuilder still receives and shows it.
  void _reload() => setState(() {
    _future = _fetch()..ignore();
  });

  /// One write, never retried; the list is reloaded afterwards (also after
  /// 403 / 409) so it shows the server's state.
  Future<void> _write(Future<void> Function() action, String success) async {
    final messenger = ScaffoldMessenger.of(context);
    final l10n = context.l10n;
    setState(() => _busy = true);
    try {
      await action();
      messenger.showSnackBar(SnackBar(content: Text(success)));
    } on Failure catch (f) {
      messenger.showSnackBar(SnackBar(content: Text(l10n.msg(f.message))));
    } catch (_) {
      messenger.showSnackBar(SnackBar(content: Text(l10n.somethingWrongShort)));
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _future = _fetch();
    });
  }

  Future<void> _add(ImageSource source) async {
    final XFile? file;
    try {
      file = await ImagePicker().pickImage(
        source: source,
        maxWidth: 2000,
        imageQuality: 85,
      );
    } catch (_) {
      return;
    }
    if (file == null || !mounted) return;
    final repo = context.read<DeviceRepository>();
    final path = file.path;
    await _write(
      () => repo.uploadDeviceDocument(widget.deviceId, path),
      context.l10n.documentAdded,
    );
  }

  Future<void> _delete(TicketAttachment d) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(context.l10n.deleteDocumentQuestion),
        content: Text(context.l10n.deleteDocumentBody(d.fileName)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(c).pop(false),
            child: Text(context.l10n.back),
          ),
          FilledButton(
            onPressed: () => Navigator.of(c).pop(true),
            child: Text(context.l10n.delete),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    final repo = context.read<DeviceRepository>();
    await _write(
      () => repo.deleteDeviceDocument(d.id),
      context.l10n.documentDeleted,
    );
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<List<TicketAttachment>>(
      future: _future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const LoadingView();
        }
        if (snap.hasError) {
          final e = snap.error;
          if (e is ForbiddenFailure) {
            return EmptyView(icon: Icons.lock_outline, message: e.message);
          }
          return ErrorView(
            message: e is Failure
                ? e.message
                : context.l10n.loadDocumentsFailed,
            onRetry: _reload,
          );
        }
        final docs = snap.data!;
        return ListView(
          padding: const EdgeInsets.all(AppSpacing.lg),
          children: [
            if (widget.manages)
              Wrap(
                alignment: WrapAlignment.end,
                spacing: 8,
                children: [
                  OutlinedButton.icon(
                    onPressed: _busy || docs.length >= 20
                        ? null
                        : () => _add(ImageSource.camera),
                    icon: const Icon(Icons.photo_camera_outlined),
                    label: Text(context.l10n.takePhoto),
                  ),
                  OutlinedButton.icon(
                    onPressed: _busy || docs.length >= 20
                        ? null
                        : () => _add(ImageSource.gallery),
                    icon: const Icon(Icons.photo_library_outlined),
                    label: Text(context.l10n.choosePhoto),
                  ),
                ],
              ),
            if (_busy)
              const Padding(
                padding: EdgeInsets.only(top: AppSpacing.sm),
                child: LinearProgressIndicator(),
              ),
            const SizedBox(height: AppSpacing.md),
            if (docs.isEmpty)
              EmptyView(
                icon: Icons.folder_open_outlined,
                message: context.l10n.noDocuments,
              )
            else
              Wrap(
                spacing: 12,
                runSpacing: 12,
                children: [
                  for (final d in docs)
                    DocumentThumb(
                      document: d,
                      onDelete: widget.manages && !_busy
                          ? () => _delete(d)
                          : null,
                    ),
                ],
              ),
          ],
        );
      },
    );
  }
}
