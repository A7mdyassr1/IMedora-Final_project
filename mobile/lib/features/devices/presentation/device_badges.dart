import 'package:flutter/material.dart';

import '../../../core/theme/app_tokens.dart';
import '../../../core/widgets/status_badge.dart';

import '../domain/device.dart';
import '../../../l10n/l10n.dart';

class DeviceStatusChip extends StatelessWidget {
  const DeviceStatusChip({super.key, required this.status});
  final DeviceStatus status;

  @override
  Widget build(BuildContext context) {
    final (color, icon) = switch (status) {
      DeviceStatus.active => (
        StatusColors.operational,
        Icons.check_circle_outline,
      ),
      DeviceStatus.underMaintenance => (
        StatusColors.underMaintenance,
        Icons.build_outlined,
      ),
      DeviceStatus.outOfService => (StatusColors.outOfService, Icons.block),
      DeviceStatus.decommissioned => (
        StatusColors.retired,
        Icons.archive_outlined,
      ),
    };
    return StatusBadge(
      label: status.labelOf(context),
      color: color,
      icon: icon,
    );
  }
}

class CriticalityChip extends StatelessWidget {
  const CriticalityChip({super.key, required this.criticality});
  final DeviceCriticality criticality;

  @override
  Widget build(BuildContext context) {
    final color = switch (criticality) {
      DeviceCriticality.low => AppSemantic.neutral,
      DeviceCriticality.medium => AppSemantic.info,
      DeviceCriticality.high => AppSemantic.warning,
      DeviceCriticality.critical => AppSemantic.error,
    };
    return StatusBadge(
      label: context.l10n.criticalityBadge(criticality.labelOf(context)),
      color: color,
      icon: Icons.priority_high,
    );
  }
}

class WarrantyChip extends StatelessWidget {
  const WarrantyChip({super.key, required this.status});
  final WarrantyStatus status;

  @override
  Widget build(BuildContext context) {
    final color = switch (status) {
      WarrantyStatus.active => AppSemantic.success,
      WarrantyStatus.expiringSoon => AppSemantic.warning,
      WarrantyStatus.expired => AppSemantic.error,
      WarrantyStatus.unknown => AppSemantic.neutral,
    };
    return StatusBadge(
      label: status.labelOf(context),
      color: color,
      icon: Icons.verified_user_outlined,
    );
  }
}
