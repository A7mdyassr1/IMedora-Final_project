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

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Device')),
      body: FutureBuilder<Device>(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) {
            return const LoadingView(message: 'Loading device...');
          }
          if (snap.hasError) {
            final e = snap.error;
            if (e is NotFoundFailure) {
              return const EmptyView(
                icon: Icons.search_off,
                message: 'This device was not found or is not available to you.',
              );
            }
            return ErrorView(
              message: e is Failure
                  ? e.message
                  : 'Unable to load device information.',
              onRetry: () => setState(_load),
            );
          }
          return _DeviceBody(
            device: snap.data!,
            onChanged: (d) => setState(() => _future = Future.value(d)),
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
        title: const Text('Device status'),
        children: [
          for (final s in const [
            DeviceStatus.active,
            DeviceStatus.underMaintenance,
            DeviceStatus.outOfService,
          ])
            SimpleDialogOption(
              onPressed: () => Navigator.of(c).pop(s),
              child: Row(children: [
                Icon(s == device.status
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked),
                const SizedBox(width: 12),
                Text(s.label),
              ]),
            ),
        ],
      ),
    );
    if (picked == null || picked == device.status || !context.mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    try {
      final updated =
          await context.read<DeviceRepository>().updateStatus(device.id, picked);
      onChanged(updated);
      messenger.showSnackBar(
          SnackBar(content: Text('Status changed to ${updated.status.label}.')));
    } on Failure catch (f) {
      messenger.showSnackBar(SnackBar(content: Text(f.message)));
    } catch (_) {
      messenger.showSnackBar(
          const SnackBar(content: Text('Something went wrong. Try again.')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final warranty = device.warrantyStatus();
    final expiry = device.warrantyExpiry;
    final criticality = device.criticality;
    final isStaff = context.select<AuthController, bool>(
        (a) => a.user?.userRole.isTechnicalStaff ?? false);
    final manages = context.select<AuthController, bool>(
        (a) => a.user?.userRole.canManage ?? false);

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (device.isLimited)
                  const _Notice(
                    icon: Icons.visibility_outlined,
                    text: 'This device belongs to another department. Only '
                        'basic information is shown. You can still report a '
                        'problem.',
                  ),
                if (device.isArchived)
                  const _Notice(
                    icon: Icons.archive_outlined,
                    text: 'This device is archived. Its history can be read, '
                        'but new problems cannot be reported.',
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
                              padding: const EdgeInsets.all(12),
                              decoration: BoxDecoration(
                                color: theme.colorScheme.primaryContainer,
                                borderRadius: BorderRadius.circular(14),
                              ),
                              child: Icon(Icons.monitor_heart_outlined,
                                  size: 32,
                                  color: theme.colorScheme.onPrimaryContainer),
                            ),
                            const SizedBox(width: 16),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(device.name,
                                      style: theme.textTheme.titleLarge
                                          ?.copyWith(
                                              fontWeight: FontWeight.w700)),
                                  const SizedBox(height: 2),
                                  Text('Device code: ${device.deviceCode}',
                                      style: theme.textTheme.bodyMedium
                                          ?.copyWith(
                                              color: theme.colorScheme
                                                  .onSurfaceVariant)),
                                ],
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 16),
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            DeviceStatusChip(status: device.status),
                            if (criticality != null)
                              CriticalityChip(criticality: criticality),
                            if (manages && !device.isLimited && !device.isArchived)
                              ActionChip(
                                avatar: const Icon(Icons.edit_outlined, size: 18),
                                label: const Text('Change status'),
                                onPressed: () => _changeStatus(context),
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                Card(
                  child: Column(
                    children: [
                      _InfoRow(
                          icon: Icons.factory_outlined,
                          label: 'Manufacturer',
                          value: device.manufacturer),
                      const Divider(height: 1),
                      _InfoRow(
                          icon: Icons.devices_other_outlined,
                          label: 'Model',
                          value: device.model),
                      const Divider(height: 1),
                      _InfoRow(
                          icon: Icons.apartment_outlined,
                          label: 'Department',
                          value: device.department),
                      const Divider(height: 1),
                      _InfoRow(
                          icon: Icons.place_outlined,
                          label: 'Location',
                          value: device.location ?? 'Not specified'),
                      if (device.serialNumber case final serial?) ...[
                        const Divider(height: 1),
                        _InfoRow(
                            icon: Icons.tag,
                            label: 'Serial number',
                            value: serial),
                      ],
                      if (device.currentRiskLevel case final risk?) ...[
                        const Divider(height: 1),
                        _InfoRow(
                            icon: Icons.shield_outlined,
                            label: 'Risk level',
                            value: _capitalize(risk.name)),
                      ],
                      if (device.nextMaintenanceDueDate case final due?) ...[
                        const Divider(height: 1),
                        _InfoRow(
                            icon: Icons.event_outlined,
                            label: 'Next maintenance',
                            value: formatDate(due)),
                      ],
                      if (!device.isLimited) ...[
                        const Divider(height: 1),
                        _InfoRow(
                          icon: Icons.verified_user_outlined,
                          label: 'Warranty',
                          child: Wrap(
                            spacing: 8,
                            runSpacing: 4,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              WarrantyChip(status: warranty),
                              if (expiry != null)
                                Text('until ${formatDate(expiry)}',
                                    style: theme.textTheme.bodyMedium),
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
                  label: const Text('Report Problem'),
                  onPressed: device.isArchived
                      ? null
                      : () => context.push(
                          AppRoutes.reportPath(deviceId: device.id),
                          extra: device),
                ),
                if (isStaff && !device.isLimited) ...[
                  const SizedBox(height: 12),
                  if (!device.isArchived)
                    FilledButton.tonalIcon(
                      icon: const Icon(Icons.build_outlined),
                      label: const Text('Record Work'),
                      onPressed: () => context.push(
                          AppRoutes.recordWorkPath(deviceId: device.id)),
                    ),
                  const SizedBox(height: 12),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                        minimumSize: const Size.fromHeight(52)),
                    icon: const Icon(Icons.folder_open_outlined),
                    label: const Text('Technical File'),
                    onPressed: () => context
                        .push(AppRoutes.deviceTechnicalPath(device.id)),
                  ),
                ],
                // A limited-view device's ticket list is not available (404).
                if (!device.isLimited) ...[
                  const SizedBox(height: 12),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                        minimumSize: const Size.fromHeight(52)),
                    icon: const Icon(Icons.history),
                    label: const Text('View Ticket History'),
                    onPressed: () => context
                        .push(AppRoutes.deviceTicketsPath(device.id)),
                  ),
                ],
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                      minimumSize: const Size.fromHeight(52)),
                  icon: const Icon(Icons.smart_toy_outlined),
                  label: const Text('Ask AI'),
                  onPressed: () => context
                      .push(AppRoutes.assistantPath(deviceId: device.id)),
                ),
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
      padding: const EdgeInsets.only(bottom: 12),
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: scheme.secondaryContainer,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            Icon(icon, color: scheme.onSecondaryContainer),
            const SizedBox(width: 8),
            Expanded(
              child: Text(text,
                  style: TextStyle(color: scheme.onSecondaryContainer)),
            ),
          ],
        ),
      ),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.icon, required this.label, this.value, this.child});
  final IconData icon;
  final String label;
  final String? value;
  final Widget? child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: theme.colorScheme.onSurfaceVariant),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label,
                    style: theme.textTheme.labelMedium
                        ?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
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
