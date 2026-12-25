import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/utils/date_format.dart';
import '../../../core/widgets/state_views.dart';
import '../../auth/presentation/auth_controller.dart';
import '../domain/device.dart';
import '../domain/device_repository.dart';
import 'device_badges.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

class DeviceOverviewScreen extends StatefulWidget {
  const DeviceOverviewScreen({
    super.key,
    required this.deviceId,
    this.initialDevice,
  });
  final String deviceId;

  /// The device as already loaded (e.g. from a QR scan). A limited view
  /// cannot be loaded again by id, so it is shown as is.
  final Device? initialDevice;

  @override
  State<DeviceOverviewScreen> createState() => _DeviceOverviewScreenState();
}

class _DeviceOverviewScreenState extends State<DeviceOverviewScreen> {
  late Future<Device> _future;

  @override
  void initState() {
    super.initState();
    _load();
  }

  void _load() {
    final initial = widget.initialDevice;
    _future = (initial != null && initial.isLimited)
        ? Future.value(initial)
        : context.read<DeviceRepository>().getById(widget.deviceId);
  }

  /// Shows the device returned by a successful change. The page may have been
  /// closed while the request was running. The callback is a block on purpose:
  /// setState rejects (debug builds) a callback that returns a Future.
  void _deviceChanged(Device d) {
    if (!mounted) return;
    setState(() {
      _future = Future.value(d);
    });
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.device)),
      body: FutureBuilder<Device>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return LoadingView(message: context.l10n.loadingDevice);
          }
          if (snap.hasError) {
            final e = snap.error;
            if (e is NotFoundFailure) {
              return EmptyView(
                icon: Icons.search_off,
                message: context.l10n.deviceNotFound,
              );
            }
            return ErrorView(
              message: e is Failure ? e.message : context.l10n.loadDeviceFailed,
              onRetry: () => setState(_load),
            );
          }
          return _DeviceBody(
            device: snap.data!,
            onChanged: _deviceChanged,
          );
        },
      ),
    );
  }
}

class _DeviceBody extends StatelessWidget {
  const _DeviceBody({required this.device, required this.onChanged});
  final Device device;

  /// The device as returned by a successful change (e.g. its status).
  final ValueChanged<Device> onChanged;

  /// `PATCH /devices/{id}` `{status}` (engineers, administrators). Sent
  /// once; on 403 / 404 / 409 the server's message is shown.
  Future<void> _changeStatus(BuildContext context) async {
    final picked = await showDialog<DeviceStatus>(
      context: context,
      builder: (c) => SimpleDialog(
        title: Text(context.l10n.deviceStatus),
        children: [
          for (final s in const [
            DeviceStatus.active,
            DeviceStatus.underMaintenance,
            DeviceStatus.outOfService,
          ])
            SimpleDialogOption(
              onPressed: () => Navigator.of(c).pop(s),
              child: Row(
                children: [
                  Icon(
                    s == device.status
                        ? Icons.radio_button_checked
                        : Icons.radio_button_unchecked,
                  ),
                  const SizedBox(width: AppSpacing.md),
                  Text(s.labelOf(context)),
                ],
              ),
            ),
        ],
      ),
    );
    if (picked == null || picked == device.status || !context.mounted) return;
    final label = picked.labelOf(context);
    final messenger = ScaffoldMessenger.of(context);
    final l10n = context.l10n;
    try {
      final updated = await context.read<DeviceRepository>().updateStatus(
        device.id,
        picked,
      );
      onChanged(updated);
      messenger.showSnackBar(
        SnackBar(content: Text(l10n.statusChanged(label))),
      );
    } on Failure catch (f) {
      messenger.showSnackBar(SnackBar(content: Text(l10n.msg(f.message))));
    } catch (_) {
      messenger.showSnackBar(SnackBar(content: Text(l10n.somethingWrongShort)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final warranty = device.warrantyStatus();
    final expiry = device.warrantyExpiry;
    final criticality = device.criticality;
    final isStaff = context.select<AuthController, bool>(
      (a) => a.user?.userRole.isTechnicalStaff ?? false,
    );
    final manages = context.select<AuthController, bool>(
      (a) => a.user?.userRole.canManage ?? false,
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
                if (device.isLimited)
                  _Notice(
                    icon: Icons.visibility_outlined,
                    text: context.l10n.otherDepartmentNotice,
                  ),
                if (device.isArchived)
                  _Notice(
                    icon: Icons.archive_outlined,
                    text: context.l10n.archivedNotice,
                  ),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Container(
                              padding: const EdgeInsets.all(AppSpacing.md),
                              decoration: BoxDecoration(
                                color: theme.colorScheme.primaryContainer,
                                borderRadius: BorderRadius.circular(
                                  AppRadius.card,
                                ),
                              ),
                              child: Icon(
                                Icons.monitor_heart_outlined,
                                size: 32,
                                color: theme.colorScheme.onPrimaryContainer,
                              ),
                            ),
                            const SizedBox(width: AppSpacing.lg),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    device.name,
                                    style: theme.textTheme.titleLarge?.copyWith(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    context.l10n.deviceCodeLine(
                                      device.deviceCode,
                                    ),
                                    style: theme.textTheme.bodyMedium?.copyWith(
                                      color: theme.colorScheme.onSurfaceVariant,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: AppSpacing.lg),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            DeviceStatusChip(status: device.status),
                            if (criticality != null)
                              CriticalityChip(criticality: criticality),
                            if (manages &&
                                !device.isLimited &&
                                !device.isArchived)
                              ActionChip(
                                avatar: const Icon(
                                  Icons.edit_outlined,
                                  size: 18,
                                ),
                                label: Text(context.l10n.changeStatus),
                                onPressed: () => _changeStatus(context),
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                Card(
                  child: Column(
                    children: [
                      _InfoRow(
                        icon: Icons.factory_outlined,
                        label: context.l10n.manufacturer,
                        value: device.manufacturer,
                      ),
                      const Divider(height: 1),
                      _InfoRow(
                        icon: Icons.devices_other_outlined,
                        label: context.l10n.model,
                        value: device.model,
                      ),
                      const Divider(height: 1),
                      _InfoRow(
                        icon: Icons.apartment_outlined,
                        label: context.l10n.department,
                        value: device.department,
                      ),
                      const Divider(height: 1),
                      _InfoRow(
                        icon: Icons.place_outlined,
                        label: context.l10n.location,
                        value: device.location ?? context.l10n.notSpecified,
                      ),
                      if (device.serialNumber case final serial?) ...[
                        const Divider(height: 1),
                        _InfoRow(
                          icon: Icons.tag,
                          label: context.l10n.serialNumber,
                          value: serial,
                        ),
                      ],
                      if (device.currentRiskLevel case final risk?) ...[
                        const Divider(height: 1),
                        _InfoRow(
                          icon: Icons.shield_outlined,
                          label: context.l10n.riskLevel,
                          value: _capitalize(risk.name),
                        ),
                      ],
                      if (device.nextMaintenanceDueDate case final due?) ...[
                        const Divider(height: 1),
                        _InfoRow(
                          icon: Icons.event_outlined,
                          label: context.l10n.nextMaintenance,
                          value: formatDate(due),
                        ),
                      ],
                      if (!device.isLimited) ...[
                        const Divider(height: 1),
                        _InfoRow(
                          icon: Icons.verified_user_outlined,
                          label: context.l10n.warranty,
                          child: Wrap(
                            spacing: 8,
                            runSpacing: 4,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              WarrantyChip(status: warranty),
                              if (expiry != null)
                                Text(
                                  context.l10n.untilDate(formatDate(expiry)),
                                  style: theme.textTheme.bodyMedium,
                                ),
                            ],
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 20),
                FilledButton.icon(
                  icon: const Icon(Icons.report_problem_outlined),
                  label: Text(context.l10n.reportProblem),
                  onPressed: device.isArchived
                      ? null
                      : () => context.push(
                          AppRoutes.reportPath(deviceId: device.id),
                          extra: device,
                        ),
                ),
                if (isStaff && !device.isLimited) ...[
                  const SizedBox(height: AppSpacing.md),
                  if (!device.isArchived)
                    FilledButton.tonalIcon(
                      icon: const Icon(Icons.build_outlined),
                      label: Text(context.l10n.recordWork),
                      onPressed: () => context.push(
                        AppRoutes.recordWorkPath(deviceId: device.id),
                      ),
                    ),
                  const SizedBox(height: AppSpacing.md),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size.fromHeight(52),
                    ),
                    icon: const Icon(Icons.folder_open_outlined),
                    label: Text(context.l10n.technicalFile),
                    onPressed: () =>
                        context.push(AppRoutes.deviceTechnicalPath(device.id)),
                  ),
                ],
                // A limited-view device's ticket list and assistant are not available
                // (the backend answers 404 for both).
                if (!device.isLimited) ...[
                  const SizedBox(height: AppSpacing.md),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size.fromHeight(52),
                    ),
                    icon: const Icon(Icons.history),
                    label: Text(context.l10n.viewTicketHistory),
                    onPressed: () =>
                        context.push(AppRoutes.deviceTicketsPath(device.id)),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size.fromHeight(52),
                    ),
                    icon: const Icon(Icons.smart_toy_outlined),
                    label: Text(context.l10n.askAi),
                    onPressed: () => context.push(
                      AppRoutes.assistantPath(deviceId: device.id),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ],
    );
  }

  static String _capitalize(String s) =>
      s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);
}

class _Notice extends StatelessWidget {
  const _Notice({required this.icon, required this.text});
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.md),
      child: Container(
        padding: const EdgeInsets.all(AppSpacing.md),
        decoration: BoxDecoration(
          color: scheme.secondaryContainer,
          borderRadius: BorderRadius.circular(AppRadius.input),
        ),
        child: Row(
          children: [
            Icon(icon, color: scheme.onSecondaryContainer),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: Text(
                text,
                style: TextStyle(color: scheme.onSecondaryContainer),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({
    required this.icon,
    required this.label,
    this.value,
    this.child,
  });
  final IconData icon;
  final String label;
  final String? value;
  final Widget? child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.lg,
        vertical: AppSpacing.md,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: theme.colorScheme.onSurfaceVariant),
          const SizedBox(width: AppSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  label,
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: theme.colorScheme.onSurfaceVariant,
                  ),
                ),
                const SizedBox(height: 2),
                child ?? Text(value ?? '', style: theme.textTheme.bodyLarge),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
