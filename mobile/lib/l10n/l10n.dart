import 'package:flutter/widgets.dart';

import 'gen/app_localizations.dart';

export 'gen/app_localizations.dart';
export 'labels.dart';
export 'messages.dart';

/// The app language actually used: the saved choice, else the phone's
/// language when it is Arabic, else English.
String resolveLanguage(Locale? chosen) {
  final code = chosen?.languageCode ??
      WidgetsBinding.instance.platformDispatcher.locale.languageCode;
  return code == 'ar' ? 'ar' : 'en';
}

extension L10nContext on BuildContext {
  AppLocalizations get l10n => AppLocalizations.of(this);
}

