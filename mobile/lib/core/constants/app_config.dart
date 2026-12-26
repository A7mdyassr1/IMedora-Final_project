import 'package:flutter/foundation.dart' show kProfileMode, kReleaseMode;

class AppConfig {
  AppConfig._();

  static const String appName = 'IMedora';
  static const String appVersion = '0.1.0';

  /// `true`: demo mode on the Mock* repositories (no backend needed).
  /// `false` (default): real backend through the REST API.
  /// Demo mode must be asked for explicitly, and only in debug builds:
  /// flutter run --dart-define=USE_MOCK=true
  /// A profile or release build with `USE_MOCK=true` refuses to start
  /// ([problems]).
  static const bool useMock = bool.fromEnvironment('USE_MOCK');

  /// Keeps the demo AI assistant even when [useMock] is false (the backend's
  /// AI link may be down). flutter run --dart-define=AI_MOCK=true
  /// Debug builds only: its answers are made from demo data.
  static const bool aiMock = bool.fromEnvironment('AI_MOCK');

  /// Default [apiBaseUrl]: the host machine seen from the Android emulator,
  /// for local development only. A profile or release build that keeps it
  /// refuses to start: those builds must set `API_BASE_URL` (HTTPS).
  static const String defaultApiBaseUrl = 'http://10.0.2.2:8000/api/v1';

  /// Base URL of the IMedora API, INCLUDING `/api/v1`.
  /// - Android emulator: http://10.0.2.2:8000/api/v1 (default)
  /// - Phone on the same Wi-Fi: `http://<pc-ip>:8000/api/v1`
  /// - Staging / production: `https://<server>/api/v1` (HTTPS only; profile
  ///   and release builds refuse anything else)
  /// flutter run --dart-define=API_BASE_URL=http://192.168.1.10:8000/api/v1
  /// Never put credentials or keys in it (or in any other dart-define):
  /// dart-defines are compiled into the app and can be read from it.
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: defaultApiBaseUrl,
  );

  // Timeouts (approved prompt §10).
  static const Duration connectTimeout = Duration(seconds: 10);
  static const Duration requestTimeout = Duration(seconds: 30);
  static const Duration uploadTimeout = Duration(seconds: 60);
  static const Duration aiTimeout = Duration(seconds: 90);

  /// `GET /auth/me` at startup: one attempt (no retries), this long at most.
  static const Duration sessionRestoreRequestTimeout = Duration(seconds: 8);

  /// The whole startup session check (stored token read + `GET /auth/me`).
  /// Past it the sign-in screen is shown with "Try again"; the token is kept.
  static const Duration sessionRestoreTimeout = Duration(seconds: 10);

  /// Profile and release builds: the fail-closed rules of [configProblems]
  /// apply. Debug builds (local development) are not strict.
  static const bool strictBuild = kReleaseMode || kProfileMode;

  /// Why this build must not start (empty: it may). Checked by `main()`
  /// before anything else is created.
  static List<ConfigProblem> problems() => configProblems(
        strict: strictBuild,
        useMock: useMock,
        aiMock: aiMock,
        apiBaseUrl: apiBaseUrl,
      );
}

/// A configuration the app refuses to start with.
enum ConfigProblem {
  /// Profile / release build with `USE_MOCK=true` (demo accounts and fake
  /// data).
  mockDataNotAllowed(
      'Demo mode (USE_MOCK=true) is not allowed in a profile or release '
      'build.'),

  /// Profile / release build with `AI_MOCK=true` (assistant answers from
  /// demo data).
  mockAssistantNotAllowed(
      'The demo AI assistant (AI_MOCK=true) is not allowed in a profile or '
      'release build.'),

  /// Profile / release build that kept the emulator default
  /// ([AppConfig.defaultApiBaseUrl]): `API_BASE_URL` was not set.
  defaultApiBaseUrl(
      'API_BASE_URL must be set for a profile or release build (the '
      'emulator default is for local development only).'),

  /// Not an absolute `http(s)://host/...` URL, or it has a query / fragment.
  invalidApiBaseUrl(
      'API_BASE_URL must be an absolute http(s) URL with a host, such as '
      'https://<server>/api/v1, without a query or fragment.'),

  /// Profile / release build with an `http://` base URL.
  insecureApiBaseUrl(
      'A profile or release build must use an https:// API_BASE_URL.'),

  /// `https://user:password@host/...`: credentials compiled into the app.
  credentialsInApiBaseUrl(
      'API_BASE_URL must not contain a user name or password.');

  const ConfigProblem(this.message);

  /// For developers and testers (a misconfigured build never reaches users).
  final String message;
}

/// The rules behind [AppConfig.problems], with every input passed in so they
/// can be tested for strict (profile / release) and debug builds.
///
/// - Every build: [apiBaseUrl] must be a valid absolute http(s) URL with a
///   host, no query or fragment, and no user name / password.
/// - [strict] builds (profile and release) fail closed: no demo data
///   ([useMock]), no demo assistant ([aiMock]), no emulator default URL and
///   HTTPS only.
/// - Debug builds may use demo mode and plain HTTP (local backend), when
///   asked for explicitly.
List<ConfigProblem> configProblems({
  required bool strict,
  required bool useMock,
  required bool aiMock,
  required String apiBaseUrl,
}) {
  final problems = <ConfigProblem>[];
  if (strict && useMock) problems.add(ConfigProblem.mockDataNotAllowed);
  if (strict && aiMock) problems.add(ConfigProblem.mockAssistantNotAllowed);
  if (strict && apiBaseUrl == AppConfig.defaultApiBaseUrl) {
    problems.add(ConfigProblem.defaultApiBaseUrl);
  }

  // Used as is by ApiClient: surrounding spaces are an error, not trimmed.
  final url =
      apiBaseUrl.trim() == apiBaseUrl ? Uri.tryParse(apiBaseUrl) : null;
  final scheme = url?.scheme.toLowerCase();
  if (url == null ||
      (scheme != 'http' && scheme != 'https') ||
      // A host name or IP address only: an unedited `<server>` placeholder
      // (which Uri would percent-encode) is refused.
      !_hostPattern.hasMatch(url.host) ||
      url.hasQuery ||
      url.hasFragment) {
    problems.add(ConfigProblem.invalidApiBaseUrl);
    return problems;
  }
  if (url.userInfo.isNotEmpty) {
    problems.add(ConfigProblem.credentialsInApiBaseUrl);
  }
  if (strict && scheme != 'https') {
    problems.add(ConfigProblem.insecureApiBaseUrl);
  }
  return problems;
}

/// Letters, digits, dots and hyphens (host names, IPv4); colons for IPv6
/// (`Uri.host` has no brackets).
final _hostPattern = RegExp(r'^[A-Za-z0-9.\-:]+$');
