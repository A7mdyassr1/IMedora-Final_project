import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../domain/notification.dart';
import '../domain/notification_repository.dart';

/// Notifications through the backend. Mark-read calls are idempotent on
/// the server, but are still sent once per tap.
class ApiNotificationRepository implements NotificationRepository {
  ApiNotificationRepository(this._api);

  final ApiClient _api;

  @override
  Future<NotificationPage> getNotifications({
    int page = 1,
    int pageSize = 20,
    bool unreadOnly = false,
  }) async {
    final j = await _api.get('/notifications', query: {
      'page': page,
      'page_size': pageSize,
      if (unreadOnly) 'unread_only': true,
    }) as Map<String, dynamic>;
    return NotificationPage(
      items: [
        for (final n in (j['items'] as List? ?? const []))
          notificationFromJson(n as Map<String, dynamic>),
      ],
      total: (j['total'] as num?)?.toInt() ?? 0,
      page: (j['page'] as num?)?.toInt() ?? page,
      pageSize: (j['page_size'] as num?)?.toInt() ?? pageSize,
      unreadCount: (j['unread_count'] as num?)?.toInt() ?? 0,
    );
  }

  @override
  Future<void> markAsRead(String id) =>
      _api.patch('/notifications/${Uri.encodeComponent(id)}/read');

  @override
  Future<int> markAllAsRead() async {
    final j = await _api.post('/notifications/read-all');
    return (j is Map ? (j['updated'] as num?)?.toInt() : null) ?? 0;
  }
}

AppNotification notificationFromJson(Map<String, dynamic> j) => AppNotification(
      id: j['id'] as String,
      type: NotificationType.fromApi(j['type'] as String?),
      title: j['title'] as String? ?? '',
      body: j['body'] as String?,
      relatedTicketId: j['related_ticket_id'] as String?,
      ticketNumber: j['ticket_number'] as String?,
      isRead: j['is_read'] as bool? ?? false,
      readAt: parseDateTime(j['read_at']),
      createdAt: parseDateTime(j['created_at']) ?? DateTime.now(),
    );
