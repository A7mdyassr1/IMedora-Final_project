import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'settings_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

class NotificationSettingsScreen extends StatelessWidget {
  const NotificationSettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final c = context.watch<SettingsController>();
    final s = c.settings;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.notificationSettings)),
      body: ListView(
        padding: const EdgeInsets.all(AppSpacing.lg),
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Card(
                    child: Column(
                      children: [
                        SwitchListTile(
                          secondary: const Icon(
                            Icons.confirmation_number_outlined,
                          ),
                          title: Text(context.l10n.ticketUpdates),
                          subtitle: Text(context.l10n.ticketUpdatesHint),
                          value: s.ticketUpdates,
                          onChanged: c.setTicketUpdates,
                        ),
                        const Divider(height: 1),
                        SwitchListTile(
                          secondary: const Icon(Icons.warning_amber_outlined),
                          title: Text(context.l10n.deviceAlerts),
                          subtitle: Text(context.l10n.deviceAlertsHint),
                          value: s.deviceAlerts,
                          onChanged: c.setDeviceAlerts,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  Text(
                    context.l10n.notificationSettingsNote,
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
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
