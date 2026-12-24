import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../../core/constants/app_config.dart';
import '../../../core/errors/failures.dart';
import '../../../core/storage/token_storage.dart';
import '../domain/auth_repository.dart';
import '../domain/auth_user.dart';

class AuthController extends ChangeNotifier {
  /// [sessionEnded] is `ApiClient.sessionEnded`: a signed-in request got a
  /// 401, so the token is no longer valid.
  ///
  /// [restoreTimeout] bounds the whole startup session check
  /// ([restoreSession]): stored token read and server check together.
  AuthController(
    this._repo,
    this._storage, {
    Stream<void>? sessionEnded,
    this.restoreTimeout = AppConfig.sessionRestoreTimeout,
  }) {
    _sessionSub = sessionEnded?.listen((_) => _endSession());
  }

  final AuthRepository _repo;
  final TokenStorage _storage;
  final Duration restoreTimeout;
  StreamSubscription<void>? _sessionSub;

  AuthUser? _user;
  bool _isLoading = false;
  String? _error;
  String? _notice;
  bool _restoreFailed = false;
  bool _isRestoring = false;
  Future<void>? _restoreInFlight;
  bool _disposed = false;

  /// Changes whenever the session is changed by something other than the
  /// startup check (sign-in, sign-out, password change, session ended). A
  /// check that started before such a change discards its answer: it never
  /// overwrites the newer state nor deletes a newer token.
  int _authEpoch = 0;

  AuthUser? get user => _user;
  bool get isAuthenticated => _user != null;
  bool get isLoading => _isLoading;
  String? get error => _error;

  /// Information for the sign-in screen (e.g. "password changed").
  String? get notice => _notice;

  /// A token is stored but the server could not be reached at startup:
  /// the sign-in screen offers [restoreSession] again.
  bool get restoreFailed => _restoreFailed;

  /// The stored session is being checked ([restoreSession]). The router shows
  /// the start screen meanwhile: neither the sign-in screen nor any
  /// signed-in screen.
  bool get isRestoring => _isRestoring;

  /// Called at startup WITHOUT being awaited (the first frame shows the start
  /// screen), and again from "Try again". [isRestoring] is true from the
  /// moment this is called until it completes; a call while a check is
  /// running joins it. The check ends within [restoreTimeout].
  ///
  /// Only an invalid token (401) is deleted. A network error or timeout keeps
  /// it and sets [restoreFailed] (the sign-in screen offers "Try again").
  Future<void> restoreSession() {
    final running = _restoreInFlight;
    if (running != null) return running;
    _isRestoring = true;
    _restoreFailed = false;
    _notify();
    return _restoreInFlight = _restore().whenComplete(() {
      _restoreInFlight = null;
      _isRestoring = false;
      _notify();
    });
  }

  Future<void> _restore() async {
    final clock = Stopwatch()..start();
    Duration left() {
      final d = restoreTimeout - clock.elapsed;
      return d.isNegative ? Duration.zero : d;
    }

    final epoch = _authEpoch;
    bool superseded() => epoch != _authEpoch;

    try {
      final token = await _storage.read().timeout(left());
      if (superseded()) return;
      if (token != null) {
        final user = await _repo.restoreSession(token).timeout(left());
        if (superseded()) return; // signed in / out meanwhile: keep that
        _user = user;
        if (user == null) await _storage.clear(); // invalid or expired
      }
      if (_user != null) _error = null;
    } on TimeoutException {
      // A late answer is ignored: nothing below runs for it.
      if (superseded()) return;
      _user = null;
      _restoreFailed = true;
      _error = 'The server took too long to answer.';
    } on Failure catch (f) {
      if (superseded()) return;
      _user = null;
      _restoreFailed = true;
      _error = f.message;
    } catch (_) {
      if (superseded()) return;
      _user = null;
      _restoreFailed = true;
      _error = 'Unable to reach the server.';
    }
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  Future<bool> login(String identifier, String password) async {
    _authEpoch++;
    _isLoading = true;
    _error = null;
    _notice = null;
    _restoreFailed = false;
    notifyListeners();
    try {
      final session = await _repo.login(identifier, password);
      await _storage.write(session.token);
      _user = session.user;
      _isLoading = false;
      notifyListeners();
      return true;
    } on Failure catch (f) {
      _error = f.message;
    } catch (_) {
      _error = 'Something went wrong. Please try again.';
    }
    _isLoading = false;
    notifyListeners();
    return false;
  }

  Future<void> logout() async {
    _authEpoch++;
    try {
      await _repo.logout();
    } catch (_) {}
    await _storage.clear();
    _user = null;
    _error = null;
    _notice = null;
    _restoreFailed = false;
    notifyListeners(); // router redirect sends the user to /login
  }

  /// Returns the message to show. Throws [Failure] (e.g. 429, network).
  Future<String> requestPasswordReset(String email) =>
      _repo.forgotPassword(email);

  /// Uploads a new profile picture (one request, never retried). Throws
  /// [Failure] (413 too large, 415 not an image, network...).
  Future<void> uploadAvatar(String filePath) async {
    final updated = await _repo.uploadAvatar(filePath);
    if (_user == null) return; // signed out meanwhile
    _user = updated;
    notifyListeners();
  }

  /// Removes the profile picture (initials are shown). Throws [Failure].
  Future<void> removeAvatar() async {
    await _repo.removeAvatar();
    final u = _user;
    if (u == null) return;
    _user = u.withAvatar(null);
    notifyListeners();
  }

  /// Throws [Failure] on error (use `fieldErrors` for 422). On success every
  /// token of the user stops working, so the user is signed out.
  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    await _repo.changePassword(
        currentPassword: currentPassword, newPassword: newPassword);
    _authEpoch++;
    await _storage.clear();
    _user = null;
    _error = null;
    _notice = 'Your password was changed. Please sign in again.';
    notifyListeners();
  }

  /// The server rejected the token (401 on a signed-in call).
  Future<void> _endSession() async {
    if (_user == null) return;
    _authEpoch++;
    await _storage.clear();
    _user = null;
    _notice = null;
    _error = 'Your session has ended. Please sign in again.';
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _sessionSub?.cancel();
    super.dispose();
  }
}
