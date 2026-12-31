import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:imedora_mobile/core/errors/failures.dart';
import 'package:imedora_mobile/core/network/api_client.dart';

import '../fixtures/api_fixtures.dart';
import '../test_fakes.dart';

const _base = 'http://10.0.2.2:8000/api/v1';

ApiClient _client(MockClient http, {String? token = 'tok'}) => ApiClient(
      baseUrl: _base,
      tokenStorage: MemoryTokenStorage()..token = token,
      httpClient: http,
      retryBaseDelay: Duration.zero,
    );

MockClient _answer(int status, String body, {Map<String, String>? headers}) =>
    MockClient((_) async => http.Response(body, status,
        headers: {'content-type': 'application/json', ...?headers}));

Future<Failure> _failureOf(Future<dynamic> call) async {
  try {
    await call;
  } on Failure catch (f) {
    return f;
  }
  fail('expected a Failure');
}

void main() {
  group('requests', () {
    test('base URL keeps /api/v1, adds Bearer and repeats list parameters',
        () async {
      late http.Request seen;
      final api = _client(MockClient((req) async {
        seen = req;
        return http.Response('{"items": []}', 200);
      }));
      await api.get('/tickets', query: {
        'status': ['open', 'assigned'],
        'page': 2,
        'q': null,
      });
      expect(seen.url.path, '/api/v1/tickets');
      expect(seen.url.queryParametersAll['status'], ['open', 'assigned']);
      expect(seen.url.queryParameters['page'], '2');
      expect(seen.url.queryParameters.containsKey('q'), isFalse);
      expect(seen.headers['Authorization'], 'Bearer tok');
    });

    test('unauthenticated calls send no Authorization header; body is JSON',
        () async {
      late http.Request seen;
      final api = _client(MockClient((req) async {
        seen = req;
        return http.Response('{}', 200);
      }));
      await api.post('/auth/login',
          body: {'identifier': 'a@b.c', 'password': 'x'},
          authenticated: false);
      expect(seen.headers.containsKey('Authorization'), isFalse);
      expect(seen.headers['Content-Type'], startsWith('application/json'));
      expect(jsonDecode(seen.body), {'identifier': 'a@b.c', 'password': 'x'});
    });

    test('204 returns null', () async {
      final api = _client(_answer(204, ''));
      expect(await api.post('/auth/change-password', body: {}), isNull);
    });

    test('resolveUrl prefixes API paths with the host, keeps the query', () {
      final api = _client(_answer(200, '{}'));
      expect(api.resolveUrl('/api/v1/attachments/42'),
          'http://10.0.2.2:8000/api/v1/attachments/42');
      expect(api.resolveUrl('/api/v1/auth/me/avatar?v=3'),
          'http://10.0.2.2:8000/api/v1/auth/me/avatar?v=3');
      expect(api.resolveUrl('https://cdn.example/x.png'),
          'https://cdn.example/x.png');
    });
  });

  group('error envelope', () {
    test('401 on a signed-in call: SessionExpiredFailure + sessionEnded',
        () async {
      final api = _client(
          _answer(401, errorJson('unauthorized', 'Token expired.')));
      var ended = 0;
      api.sessionEnded.listen((_) => ended++);
      final f = await _failureOf(api.get('/auth/me'));
      expect(f, isA<SessionExpiredFailure>());
      await Future<void>.delayed(Duration.zero);
      expect(ended, 1);
    });

    test('401 without a token (sign-in): AuthFailure, no session event',
        () async {
      final api = _client(
          _answer(401, errorJson('unauthorized', 'Invalid email or password.')),
          token: null);
      var ended = 0;
      api.sessionEnded.listen((_) => ended++);
      final f = await _failureOf(api.post('/auth/login',
          body: {'identifier': 'x', 'password': 'y'}, authenticated: false));
      expect(f, isA<AuthFailure>());
      expect(f, isNot(isA<SessionExpiredFailure>()));
      expect(f.message, 'Invalid email or password.');
      await Future<void>.delayed(Duration.zero);
      expect(ended, 0);
    });

    test('403 department_required keeps its code', () async {
      final api = _client(_answer(
          403,
          errorJson('department_required',
              'Your account has no department. Ask an administrator.')));
      final f = await _failureOf(api.get('/devices/qr/QR-1'));
      expect(f, isA<ForbiddenFailure>());
      expect(f.code, 'department_required');
      expect(f.message, contains('no department'));
    });

    test('404 is NotFoundFailure', () async {
      final api =
          _client(_answer(404, errorJson('not_found', 'Device not found.')));
      final f = await _failureOf(api.get('/devices/qr/NOPE'));
      expect(f, isA<NotFoundFailure>());
      expect(f.message, 'Device not found.');
    });

    for (final code in [
      'invalid_status_transition',
      'maintenance_record_required',
      'attachment_limit_reached',
      'insufficient_stock',
      'part_not_stocked',
      'invalid_qa_status_transition',
      'duplicate_assessment_time',
      'conflict',
    ]) {
      test('409 $code is ConflictFailure with details', () async {
        final api = _client(_answer(
            409, errorJson(code, 'Conflict.', '[{"from": "open", "to": "resolved"}]')));
        final f = await _failureOf(api.patch('/tickets/1/status', body: {}));
        expect(f, isA<ConflictFailure>());
        expect(f.code, code);
        expect(f.details, isA<List<dynamic>>());
      });
    }

    test('413 and 415 keep status and message', () async {
      for (final (status, code) in [
        (413, 'file_too_large'),
        (415, 'unsupported_file')
      ]) {
        final api = _client(_answer(status, errorJson(code, 'Bad file.')));
        final f = await _failureOf(api.post('/tickets/1/attachments'));
        expect(f.statusCode, status);
        expect(f.code, code);
        expect(f.message, 'Bad file.');
      }
    });

    test('422 exposes field errors by the last path segment', () async {
      final api = _client(_answer(
          422,
          errorJson('validation_error', 'Request validation failed.',
              '[{"field": "body.new_password", "message": "Too short"}]')));
      final f = await _failureOf(api.post('/auth/change-password', body: {}));
      expect(f, isA<ValidationFailure>());
      expect(f.fieldErrors, {'new_password': 'Too short'});
    });

    test('429 carries Retry-After', () async {
      final api = _client(_answer(
          429, errorJson('rate_limited', 'Too many sign-in attempts.'),
          headers: {'retry-after': '30'}));
      final f = await _failureOf(api.post('/auth/login', body: {}));
      expect(f, isA<RateLimitedFailure>());
      expect((f as RateLimitedFailure).retryAfter, const Duration(seconds: 30));
    });

    test('502 ai_bad_response is a generic Failure with its code', () async {
      final api = _client(_answer(
          502, errorJson('ai_bad_response', 'The assistant is unavailable.')));
      final f = await _failureOf(api.post('/ai/chat', body: {}));
      expect(f.code, 'ai_bad_response');
      expect(f.statusCode, 502);
    });

    test('503 ai_unavailable is a NetworkFailure', () async {
      final api = _client(_answer(
          503, errorJson('ai_unavailable', 'The assistant is turned off.')));
      final f = await _failureOf(api.post('/ai/chat', body: {}));
      expect(f, isA<NetworkFailure>());
      expect(f.code, 'ai_unavailable');
    });

    test('a non-JSON error body gets a generic message', () async {
      final api = _client(MockClient(
          (_) async => http.Response('<html>Bad gateway</html>', 500)));
      final f = await _failureOf(api.get('/devices'));
      expect(f.statusCode, 500);
      expect(f.message, isNotEmpty);
    });
  });

  group('retries', () {
    test('GET is retried after 503 and succeeds', () async {
      var calls = 0;
      final api = _client(MockClient((_) async {
        calls++;
        return calls == 1
            ? http.Response(errorJson('service_unavailable', 'Restarting.'), 503)
            : http.Response('{"ok": true}', 200);
      }));
      expect(await api.get('/devices'), {'ok': true});
      expect(calls, 2);
    });

    test('GET gives up after 2 retries on a network error', () async {
      var calls = 0;
      final api = _client(MockClient((_) async {
        calls++;
        throw http.ClientException('connection refused');
      }));
      final f = await _failureOf(api.get('/devices'));
      expect(f, isA<NetworkFailure>());
      expect(calls, 3);
    });

    test('POST is never retried (no duplicate tickets)', () async {
      var calls = 0;
      final api = _client(MockClient((_) async {
        calls++;
        return http.Response(errorJson('gateway_timeout', 'Timeout.'), 504);
      }));
      final f = await _failureOf(api.post('/tickets', body: {}));
      expect(f, isA<NetworkFailure>());
      expect(calls, 1);
    });

    test('GET with retries: 0 is sent once (startup session check)',
        () async {
      var calls = 0;
      final api = _client(MockClient((_) async {
        calls++;
        return http.Response(errorJson('service_unavailable', 'Down.'), 503);
      }));
      final f = await _failureOf(api.get('/auth/me', retries: 0));
      expect(f, isA<NetworkFailure>());
      expect(calls, 1);

      calls = 0;
      final offline = _client(MockClient((_) async {
        calls++;
        throw http.ClientException('connection refused');
      }));
      expect(await _failureOf(offline.get('/auth/me', retries: 0)),
          isA<NetworkFailure>());
      expect(calls, 1);
    });

    test('GET with a short timeout gives up after one attempt', () async {
      var calls = 0;
      final api = _client(MockClient((_) async {
        calls++;
        await Future<void>.delayed(const Duration(seconds: 5));
        return http.Response('{}', 200);
      }));
      final clock = Stopwatch()..start();
      final f = await _failureOf(api.get('/auth/me',
          retries: 0, timeout: const Duration(milliseconds: 50)));
      expect(f, isA<NetworkFailure>());
      expect(calls, 1);
      expect(clock.elapsed, lessThan(const Duration(seconds: 2)));
    });

    test('POST is not retried after a network error either', () async {
      var calls = 0;
      final api = _client(MockClient((_) async {
        calls++;
        throw http.ClientException('reset');
      }));
      await _failureOf(api.post('/maintenance-records', body: {}));
      expect(calls, 1);
    });
  });
}
