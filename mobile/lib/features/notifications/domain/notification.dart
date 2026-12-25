// `NotificationResponse` (GET /notifications).
//
// `type` is free text on the server: known values map to [NotificationType],
// anything new (or null) falls back to [NotificationType.other] and is shown
// as a generic notification. Title and body are complete sentences.

enum NotificationType {
  ticketCreated('ticket_created'),
  ticketAssigned('ticket_assigned'),
  ticketStatusChanged('ticket_status_changed'),
  ticketResolved('ticket_resolved'),
  deviceAlert('device_alert'),
  riskLevelChanged('risk_level_changed'),
  maintenanceDue('maintenance_due'),
  qaDue('qa_due'),
  contractExpiring('contract_expiring'),
  contractExpired('contract_expired'),
  partLowStock('part_low_stock'),
  passwordResetRequested('password_reset_requested'),
  other('other');

  const NotificationType(this.apiValue);

  /// The server's `type` string.
  final String apiValue;

  static NotificationType fromApi(String? value) {
    for (final t in values) {
      if (t.apiValue == value) return t;
    }
    return NotificationType.other;
  }
}

/// Named AppNotification to avoid clashing with Flutter's own Notification.
class AppNotification {
  const AppNotification({
    required this.id,
    required this.type,
    required this.title,
    required this.createdAt,
    this.body,
    this.relatedTicketId,
    this.ticketNumber,
    this.isRead = false,
    this.readAt,
  });

  final String id;
  final NotificationType type;
  final String title;
  final String? body;

  /// Opens the ticket when tapped.
  final String? relatedTicketId;
  final String? ticketNumber;
  final bool isRead;
  final DateTime createdAt;
  final DateTime? readAt;

  AppNotification markRead(DateTime at) => AppNotification(
        id: id,
        type: type,
        title: title,
        body: body,
        relatedTicketId: relatedTicketId,
        ticketNumber: ticketNumber,
        isRead: true,
        createdAt: createdAt,
        readAt: at,
      );
}

/// One page of `GET /notifications` plus the caller's total unread count
/// (for the bell badge, independent of the page).
class NotificationPage {
  const NotificationPage({
    required this.items,
    required this.total,
    required this.page,
    required this.pageSize,
    required this.unreadCount,
  });
  final List<AppNotification> items;
  final int total;
  final int page;
  final int pageSize;
  final int unreadCount;

  bool get hasMore => page * pageSize < total;
}
