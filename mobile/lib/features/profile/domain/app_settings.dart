enum AppThemeMode { system, light, dark }

/// App language: follow the phone, or force English / Arabic (RTL).
enum AppLanguage { system, en, ar }

/// Preferences kept on THIS device (not in the IMedora database).
/// The notification switches are stored now and will drive push alerts once
/// the backend can send them.
class AppSettings {
  const AppSettings({
    this.themeMode = AppThemeMode.system,
    this.ticketUpdates = true,
    this.deviceAlerts = true,
    this.language = AppLanguage.system,
  });

  final AppThemeMode themeMode;
  final bool ticketUpdates;
  final bool deviceAlerts;
  final AppLanguage language;

  AppSettings copyWith({
    AppThemeMode? themeMode,
    bool? ticketUpdates,
    bool? deviceAlerts,
    AppLanguage? language,
  }) => AppSettings(
    themeMode: themeMode ?? this.themeMode,
    ticketUpdates: ticketUpdates ?? this.ticketUpdates,
    deviceAlerts: deviceAlerts ?? this.deviceAlerts,
    language: language ?? this.language,
  );
}
