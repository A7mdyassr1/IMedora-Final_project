import '../../../core/auth/user_role.dart';

/// The signed-in user: `user` of `POST /auth/login` = `GET /auth/me`.
/// `role` is `admin` / `biomedical_engineer` / `technician` /
/// `department_user`.
class AuthUser {
  const AuthUser({
    required this.id,
    required this.fullName,
    required this.email,
    required this.hospitalName,
    required this.role,
    this.departmentName,
    this.organizationId,
    this.hospitalId,
    this.departmentId,
    this.isActive = true,
    this.createdAt,
    this.avatarUrl,
  });

  final String id;
  final String fullName;
  final String email;
  final String hospitalName;

  /// Null for most technicians, engineers and admins, and for a department
  /// user who has not been given a department yet.
  final String? departmentName;
  final String role;
  final String? organizationId;
  final String? hospitalId;
  final String? departmentId;
  final bool isActive;
  final DateTime? createdAt;

  /// API path of the profile picture (`/api/v1/auth/me/avatar?v=...`),
  /// or null (show initials).
  final String? avatarUrl;

  UserRole get userRole => UserRole.fromApi(role);
}

class AuthSession {
  const AuthSession({required this.user, required this.token});
  final AuthUser user;
  final String token;
}
