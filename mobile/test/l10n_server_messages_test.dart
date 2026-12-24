import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/l10n/gen/app_localizations.dart';
import 'package:imedora_mobile/l10n/messages.dart';

/// Phase 2 (live run): a department user without a department sees the
/// backend's `department_required` message on the Devices tab. It must be
/// translated in the Arabic app; other backend messages stay as sent.
void main() {
  // Exactly the backend's text (backend/app/core/access.py).
  const departmentRequired =
      'An administrator must assign you to a department before you can access devices.';

  test('department_required is translated in Arabic, unchanged in English', () {
    final ar = lookupAppLocalizations(const Locale('ar'));
    final en = lookupAppLocalizations(const Locale('en'));
    expect(ar.msg(departmentRequired), isNot(departmentRequired));
    expect(ar.msg(departmentRequired), contains('قسم'));
    expect(en.msg(departmentRequired), departmentRequired);
  });

  test('an unknown backend message is still shown as sent', () {
    final ar = lookupAppLocalizations(const Locale('ar'));
    expect(ar.msg('Some other server message.'), 'Some other server message.');
  });
}
