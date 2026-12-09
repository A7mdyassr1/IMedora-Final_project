import 'package:flutter/widgets.dart';

import '../core/routing/role_navigation.dart';
import '../features/devices/domain/device.dart';
import '../features/maintenance/domain/maintenance.dart';
import '../features/quality/domain/quality.dart';
import '../features/tickets/domain/ticket.dart';
import 'l10n.dart';

/// Labels shown to the user, in the app language.
///
/// The English `.label` getters in the domain layer stay as they are: some
/// are sent to the backend (e.g. the problem category inside a ticket
/// description) and must not change with the language.

extension TicketStatusText on TicketStatus {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      TicketStatus.open => l.statusOpen,
      TicketStatus.assigned => l.statusAssigned,
      TicketStatus.inProgress => l.statusInProgress,
      TicketStatus.waitingForParts => l.statusWaitingForParts,
      TicketStatus.resolved => l.statusResolved,
      TicketStatus.closed => l.statusClosed,
      TicketStatus.cancelled => l.statusCancelled,
    };
  }
}

extension TicketPriorityText on TicketPriority {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      TicketPriority.low => l.levelLow,
      TicketPriority.medium => l.levelMedium,
      TicketPriority.high => l.levelHigh,
      TicketPriority.critical => l.levelCritical,
    };
  }
}

extension ProblemCategoryText on ProblemCategory {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      ProblemCategory.notWorking => l.categoryNotWorking,
      ProblemCategory.abnormalReading => l.categoryAbnormalReading,
      ProblemCategory.physicalDamage => l.categoryPhysicalDamage,
      ProblemCategory.alarm => l.categoryAlarm,
      ProblemCategory.powerIssue => l.categoryPowerIssue,
      ProblemCategory.other => l.categoryOther,
    };
  }
}

extension DeviceStatusText on DeviceStatus {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      DeviceStatus.active => l.deviceOperational,
      DeviceStatus.underMaintenance => l.deviceUnderMaintenance,
      DeviceStatus.outOfService => l.deviceOutOfService,
      DeviceStatus.decommissioned => l.deviceDecommissioned,
    };
  }
}

extension DeviceCriticalityText on DeviceCriticality {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      DeviceCriticality.low => l.levelLow,
      DeviceCriticality.medium => l.levelMedium,
      DeviceCriticality.high => l.levelHigh,
      DeviceCriticality.critical => l.levelCritical,
    };
  }
}

extension RiskLevelText on RiskLevel {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      RiskLevel.low => l.levelLow,
      RiskLevel.medium => l.levelMedium,
      RiskLevel.high => l.levelHigh,
      RiskLevel.critical => l.levelCritical,
    };
  }
}

extension WarrantyStatusText on WarrantyStatus {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      WarrantyStatus.active => l.warrantyActive,
      WarrantyStatus.expiringSoon => l.warrantyExpiringSoon,
      WarrantyStatus.expired => l.warrantyExpired,
      WarrantyStatus.unknown => l.warrantyUnknown,
    };
  }
}

extension QaRecordTypeText on QaRecordType {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      QaRecordType.inspection => l.qaInspection,
      QaRecordType.calibration => l.qaCalibration,
      QaRecordType.compliance => l.qaCompliance,
    };
  }
}

extension QaStatusText on QaStatus {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (this) {
      QaStatus.pending => l.qaPending,
      QaStatus.pass => l.qaPass,
      QaStatus.fail => l.qaFail,
    };
  }
}

/// Maintenance types come from the backend (`name`); the known ones are
/// translated, any other name is shown as the backend sends it.
extension MaintenanceTypeText on MaintenanceType {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    return switch (name.toLowerCase()) {
      'preventive' => l.maintenancePreventive,
      'corrective' => l.maintenanceCorrective,
      'calibration' => l.qaCalibration,
      'inspection' => l.qaInspection,
      _ => label,
    };
  }
}

extension NavDestinationText on NavDestination {
  String labelOf(BuildContext context) {
    final l = context.l10n;
    if (isScan) return l.navScan;
    return switch (branch) {
      ShellBranch.home => l.navHome,
      ShellBranch.tickets => l.navTickets,
      ShellBranch.devices => l.navDevices,
      ShellBranch.ai => l.navAi,
      ShellBranch.profile => l.navProfile,
      _ => label,
    };
  }
}

/// Friendly name for `roles.name`; unknown roles as the backend sends them.
String roleLabelOf(BuildContext context, String role) {
  final l = context.l10n;
  return switch (role) {
    'admin' => l.roleAdmin,
    'biomedical_engineer' => l.roleEngineer,
    'technician' => l.roleTechnician,
    'department_user' => l.roleStaff,
    _ => role.replaceAll('_', ' '),
  };
}
