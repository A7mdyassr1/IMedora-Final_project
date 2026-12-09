import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/widgets/state_views.dart';
import '../../tickets/presentation/tickets_controller.dart' show LoadStatus;
import 'notification_tile.dart';
import 'notifications_controller.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) context.read<NotificationsController>().ensureLoaded();
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = context.watch<NotificationsController>();
    final canMarkAll = c.status == LoadStatus.loaded && c.unreadCount > 0;

    return Scaffold(
      appBar: AppBar(
        title: Text(context.l10n.notifications),
        actions: [
          if (canMarkAll)
            // An icon: a text button does not fit the bar with large text.
            IconButton(
              tooltip: context.l10n.markAllRead,
              onPressed: c.markAllAsRead,
              icon: const Icon(Icons.done_all),
            ),
        ],
      ),
      body: switch (c.status) {
        LoadStatus.idle || LoadStatus.loading => LoadingView(
          message: context.l10n.loadingNotifications,
        ),
        LoadStatus.error => ErrorView(
          message: c.error ?? context.l10n.msgLoadNotifications,
          onRetry: () => c.load(),
        ),
        LoadStatus.loaded =>
          c.items.isEmpty
              ? EmptyView(
                  icon: Icons.notifications_none,
                  message: context.l10n.noNotifications,
                )
              : Align(
                  alignment: Alignment.topCenter,
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 720),
                    child: RefreshIndicator(
                      onRefresh: () => c.load(silent: true),
                      child: NotificationListener<ScrollNotification>(
                        // Infinite scroll: the next page near the end.
                        onNotification: (n) {
                          if (n.metrics.extentAfter < 300) c.loadMore();
                          return false;
                        },
                        child: ListView.separated(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: const EdgeInsets.symmetric(
                            vertical: AppSpacing.sm,
                          ),
                          itemCount: c.items.length + (c.hasMore ? 1 : 0),
                          separatorBuilder: (_, _) => const Divider(height: 1),
                          itemBuilder: (context, i) => i < c.items.length
                              ? NotificationTile(notification: c.items[i])
                              : Padding(
                                  padding: const EdgeInsets.all(AppSpacing.lg),
                                  child: Center(
                                    child: c.loadingMore
                                        ? const CircularProgressIndicator()
                                        : TextButton(
                                            onPressed: c.loadMore,
                                            child: Text(context.l10n.loadMore),
                                          ),
                                  ),
                                ),
                        ),
                      ),
                    ),
                  ),
                ),
      },
    );
  }
}
