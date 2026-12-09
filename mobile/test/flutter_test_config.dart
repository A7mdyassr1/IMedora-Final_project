import 'dart:async';

import 'package:imedora_mobile/core/theme/app_theme.dart';

/// Runs before every test file: no font downloads in tests (the default
/// font is used instead of Inter / Cairo).
Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  AppTheme.useBrandFonts = false;
  await testMain();
}
