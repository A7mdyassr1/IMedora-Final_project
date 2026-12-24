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

/// The server accepts the request and never answers (until [answer] is
/// completed by the test).
class _HangingAuthRepository extends MockAuthRepository {
  int calls = 0;
  final answer = Completer<AuthUser?>();

  @override
  Future<AuthUser?> restoreSession(String token) {
    calls++;
    return answer.future;
  }
}

/// Counts server checks (answers like the demo repository).
class _CountingAuthRepository extends MockAuthRepository {
  int calls = 0;

  @override
  Future<AuthUser?> restoreSession(String token) {
    calls++;
    return super.restoreSession(token);
  }
}

/// The secure storage never answers.
class _HangingTokenStorage extends MemoryTokenStorage {
  @override
  Future<String?> read() => Completer<String?>().future;
}

const _lateUser = AuthUser(
  id: 'late',
  fullName: 'Late Answer',
  email: 'late@example.test',
  hospitalName: 'Hospital',
  role: 'technician',
);

void main() {
  group('non-blocking startup restore', () {
    test('isRestoring is true at once (before any await) and false after',
        () async {
      final storage = MemoryTokenStorage()..token = 'mock-session-token';
      final auth = AuthController(MockAuthRepository(), storage);
      var notified = 0;
      auth.addListener(() => notified++);

      final done = auth.restoreSession();
      expect(auth.isRestoring, isTrue);
      expect(notified, 1); // the router moves to the start screen
      expect(auth.isAuthenticated, isFalse);

      await done;
      expect(auth.isRestoring, isFalse);
      expect(auth.isAuthenticated, isTrue);
      expect(notified, 2);
    });

    test('no stored token: ends signed out, nothing to retry', () async {
      final auth = AuthController(MockAuthRepository(), MemoryTokenStorage());
      await auth.restoreSession();
      expect(auth.isRestoring, isFalse);
      expect(auth.isAuthenticated, isFalse);
      expect(auth.restoreFailed, isFalse);
    });

    test('a server that never answers: ends within restoreTimeout, token '
        'kept, retry offered; a late answer is ignored', () async {
      final repo = _HangingAuthRepository();
      final storage = MemoryTokenStorage()..token = 'stored';
      final auth = AuthController(repo, storage,
          restoreTimeout: const Duration(milliseconds: 50));

      final clock = Stopwatch()..start();
      await auth.restoreSession();
      expect(clock.elapsed, lessThan(const Duration(seconds: 5)));
      expect(repo.calls, 1);
      expect(auth.isRestoring, isFalse);
      expect(auth.isAuthenticated, isFalse);
      expect(auth.restoreFailed, isTrue);
      expect(auth.error, 'The server took too long to answer.');
      expect(storage.token, 'stored');

      repo.answer.complete(_lateUser);
      await Future<void>.delayed(Duration.zero);
      expect(auth.isAuthenticated, isFalse);
      expect(storage.token, 'stored');
    });

    test('a late "invalid token" answer does not delete a newer token',
        () async {
      final repo = _HangingAuthRepository();
      final storage = MemoryTokenStorage()..token = 'old';
      final auth = AuthController(repo, storage,
          restoreTimeout: const Duration(milliseconds: 20));
      await auth.restoreSession();
      storage.token = 'new'; // e.g. signed in meanwhile
      repo.answer.complete(null);
      await Future<void>.delayed(Duration.zero);
      expect(storage.token, 'new');
    });

    test('signed in while a check runs: its late "invalid" answer neither '
        'signs out nor deletes the new token', () async {
      final repo = _HangingAuthRepository();
      final storage = MemoryTokenStorage()..token = 'old';
      final auth = AuthController(repo, storage);
      final checking = auth.restoreSession();

      expect(await auth.login('tech@imedora.local', 'Demo123!'), isTrue);
      final newToken = storage.token;
      expect(newToken, isNot('old'));

      repo.answer.complete(null); // 401 for the OLD token, arriving late
      await checking;
      expect(auth.isAuthenticated, isTrue);
      expect(auth.user?.role, 'technician');
      expect(storage.token, newToken);
      expect(auth.restoreFailed, isFalse);
    });

    test('signed out while a check runs: its late answer does not sign in',
        () async {
      final repo = _HangingAuthRepository();
      final storage = MemoryTokenStorage()..token = 'stored';
      final auth = AuthController(repo, storage);
      final checking = auth.restoreSession();

      await auth.logout();
      repo.answer.complete(_lateUser);
      await checking;
      expect(auth.isAuthenticated, isFalse);
      expect(storage.token, isNull);
    });

    test('storage that never answers is bounded too', () async {
      final auth = AuthController(MockAuthRepository(), _HangingTokenStorage(),
          restoreTimeout: const Duration(milliseconds: 50));
      await auth.restoreSession();
      expect(auth.isRestoring, isFalse);
      expect(auth.restoreFailed, isTrue);
    });

    test('a second call while checking joins the first (one request)',
        () async {
      final repo = _CountingAuthRepository();
      final storage = MemoryTokenStorage()..token = 'mock-session-token';
      final auth = AuthController(repo, storage);
      final first = auth.restoreSession();
      final second = auth.restoreSession();
      expect(identical(first, second), isTrue);
      await first;
      expect(repo.calls, 1);
      expect(auth.isAuthenticated, isTrue);

      // A later call (e.g. "Try again") checks again.
      await auth.restoreSession();
      expect(repo.calls, 2);
    });

    test('disposed while checking: completes without notifying', () async {
      final auth = AuthController(
          _HangingAuthRepository(), MemoryTokenStorage()..token = 't',
          restoreTimeout: const Duration(milliseconds: 20));
      final done = auth.restoreSession();
      auth.dispose();
      await done; // no "used after being disposed" error
    });
  });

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
