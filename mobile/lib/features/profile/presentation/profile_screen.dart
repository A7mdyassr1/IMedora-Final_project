import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';

import '../../../core/constants/app_config.dart';
import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/widgets/authenticated_image.dart';
import '../../auth/presentation/auth_controller.dart';
import '../domain/app_settings.dart';
import '../domain/role_label.dart';
import 'settings_controller.dart';

class ProfileScreen extends StatelessWidget {
  const ProfileScreen({super.key});

  String _initials(String name) {
    final parts = name
        .split(RegExp(r'\s+'))
        .where((p) => p.isNotEmpty && !p.endsWith('.')) // skip "Dr."
        .toList();
    if (parts.isEmpty) return '?';
    final first = parts.first[0];
    final second = parts.length > 1 ? parts[1][0] : '';
    return (first + second).toUpperCase();
  }

  Future<void> _confirmLogout(BuildContext context) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Log out?'),
        content: const Text("You'll need to sign in again to use IMedora."),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(96, 44)),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Log out'),
          ),
        ],
      ),
    );
    if (ok == true && context.mounted) {
      await context.read<AuthController>().logout();
    }
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthController>().user;
    final settings = context.watch<SettingsController>();
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    // Briefly null while logging out (the router is about to leave this page).
    if (user == null) return const SizedBox.shrink();

    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Row(
                        children: [
                          _Avatar(
                            initials: _initials(user.fullName),
                            avatarUrl: user.avatarUrl,
                          ),
                          const SizedBox(width: 16),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(user.fullName,
                                    style: theme.textTheme.titleLarge
                                        ?.copyWith(fontWeight: FontWeight.w700)),
                                const SizedBox(height: 6),
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 10, vertical: 4),
                                  decoration: BoxDecoration(
                                    color: scheme.secondaryContainer,
                                    borderRadius: BorderRadius.circular(20),
                                  ),
                                  child: Text(
                                    roleLabel(user.role),
                                    style: theme.textTheme.labelMedium?.copyWith(
                                        color: scheme.onSecondaryContainer,
                                        fontWeight: FontWeight.w600),
                                  ),
                                ),
                              ],
                            ),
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
                            icon: Icons.email_outlined,
                            label: 'Email',
                            value: user.email),
                        const Divider(height: 1),
                        _InfoRow(
                            icon: Icons.local_hospital_outlined,
                            label: 'Hospital',
                            value: user.hospitalName),
                        // Technical staff usually have no department.
                        if (user.departmentName case final dept?
                            when dept.isNotEmpty) ...[
                          const Divider(height: 1),
                          _InfoRow(
                              icon: Icons.apartment_outlined,
                              label: 'Department',
                              value: dept),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(height: 20),
                  const _SectionTitle('Appearance'),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: SizedBox(
                        width: double.infinity,
                        child: SegmentedButton<AppThemeMode>(
                          showSelectedIcon: false,
                          segments: const [
                            ButtonSegment(
                              value: AppThemeMode.system,
                              icon: Icon(Icons.brightness_auto_outlined),
                              label: Text('System'),
                            ),
                            ButtonSegment(
                              value: AppThemeMode.light,
                              icon: Icon(Icons.light_mode_outlined),
                              label: Text('Light'),
                            ),
                            ButtonSegment(
                              value: AppThemeMode.dark,
                              icon: Icon(Icons.dark_mode_outlined),
                              label: Text('Dark'),
                            ),
                          ],
                          selected: {settings.settings.themeMode},
                          onSelectionChanged: (s) =>
                              settings.setThemeMode(s.first),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 20),
                  const _SectionTitle('Settings'),
                  Card(
                    child: Column(
                      children: [
                        ListTile(
                          leading: const Icon(Icons.password_outlined),
                          title: const Text('Change password'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () => context.push(AppRoutes.changePassword),
                        ),
                        const Divider(height: 1),
                        ListTile(
                          leading: const Icon(Icons.notifications_outlined),
                          title: const Text('Notification settings'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () =>
                              context.push(AppRoutes.notificationSettings),
                        ),
                        const Divider(height: 1),
                        ListTile(
                          leading: Icon(Icons.logout, color: scheme.error),
                          title: Text('Log out',
                              style: TextStyle(color: scheme.error)),
                          onTap: () => _confirmLogout(context),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 24),
                  Text(
                    'IMedora Mobile v${AppConfig.appVersion}'
                    '${AppConfig.useMock ? ' (demo data)' : ''}',
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: scheme.onSurfaceVariant),
                  ),
                  const SizedBox(height: 16),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// The profile picture (or initials) with a button to change or remove it.
/// `avatar_url` changes with every new picture, so it is the image's key.
class _Avatar extends StatefulWidget {
  const _Avatar({required this.initials, required this.avatarUrl});
  final String initials;
  final String? avatarUrl;

  @override
  State<_Avatar> createState() => _AvatarState();
}

class _AvatarState extends State<_Avatar> {
  bool _busy = false;

  Future<void> _change() async {
    final hasPicture = widget.avatarUrl != null;
    final choice = await showModalBottomSheet<String>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(
            leading: const Icon(Icons.photo_camera_outlined),
            title: const Text('Take a photo'),
            onTap: () => Navigator.of(c).pop('camera'),
          ),
          ListTile(
            leading: const Icon(Icons.photo_library_outlined),
            title: const Text('Choose from gallery'),
            onTap: () => Navigator.of(c).pop('gallery'),
          ),
          if (hasPicture)
            ListTile(
              leading: const Icon(Icons.delete_outline),
              title: const Text('Remove picture'),
              onTap: () => Navigator.of(c).pop('remove'),
            ),
        ]),
      ),
    );
    if (choice == null || !mounted) return;
    final auth = context.read<AuthController>();
    final messenger = ScaffoldMessenger.of(context);
    String? path;
    if (choice != 'remove') {
      try {
        // Small JPEG: well under the 2 MB limit.
        final file = await ImagePicker().pickImage(
          source: choice == 'camera' ? ImageSource.camera : ImageSource.gallery,
          maxWidth: 1024,
          maxHeight: 1024,
          imageQuality: 85,
        );
        path = file?.path;
      } catch (_) {
        messenger.showSnackBar(const SnackBar(
            content: Text('Could not open the camera or gallery.')));
        return;
      }
      if (path == null) return;
    }
    if (!mounted) return;
    setState(() => _busy = true);
    try {
      if (path == null) {
        await auth.removeAvatar();
        messenger.showSnackBar(
            const SnackBar(content: Text('Profile picture removed.')));
      } else {
        await auth.uploadAvatar(path);
        messenger.showSnackBar(
            const SnackBar(content: Text('Profile picture updated.')));
      }
    } on Failure catch (f) {
      messenger.showSnackBar(SnackBar(content: Text(f.message)));
    } catch (_) {
      messenger.showSnackBar(const SnackBar(
          content: Text('Something went wrong. Try again.')));
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final url = widget.avatarUrl;
    final api = context.read<ApiClient?>();
    final resolved = url == null ? null : (api?.resolveUrl(url) ?? url);
    return Semantics(
      label: 'Profile picture',
      button: true,
      child: Stack(clipBehavior: Clip.none, children: [
        CircleAvatar(
          radius: 32,
          backgroundColor: scheme.primaryContainer,
          child: resolved == null
              ? Text(
                  widget.initials,
                  style: theme.textTheme.titleLarge?.copyWith(
                      color: scheme.onPrimaryContainer,
                      fontWeight: FontWeight.w700),
                )
              : ClipOval(
                  child: SizedBox.square(
                    dimension: 64,
                    child: AuthenticatedImage(
                        key: ValueKey(resolved),
                        url: resolved,
                        fit: BoxFit.cover),
                  ),
                ),
        ),
        if (_busy)
          const Positioned.fill(
            child: Center(child: CircularProgressIndicator()),
          ),
        Positioned(
          right: -10,
          bottom: -10,
          child: IconButton.filledTonal(
            tooltip: 'Change profile picture',
            onPressed: _busy ? null : _change,
            icon: const Icon(Icons.photo_camera_outlined, size: 18),
          ),
        ),
      ]),
    );
  }
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.text);
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Text(text,
          style: Theme.of(context)
              .textTheme
              .titleSmall
              ?.copyWith(fontWeight: FontWeight.w700)),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.icon, required this.label, required this.value});
  final IconData icon;
  final String label;
  final String value;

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
                Text(value, style: theme.textTheme.bodyLarge),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
