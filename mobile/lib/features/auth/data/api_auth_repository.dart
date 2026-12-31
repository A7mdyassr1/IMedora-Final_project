import 'dart:async';

import '../../../core/constants/app_config.dart';
import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/json_utils.dart';
import '../domain/auth_repository.dart';
import '../domain/auth_user.dart';

/// Auth through the IMedora backend (docs/api/mobile-contract.md §3).
class ApiAuthRepository implements AuthRepository {
  ApiAuthRepository(this._api);

  final ApiClient _api;

  @override
  Future<AuthSession> login(String identifier, String password) async {
    final json = await _api.post(
      '/auth/login',
      body: {'identifier': identifier.trim(), 'password': password},
      authenticated: false,
    ) as Map<String, dynamic>;
    final token = (json['token'] ?? json['access_token']) as String;
    return AuthSession(
      user: authUserFromJson(json['user'] as Map<String, dynamic>),
      token: token,
    );
  }

  /// Startup check: ONE attempt (no GET retries) with a short timeout, so an
  /// unreachable server cannot hold the start screen for long.
  @override
  Future<AuthUser?> restoreSession(String token) async {
    try {
      final json = await _api.get('/auth/me',
          token: token,
          signalSessionEnd: false,
          timeout: AppConfig.sessionRestoreRequestTimeout,
          retries: 0) as Map<String, dynamic>;
      return authUserFromJson(json);
    } on AuthFailure {
      return null; // 401: token expired or invalidated.
    }
  }

  /// The server stops accepting this token (`POST /auth/logout`). Best
  /// effort and in the background: signing out never waits for the network,
  /// and the caller deletes the stored token either way.
  @override
  Future<void> logout() async {
    final token = await _api.currentToken();
    if (token == null) return;
    unawaited(_api
        .post('/auth/logout',
            token: token,
            signalSessionEnd: false,
            timeout: AppConfig.sessionRestoreRequestTimeout)
        .then<void>((_) {}, onError: (_) {}));
  }

  @override
  Future<String> forgotPassword(String email) async {
    final json = await _api.post(
      '/auth/forgot-password',
      body: {'email': email.trim()},
      authenticated: false,
    );
    final message = json is Map ? json['message'] : null;
    return message is String
        ? message
        : 'Your administrator has been asked to reset your password.';
  }

  @override
  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    await _api.post('/auth/change-password', body: {
      'current_password': currentPassword,
      'new_password': newPassword,
    });
  }

  @override
  Future<AuthUser> uploadAvatar(String filePath) async {
    final json = await _api.upload('/auth/me/avatar', filePath: filePath)
        as Map<String, dynamic>;
    return authUserFromJson(json);
  }

  @override
  Future<void> removeAvatar() => _api.delete('/auth/me/avatar');
}

/// `CurrentUserResponse` -> [AuthUser].
AuthUser authUserFromJson(Map<String, dynamic> json) => AuthUser(
      id: json['id'] as String,
      fullName: json['full_name'] as String? ?? '',
      email: json['email'] as String? ?? '',
      hospitalName: json['hospital_name'] as String? ?? '',
      departmentName: json['department_name'] as String?,
      role: json['role'] as String? ?? '',
      organizationId: json['organization_id'] as String?,
      hospitalId: json['hospital_id'] as String?,
      departmentId: json['department_id'] as String?,
      isActive: json['is_active'] as bool? ?? true,
      createdAt: parseDateTime(json['created_at']),
      avatarUrl: json['avatar_url'] as String?,
    );
