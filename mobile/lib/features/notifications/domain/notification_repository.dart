import 'notification.dart';

/// UI depends on this interface only. There is no push: the app polls
/// (on open, on resume and every ~60 s in the foreground).
abstract class NotificationRepository {
  /// `GET /notifications`, newest first.
  Future<NotificationPage> getNotifications({
    int page = 1,
    int pageSize = 20,
    bool unreadOnly = false,
  });

  /// `PATCH /notifications/{id}/read` (idempotent). Throws
  /// [NotFoundFailure] if unknown.
  Future<void> markAsRead(String id);

  /// `POST /notifications/read-all`: how many were marked read.
  Future<int> markAllAsRead();
}
