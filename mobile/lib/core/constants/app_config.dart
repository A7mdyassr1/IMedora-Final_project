class AppConfig {
  AppConfig._();

  static const String appName = 'IMedora';
  static const String appVersion = '0.1.0';

  /// `true`: demo mode on the Mock* repositories (no backend needed).
  /// `false`: real backend through the REST API.
  /// flutter run --dart-define=USE_MOCK=false
  static const bool useMock = bool.fromEnvironment('USE_MOCK', defaultValue: true);

  /// Keeps the demo AI assistant even when [useMock] is false (the backend's
  /// AI link may be down). flutter run --dart-define=AI_MOCK=true
  static const bool aiMock = bool.fromEnvironment('AI_MOCK', defaultValue: false);

  /// Base URL of the IMedora API, INCLUDING `/api/v1`.
  /// - Android emulator: http://10.0.2.2:8000/api/v1 (default)
  /// - Phone on the same Wi-Fi: `http://<pc-ip>:8000/api/v1`
  /// - Production: `https://<server>/api/v1` (HTTPS only)
  /// flutter run --dart-define=API_BASE_URL=http://192.168.1.10:8000/api/v1
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000/api/v1',
  );

  // Timeouts (approved prompt §10).
  static const Duration connectTimeout = Duration(seconds: 10);
  static const Duration requestTimeout = Duration(seconds: 30);
  static const Duration uploadTimeout = Duration(seconds: 60);
  static const Duration aiTimeout = Duration(seconds: 90);
}
