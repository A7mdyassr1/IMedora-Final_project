import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/features/auth/data/mock_auth_repository.dart';
import 'package:imedora_mobile/features/auth/domain/auth_repository.dart';
import 'package:imedora_mobile/features/auth/domain/auth_user.dart';
import 'package:imedora_mobile/features/auth/presentation/auth_controller.dart';

import 'test_fakes.dart';

/// Restore fails with a network error.
class _OfflineAuthRepository extends MockAuthRepository {
  @override
  Future<AuthUser?> restoreSession(String token) async =>
      throw const NetworkFailure();
}

void main() {
  test('restore: network error keeps the token and offers a retry', () async {
    final storage = MemoryTokenStorage()..token = 'mock-session-token';
    final AuthRepository repo = _OfflineAuthRepository();
    final auth = AuthController(repo, storage);
    await auth.restoreSession();
    expect(auth.isAuthenticated, isFalse);
    expect(auth.restoreFailed, isTrue);
    expect(storage.token, 'mock-session-token');
  });

  test('restore: an invalid token is deleted', () async {
    final storage = MemoryTokenStorage()..token = 'expired';
    final auth = AuthController(MockAuthRepository(), storage);
    await auth.restoreSession();
    expect(auth.isAuthenticated, isFalse);
    expect(auth.restoreFailed, isFalse);
    expect(storage.token, isNull);
  });

  test('restore: a valid token signs in', () async {
    final storage = MemoryTokenStorage()
      ..token = 'mock-session-token-technician';
    final auth = AuthController(MockAuthRepository(), storage);
    await auth.restoreSession();
    expect(auth.user?.role, 'technician');
  });

  test('session ended (401 elsewhere): signed out with a message', () async {
    final ended = StreamController<void>();
    final storage = MemoryTokenStorage();
    final auth = AuthController(MockAuthRepository(), storage,
        sessionEnded: ended.stream);
    await auth.login('tech@imedora.local', 'Demo123!');
    expect(storage.token, isNotNull);

    ended.add(null);
    await Future<void>.delayed(Duration.zero);
    expect(auth.isAuthenticated, isFalse);
    expect(storage.token, isNull);
    expect(auth.error, contains('session has ended'));
    auth.dispose();
    await ended.close();
  });

  test('change password signs the user out with a notice', () async {
    final storage = MemoryTokenStorage();
    final auth = AuthController(MockAuthRepository(), storage);
    await auth.login('demo@imedora.local', 'Demo123!');
    await auth.changePassword(
        currentPassword: 'Demo123!', newPassword: 'a-longer-password');
    expect(auth.isAuthenticated, isFalse);
    expect(storage.token, isNull);
    expect(auth.notice, contains('sign in again'));
  });

  test('change password: validation errors reach the caller', () async {
    final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
    await auth.login('demo@imedora.local', 'Demo123!');
    expect(
      () => auth.changePassword(currentPassword: 'Demo123!', newPassword: 'x'),
      throwsA(isA<ValidationFailure>().having(
          (f) => f.fieldErrors.keys, 'fields', contains('new_password'))),
    );
    expect(auth.isAuthenticated, isTrue);
  });
}
