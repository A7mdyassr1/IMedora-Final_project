import 'package:flutter/material.dart';

import '../auth/user_role.dart';

/// Shell branches, in the order declared in `buildRouter`.
class ShellBranch {
  ShellBranch._();
  static const home = 0;
  static const tickets = 1;
  static const devices = 2;
  static const ai = 3;
  static const profile = 4;
}

/// One item of the bottom bar / navigation rail.
/// [branch] is null for the Scan action (it pushes the scanner).
class NavDestination {
  const NavDestination(this.label, this.icon, this.selectedIcon, this.branch);
  final String label;
  final IconData icon;
  final IconData selectedIcon;
  final int? branch;

  bool get isScan => branch == null;
}

const _home = NavDestination(
    'Home', Icons.home_outlined, Icons.home, ShellBranch.home);
const _scan =
    NavDestination('Scan', Icons.qr_code_scanner, Icons.qr_code_scanner, null);
const _tickets = NavDestination('Tickets', Icons.confirmation_number_outlined,
    Icons.confirmation_number, ShellBranch.tickets);
const _devices = NavDestination('Devices', Icons.medical_services_outlined,
    Icons.medical_services, ShellBranch.devices);
const _ai = NavDestination(
    'AI', Icons.smart_toy_outlined, Icons.smart_toy, ShellBranch.ai);
const _profile = NavDestination(
    'Profile', Icons.person_outline, Icons.person, ShellBranch.profile);

/// Navigation per role (approved prompt §4). Built from `GET /auth/me`
/// `role`, never from local settings.
/// - Clinical staff keep the original bar: Home, Scan, Tickets, AI, Profile.
/// - Technical staff: Home, Scan, Tickets, Devices, Profile (the AI
///   assistant stays reachable from Home and from a device).
List<NavDestination> destinationsFor(UserRole role) => role.isTechnicalStaff
    ? const [_home, _scan, _tickets, _devices, _profile]
    : const [_home, _scan, _tickets, _ai, _profile];

/// Route prefixes reserved for technical staff (their screens arrive in
/// Checkpoint 3). Clinical staff are redirected away from them; the server
/// answers 403 anyway.
const staffOnlyPrefixes = <String>[
  '/work',
  '/triage',
  '/maintenance',
  '/parts',
  '/qa',
  '/risk',
];

bool canOpenLocation(UserRole role, String location) {
  if (role.isTechnicalStaff) return true;
  return !staffOnlyPrefixes
      .any((p) => location == p || location.startsWith('$p/'));
}
