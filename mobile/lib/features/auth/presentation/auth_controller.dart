import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../../core/errors/failures.dart';
import '../../../core/storage/token_storage.dart';
import '../domain/auth_repository.dart';
import '../domain/auth_user.dart';

class AuthController extends ChangeNotifier {
  /// [sessionEnded] is `ApiClient.sessionEnded`: a signed-in request got a
  /// 401, so the token is no longer valid.
  AuthController(this._repo, this._storage, {Stream<void>? sessionEnded}) {
    _sessionSub = sessionEnded?.listen((_) => _endSession());
  }

  final AuthRepository _repo;
  final TokenStorage _storage;
  StreamSubscription<void>? _sessionSub;

  AuthUser? _user;
  bool _isLoading = false;
  String? _error;
  String? _notice;
  bool _restoreFailed = false;

  AuthUser? get user => _user;
  bool get isAuthenticated => _user != null;
  bool get isLoading => _isLoading;
  String? get error => _error;

  /// Information for the sign-in screen (e.g. "password changed").
  String? get notice => _notice;

  /// A token is stored but the server could not be reached at startup:
  /// the sign-in screen offers [restoreSession] again.
  bool get restoreFailed => _restoreFailed;

  /// Called at startup (before the first frame), and again from "Try again".
  /// Only a 401 deletes the stored token; a network error keeps it.
  Future<void> restoreSession() async {
    _restoreFailed = false;
    try {
      final token = await _storage.read();
      if (token != null) {
        _user = await _repo.restoreSession(token);
        if (_user == null) await _storage.clear();
      }
      if (_user != null) _error = null;
    } on Failure catch (f) {
      _user = null;
      _restoreFailed = true;
      _error = f.message;
    } catch (_) {
      _user = null;
      _restoreFailed = true;
      _error = 'Unable to reach the server.';
    }
    notifyListeners();
  }

  Future<bool> login(String identifier, String password) async {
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
    await _storage.clear();
    _user = null;
    _error = null;
    _notice = 'Your password was changed. Please sign in again.';
    notifyListeners();
  }

  /// The server rejected the token (401 on a signed-in call).
  Future<void> _endSession() async {
    if (_user == null) return;
    await _storage.clear();
    _user = null;
    _notice = null;
    _error = 'Your session has ended. Please sign in again.';
    notifyListeners();
  }

  @override
  void dispose() {
    _sessionSub?.cancel();
    super.dispose();
  }
}
