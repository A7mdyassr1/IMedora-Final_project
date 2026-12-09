import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../features/auth/presentation/auth_controller.dart';
import '../auth/user_role.dart';
import '../routing/app_router.dart';
import '../routing/role_navigation.dart';
import '../../core/theme/app_tokens.dart';
import '../../l10n/l10n.dart';

/// App shell: bottom bar on phones, NavigationRail on tablets.
/// The destinations depend on the signed-in user's role
/// (see [destinationsFor]). Scan is an ACTION, not a tab: it pushes the
/// full-screen scanner.
class MainScaffold extends StatelessWidget {
  const MainScaffold({super.key, required this.shell});
  final StatefulNavigationShell shell;

  void _onTap(BuildContext context, NavDestination dest) {
    final branch = dest.branch;
    if (branch == null) {
      context.push(AppRoutes.scan);
      return;
    }
    shell.goBranch(branch, initialLocation: branch == shell.currentIndex);
  }

  @override
  Widget build(BuildContext context) {
    final role = context.select<AuthController, UserRole>(
      (a) => a.user?.userRole ?? UserRole.unknown,
    );
    final destinations = destinationsFor(role);
    // -1 when the current branch has no item in this role's bar
    // (e.g. a technician who opened the AI assistant from Home).
    final selected = destinations.indexWhere(
      (d) => d.branch == shell.currentIndex,
    );
    final wide = MediaQuery.sizeOf(context).width >= 720;

    if (wide) {
      return Scaffold(
        body: Row(
          children: [
            NavigationRail(
              selectedIndex: selected < 0 ? null : selected,
              onDestinationSelected: (i) => _onTap(context, destinations[i]),
              labelType: NavigationRailLabelType.all,
              destinations: [
                for (final d in destinations)
                  NavigationRailDestination(
                    icon: Icon(d.icon),
                    selectedIcon: Icon(d.selectedIcon),
                    label: Text(d.labelOf(context)),
                  ),
              ],
            ),
            const VerticalDivider(width: 1),
            Expanded(child: shell),
          ],
        ),
      );
    }

    return Scaffold(
      body: shell,
      bottomNavigationBar: _BottomBar(
        destinations: destinations,
        current: selected,
        onTap: (d) => _onTap(context, d),
      ),
    );
  }
}

class _BottomBar extends StatelessWidget {
  const _BottomBar({
    required this.destinations,
    required this.current,
    required this.onTap,
  });
  final List<NavDestination> destinations;
  final int current;
  final ValueChanged<NavDestination> onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Material(
      color: scheme.surfaceContainer,
      elevation: 3,
      child: SafeArea(
        top: false,
        // A fixed-height bar: labels grow with the text size only up to
        // 1.2x (as Material's own navigation bar), the rest of the app fully.
        child: MediaQuery.withClampedTextScaling(
          maxScaleFactor: 1.2,
          child: SizedBox(
            height: 72,
            child: Row(
              children: [
                for (var i = 0; i < destinations.length; i++)
                  Expanded(
                    child: destinations[i].isScan
                        ? _ScanButton(
                            label: destinations[i].labelOf(context),
                            onTap: () => onTap(destinations[i]),
                          )
                        : _NavItem(
                            dest: destinations[i],
                            selected: current == i,
                            onTap: () => onTap(destinations[i]),
                          ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _NavItem extends StatelessWidget {
  const _NavItem({
    required this.dest,
    required this.selected,
    required this.onTap,
  });
  final NavDestination dest;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final color = selected ? scheme.primary : scheme.onSurfaceVariant;
    return Semantics(
      button: true,
      selected: selected,
      label: dest.labelOf(context),
      child: InkWell(
        onTap: onTap,
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(selected ? dest.selectedIcon : dest.icon, color: color),
            const SizedBox(height: AppSpacing.xs),
            Text(
              dest.labelOf(context),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.labelSmall
                  ?.copyWith(color: color),
            ),
          ],
        ),
      ),
    );
  }
}

class _ScanButton extends StatelessWidget {
  const _ScanButton({required this.label, required this.onTap});
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Semantics(
      button: true,
      label: context.l10n.scanDevice,
      child: InkWell(
        onTap: onTap,
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Material(
              color: scheme.primary,
              shape: const CircleBorder(),
              elevation: 4,
              child: SizedBox(
                width: 46,
                height: 46,
                child: Icon(
                  Icons.qr_code_scanner,
                  color: scheme.onPrimary,
                  size: 26,
                ),
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                color: scheme.primary,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
