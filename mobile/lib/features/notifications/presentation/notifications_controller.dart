import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../../core/errors/failures.dart';
import '../../auth/presentation/auth_controller.dart';
import '../../tickets/presentation/tickets_controller.dart' show LoadStatus;
import '../domain/notification.dart';
import '../domain/notification_repository.dart';

/// Shared notifications state: Home (bell badge + preview) and the
/// Notifications screen read the same list and the same unread count.
///
/// There is no push (approved prompt §5.1): the list is refreshed when it is
/// opened, when the app comes back to the foreground ([onResumed]) and every
/// [pollInterval] while the app is in the foreground and signed in.
class NotificationsController extends ChangeNotifier {
  NotificationsController(
    this._repo,
    this._auth, {
    this.pollInterval = const Duration(seconds: 60),
    this.pageSize = 20,
  }) {
    _auth.addListener(_onAuthChanged);
    _updatePolling();
  }

  final NotificationRepository _repo;
  final AuthController _auth;

  /// Null disables polling (tests).
  final Duration? pollInterval;
  final int pageSize;

  LoadStatus _status = LoadStatus.idle;
  List<AppNotification> _items = const [];
  int _unread = 0;
  int _page = 0;
  bool _hasMore = false;
  bool _loadingMore = false;
  String? _error;
  int _loadId = 0;
  bool _disposed = false;
  bool _foreground = true;
  Timer? _timer;

  LoadStatus get status => _status;
  List<AppNotification> get items => _items;
  String? get error => _error;

  /// All unread notifications of the user (the server's `unread_count`),
  /// not only those of the loaded pages.
  int get unreadCount => _unread;
  bool get hasMore => _hasMore;
  bool get loadingMore => _loadingMore;

  void ensureLoaded() {
    if (_status == LoadStatus.idle) load();
  }

  /// Loads the first page. [silent] keeps the current list on screen (and
  /// on errors), and keeps the older pages already loaded.
  Future<void> load({bool silent = false}) async {
    if (!_auth.isAuthenticated) return;
    final id = ++_loadId;
    final keepData = silent && _status == LoadStatus.loaded;
    if (!keepData) {
      _status = LoadStatus.loading;
      _error = null;
      _notify();
    }
    try {
      final result = await _repo.getNotifications(pageSize: pageSize);
      if (id != _loadId || _disposed) return;
      final fresh = {for (final n in result.items) n.id};
      _items = [
        ...result.items,
        // Older pages already loaded (silent refresh only).
        if (keepData)
          for (final n in _items.skip(result.items.length))
            if (!fresh.contains(n.id)) n,
      ];
      _unread = result.unreadCount;
      if (!keepData) {
        _page = 1;
        _hasMore = result.hasMore;
      } else {
        _hasMore = _items.length < result.total;
      }
      _status = LoadStatus.loaded;
      _error = null;
    } on Failure catch (f) {
      if (id != _loadId || _disposed || keepData) return;
      _status = LoadStatus.error;
      _error = f.message;
    } catch (_) {
      if (id != _loadId || _disposed || keepData) return;
      _status = LoadStatus.error;
      _error = 'Unable to load notifications.';
    }
    _notify();
  }

  /// Next page (infinite scroll). Errors keep the list; the user can scroll
  /// again to retry.
  Future<void> loadMore() async {
    if (!_hasMore || _loadingMore || _status != LoadStatus.loaded) return;
    final id = _loadId;
    _loadingMore = true;
    _notify();
    try {
      final result = await _repo.getNotifications(
          page: _page + 1, pageSize: pageSize);
      if (id != _loadId || _disposed) return;
      final known = {for (final n in _items) n.id};
      _items = [..._items, ...result.items.where((n) => !known.contains(n.id))];
      _page = result.page;
      _hasMore = result.hasMore;
      _unread = result.unreadCount;
    } catch (_) {
      // Keep what is shown.
    } finally {
      if (!_disposed) {
        _loadingMore = false;
        _notify();
      }
    }
  }

  /// Updates the UI immediately, then tells the server.
  /// If that fails, reload to get back in sync with the server.
  Future<void> markAsRead(String id) async {
    final i = _items.indexWhere((n) => n.id == id);
    if (i == -1 || _items[i].isRead) return;
    final updated = [..._items];
    updated[i] = updated[i].markRead(DateTime.now());
    _items = updated;
    if (_unread > 0) _unread--;
    _notify();
    try {
      await _repo.markAsRead(id);
    } catch (_) {
      load(silent: true);
    }
  }

  Future<void> markAllAsRead() async {
    if (_unread == 0 && _items.every((n) => n.isRead)) return;
    final now = DateTime.now();
    _items = [for (final n in _items) n.isRead ? n : n.markRead(now)];
    _unread = 0;
    _notify();
    try {
      await _repo.markAllAsRead();
    } catch (_) {
      load(silent: true);
    }
  }

  /// The app came back to the foreground: refresh now and resume polling.
  void onResumed() {
    _foreground = true;
    if (_auth.isAuthenticated && _status != LoadStatus.idle) {
      load(silent: true);
    }
    _updatePolling();
  }

  /// The app went to the background: no polling.
  void onPaused() {
    _foreground = false;
    _updatePolling();
  }

  void _updatePolling() {
    final interval = pollInterval;
    final should =
        interval != null && _foreground && _auth.isAuthenticated && !_disposed;
    if (!should) {
      _timer?.cancel();
      _timer = null;
      return;
    }
    _timer ??= Timer.periodic(interval, (_) {
      if (_auth.isAuthenticated) load(silent: true);
    });
  }

  void _onAuthChanged() {
    if (!_auth.isAuthenticated && _status != LoadStatus.idle) reset();
    _updatePolling();
  }

  /// Clears everything (on logout).
  void reset() {
    _loadId++;
    _status = LoadStatus.idle;
    _items = const [];
    _unread = 0;
    _page = 0;
    _hasMore = false;
    _loadingMore = false;
    _error = null;
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    _auth.removeListener(_onAuthChanged);
    super.dispose();
  }
}
