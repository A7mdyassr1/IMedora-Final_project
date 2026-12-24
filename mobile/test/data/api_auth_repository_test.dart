import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/auth/user_role.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';
import 'package:imedora_mobile/features/auth/data/api_auth_repository.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

void main() {
  late List<http.Request> requests;

  (ApiAuthRepository, ApiClient) build(
      http.Response Function(http.Request) handler) {
    requests = [];
    final api = ApiClient(
      baseUrl: 'http://host:8000/api/v1',
      tokenStorage: MemoryTokenStorage(),
      httpClient: MockClient((req) async {
        requests.add(req);
        return handler(req);
      }),
      retryBaseDelay: Duration.zero,
    );
    return (ApiAuthRepository(api), api);
  }

  test('login sends identifier + password and maps the user', () async {
    final (repo, _) = build((_) => http.Response(loginResponseJson, 200));
    final session = await repo.login(' mona.adel@cmc.example ', 'secret');

    expect(requests.single.url.path, '/api/v1/auth/login');
    expect(jsonDecode(requests.single.body),
        {'identifier': 'mona.adel@cmc.example', 'password': 'secret'});
    expect(session.token, 'header.payload.signature');
    final u = session.user;
    expect(u.fullName, 'Mona Adel');
    expect(u.userRole, UserRole.biomedicalEngineer);
    expect(u.departmentName, isNull); // normal for engineers
    expect(u.hospitalId, '6f1c2a1e-2222-4a3b-9c1d-000000000001');
    expect(u.avatarUrl, '/api/v1/auth/me/avatar?v=3');
    expect(u.createdAt, isNotNull);
  });

  test('wrong credentials: AuthFailure with the server message', () async {
    final (repo, _) = build((_) => http.Response(
        errorJson('unauthorized', 'Invalid email or password.'), 401));
    expect(
      () => repo.login('x@y.z', 'bad'),
      throwsA(isA<AuthFailure>()
          .having((f) => f.message, 'message', 'Invalid email or password.')),
    );
  });

  test('restoreSession sends the given token and returns the user', () async {
    final (repo, _) = build((_) => http.Response(engineerUserJson, 200));
    final user = await repo.restoreSession('stored-token');
    expect(requests.single.url.path, '/api/v1/auth/me');
    expect(requests.single.headers['Authorization'], 'Bearer stored-token');
    expect(user?.email, 'mona.adel@cmc.example');
  });

  test('restoreSession: 401 returns null and does not signal session end',
      () async {
    final (repo, api) = build((_) =>
        http.Response(errorJson('unauthorized', 'Token expired.'), 401));
    var ended = 0;
    api.sessionEnded.listen((_) => ended++);
    expect(await repo.restoreSession('old'), isNull);
    await Future<void>.delayed(Duration.zero);
    expect(ended, 0);
  });

  test('restoreSession: no network throws NetworkFailure (token kept)',
      () async {
    final (repo, _) =
        build((_) => throw http.ClientException('connection refused'));
    expect(() => repo.restoreSession('tok'), throwsA(isA<NetworkFailure>()));
  });

  test('restoreSession: ONE attempt (no GET retries) on 503 or no network',
      () async {
    final (down, _) = build((_) =>
        http.Response(errorJson('service_unavailable', 'Restarting.'), 503));
    await expectLater(
        down.restoreSession('tok'), throwsA(isA<NetworkFailure>()));
    expect(requests, hasLength(1));

    final (offline, _) =
        build((_) => throw http.ClientException('connection refused'));
    await expectLater(
        offline.restoreSession('tok'), throwsA(isA<NetworkFailure>()));
    expect(requests, hasLength(1));
  });

  test('forgotPassword returns the server message', () async {
    final (repo, _) = build((_) => http.Response(
        '{"message": "Your administrator has been asked."}', 202));
    expect(await repo.forgotPassword(' a@b.c '),
        'Your administrator has been asked.');
    expect(requests.single.headers.containsKey('Authorization'), isFalse);
    expect(jsonDecode(requests.single.body), {'email': 'a@b.c'});
  });

  test('changePassword posts both passwords; 204 is success', () async {
    final (repo, _) = build((_) => http.Response('', 204));
    await repo.changePassword(
        currentPassword: 'old-password', newPassword: 'new-password-123');
    expect(requests.single.url.path, '/api/v1/auth/change-password');
    expect(jsonDecode(requests.single.body), {
      'current_password': 'old-password',
      'new_password': 'new-password-123',
    });
  });

  test('changePassword: wrong current password is a 400 Failure', () async {
    final (repo, _) = build((_) => http.Response(
        errorJson('bad_request', 'Current password is incorrect.'), 400));
    expect(
      () => repo.changePassword(currentPassword: 'x', newPassword: 'y' * 12),
      throwsA(isA<Failure>()
          .having((f) => f.message, 'message', 'Current password is incorrect.')
          .having((f) => f.statusCode, 'statusCode', 400)),
    );
  });
}
