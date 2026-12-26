import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/core/constants/app_config.dart';
import 'package:imedora_mobile/core/widgets/config_error_app.dart';

/// [strict]: a profile or release build.
List<ConfigProblem> _check({
  bool strict = false,
  bool useMock = false,
  bool aiMock = false,
  String url = 'https://imedora.example/api/v1',
}) =>
    configProblems(
      strict: strict,
      useMock: useMock,
      aiMock: aiMock,
      apiBaseUrl: url,
    );

void main() {
  group('defaults (no dart-define)', () {
    test('real API by default: demo mode must be asked for', () {
      expect(AppConfig.useMock, isFalse);
      expect(AppConfig.aiMock, isFalse);
      expect(AppConfig.apiBaseUrl, AppConfig.defaultApiBaseUrl);
    });

    test('tests run as a debug build, which may start with the defaults', () {
      expect(AppConfig.strictBuild, isFalse);
      expect(AppConfig.problems(), isEmpty);
    });

    test('a profile / release build with the default URL may not', () {
      expect(
        _check(strict: true, url: AppConfig.defaultApiBaseUrl),
        unorderedEquals([
          ConfigProblem.defaultApiBaseUrl,
          ConfigProblem.insecureApiBaseUrl,
        ]),
      );
    });

    test('the startup session check is short and bounded', () {
      expect(AppConfig.sessionRestoreRequestTimeout,
          lessThanOrEqualTo(AppConfig.sessionRestoreTimeout));
      expect(AppConfig.sessionRestoreTimeout,
          lessThanOrEqualTo(const Duration(seconds: 15)));
    });
  });

  group('debug builds (local development)', () {
    test('explicit demo mode on the emulator URL is allowed', () {
      expect(
        _check(
            useMock: true, aiMock: true, url: AppConfig.defaultApiBaseUrl),
        isEmpty,
      );
    });

    test('a local backend over plain HTTP is allowed', () {
      expect(_check(url: 'http://192.168.1.10:8000/api/v1'), isEmpty);
    });
  });

  group('profile and release builds fail closed', () {
    test('HTTPS backend, no demo: allowed', () {
      expect(_check(strict: true), isEmpty);
    });

    test('USE_MOCK=true is refused', () {
      expect(_check(strict: true, useMock: true),
          [ConfigProblem.mockDataNotAllowed]);
    });

    test('AI_MOCK=true is refused', () {
      expect(_check(strict: true, aiMock: true),
          [ConfigProblem.mockAssistantNotAllowed]);
    });

    test('http:// is refused', () {
      expect(_check(strict: true, url: 'http://imedora.example/api/v1'),
          [ConfigProblem.insecureApiBaseUrl]);
    });

    test('every problem is reported at once', () {
      expect(
        _check(
            strict: true,
            useMock: true,
            aiMock: true,
            url: AppConfig.defaultApiBaseUrl),
        unorderedEquals([
          ConfigProblem.mockDataNotAllowed,
          ConfigProblem.mockAssistantNotAllowed,
          ConfigProblem.defaultApiBaseUrl,
          ConfigProblem.insecureApiBaseUrl,
        ]),
      );
    });
  });

  group('API_BASE_URL is checked in every build', () {
    for (final url in [
      '',
      'imedora.example/api/v1',
      'https://',
      'ftp://imedora.example/api/v1',
      'https://imedora.example/api/v1?x=1',
      'https://imedora.example/api/v1#top',
      ' https://imedora.example/api/v1',
      'https://<production-server>/api/v1', // unedited template placeholder
    ]) {
      test('invalid: "$url"', () {
        expect(_check(url: url), [ConfigProblem.invalidApiBaseUrl]);
        expect(_check(strict: true, url: url),
            contains(ConfigProblem.invalidApiBaseUrl));
      });
    }

    test('a user name / password in the URL is refused', () {
      expect(_check(url: 'https://user:secret@imedora.example/api/v1'),
          [ConfigProblem.credentialsInApiBaseUrl]);
      expect(_check(strict: true, url: 'https://token@imedora.example/api/v1'),
          [ConfigProblem.credentialsInApiBaseUrl]);
    });

    test('invalid even in demo mode (the API client is still built)', () {
      expect(_check(useMock: true, url: 'not a url'),
          [ConfigProblem.invalidApiBaseUrl]);
    });
  });

  testWidgets('refused configuration: error screen, no sign-in form',
      (tester) async {
    await tester.pumpWidget(const ConfigErrorApp(problems: [
      ConfigProblem.mockDataNotAllowed,
      ConfigProblem.insecureApiBaseUrl,
    ]));
    expect(find.textContaining('cannot start'), findsOneWidget);
    expect(find.textContaining(ConfigProblem.mockDataNotAllowed.message),
        findsOneWidget);
    expect(find.textContaining(ConfigProblem.insecureApiBaseUrl.message),
        findsOneWidget);
    expect(find.byType(TextField), findsNothing);
  });
}
