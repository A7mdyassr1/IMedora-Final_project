import 'auth_user.dart';

/// UI depends on this interface only.
/// MockAuthRepository (demo) / ApiAuthRepository (backend).
abstract class AuthRepository {
  /// Throws [AuthFailure] on bad credentials.
  Future<AuthSession> login(String identifier, String password);

  /// Returns the user for a stored token, or null if the token is no longer
  /// valid. Throws [NetworkFailure] when the server cannot be reached (the
  /// token must then be kept).
  Future<AuthUser?> restoreSession(String token);

  Future<void> logout();

  /// Asks an administrator to reset the password. Returns the message to
  /// show (the same for every email).
  Future<String> forgotPassword(String email);

  /// On success EVERY token of the user stops working, including the
  /// current one: the user must sign in again.
  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  });

  /// `POST /auth/me/avatar` (multipart `file`, JPEG/PNG, at most 2 MB by
  /// default): returns the profile with the new `avatar_url`. 413 too large,
  /// 415 not an image. Never retried.
  Future<AuthUser> uploadAvatar(String filePath);

  /// `DELETE /auth/me/avatar` (204): back to initials.
  Future<void> removeAvatar();
}
