import '../../../core/errors/failures.dart';
import '../domain/auth_repository.dart';
import '../domain/auth_user.dart';

/// Demo mode only (`USE_MOCK=true`) and tests. One account per role,
/// all with the password `Demo123!`:
/// - demo@imedora.local      department_user (alias: `demo`)
/// - tech@imedora.local      technician
/// - engineer@imedora.local  biomedical_engineer
/// - admin@imedora.local     admin
class MockAuthRepository implements AuthRepository {
  static const _demoPassword = 'Demo123!';
  static const _hospitalId = '33333333-3333-3333-3333-000000000001';
  static const _hospital = 'Cairo Medical Center - Main Campus';

  static const _users = <String, AuthUser>{
    'mock-session-token': AuthUser(
      id: '11111111-1111-1111-1111-111111111111',
      fullName: 'Dr. Sara Ahmed',
      email: 'demo@imedora.local',
      hospitalName: _hospital,
      hospitalId: _hospitalId,
      departmentName: 'ICU',
      role: 'department_user',
    ),
    'mock-session-token-technician': AuthUser(
      id: '11111111-1111-1111-1111-111111111112',
      fullName: 'Omar Hassan',
      email: 'tech@imedora.local',
      hospitalName: _hospital,
      hospitalId: _hospitalId,
      role: 'technician',
    ),
    'mock-session-token-engineer': AuthUser(
      id: '11111111-1111-1111-1111-111111111113',
      fullName: 'Eng. Mona Adel',
      email: 'engineer@imedora.local',
      hospitalName: _hospital,
      hospitalId: _hospitalId,
      role: 'biomedical_engineer',
    ),
    'mock-session-token-admin': AuthUser(
      id: '11111111-1111-1111-1111-111111111114',
      fullName: 'Admin User',
      email: 'admin@imedora.local',
      hospitalName: _hospital,
      hospitalId: _hospitalId,
      role: 'admin',
    ),
  };

  String _password = _demoPassword;

  @override
  Future<AuthSession> login(String identifier, String password) async {
    await Future<void>.delayed(const Duration(milliseconds: 600));
    var email = identifier.trim().toLowerCase();
    if (email == 'demo') email = 'demo@imedora.local';
    for (final entry in _users.entries) {
      if (entry.value.email == email && password == _password) {
        return AuthSession(user: entry.value, token: entry.key);
      }
    }
    throw const AuthFailure('Invalid email or password.');
  }

  @override
  Future<AuthUser?> restoreSession(String token) async {
    await Future<void>.delayed(const Duration(milliseconds: 150));
    return _users[token];
  }

  @override
  Future<void> logout() async {}

  @override
  Future<String> forgotPassword(String email) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    return 'If an account exists for this email, your administrator has been '
        'asked to reset its password. Please contact your administrator to '
        'receive the new password.';
  }

  @override
  Future<void> changePassword({
    required String currentPassword,
    required String newPassword,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    if (currentPassword != _password) {
      throw const Failure('Current password is incorrect.',
          statusCode: 400, code: 'bad_request');
    }
    if (newPassword.length < 10) {
      throw const ValidationFailure('Request validation failed.',
          code: 'validation_error',
          details: [
            {
              'field': 'body.new_password',
              'message': 'String should have at least 10 characters',
            }
          ]);
    }
    _password = newPassword;
  }
}
