import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/widgets/state_views.dart';
import '../../tickets/presentation/tickets_controller.dart' show LoadStatus;
import 'notification_tile.dart';
import 'notifications_controller.dart';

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
        title: const Text('Notifications'),
        actions: [
          if (canMarkAll)
            // An icon: a text button does not fit the bar with large text.
            IconButton(
              tooltip: 'Mark all read',
              onPressed: c.markAllAsRead,
              icon: const Icon(Icons.done_all),
            ),
        ],
      ),
      body: switch (c.status) {
        LoadStatus.idle ||
        LoadStatus.loading =>
          const LoadingView(message: 'Loading notifications...'),
        LoadStatus.error => ErrorView(
            message: c.error ?? 'Unable to load notifications.',
            onRetry: () => c.load(),
          ),
        LoadStatus.loaded => c.items.isEmpty
            ? const EmptyView(
                icon: Icons.notifications_none,
                message: 'No notifications yet.',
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
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        itemCount: c.items.length + (c.hasMore ? 1 : 0),
                        separatorBuilder: (_, _) => const Divider(height: 1),
                        itemBuilder: (context, i) => i < c.items.length
                            ? NotificationTile(notification: c.items[i])
                            : Padding(
                                padding: const EdgeInsets.all(16),
                                child: Center(
                                  child: c.loadingMore
                                      ? const CircularProgressIndicator()
                                      : TextButton(
                                          onPressed: c.loadMore,
                                          child: const Text('Load more'),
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
