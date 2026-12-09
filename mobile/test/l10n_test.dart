import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/features/profile/domain/app_settings.dart';
import 'package:imedora_mobile/features/profile/presentation/settings_controller.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/l10n/l10n.dart';

import 'test_fakes.dart';

Map<String, dynamic> _arb(String lang) =>
    jsonDecode(File('lib/l10n/app_$lang.arb').readAsStringSync())
        as Map<String, dynamic>;

void main() {
  test(
    'every English text has an Arabic translation with the same {values}',
    () {
      final en = _arb('en'), ar = _arb('ar');
      final keys = en.keys.where((k) => !k.startsWith('@'));
      final ph = RegExp(r'\{(\w+)\}');
      for (final k in keys) {
        expect(ar[k], isA<String>(), reason: 'missing Arabic for $k');
        expect((ar[k] as String).trim(), isNotEmpty, reason: k);
        final a = ph.allMatches(en[k] as String).map((m) => m[1]).toSet();
        final b = ph.allMatches(ar[k] as String).map((m) => m[1]).toSet();
        expect(b, a, reason: 'placeholders of $k');
      }
      expect(
        ar.keys.where((k) => !k.startsWith('@') && !en.containsKey(k)),
        isEmpty,
        reason: 'Arabic keys without English',
      );
    },
  );

  test('app messages are translated, backend messages are kept', () async {
    final ar = await AppLocalizations.delegate.load(const Locale('ar'));
    expect(ar.msg('Unable to reach the server.'), 'تعذّر الوصول إلى الخادم.');
    expect(ar.msg('Device DEV-9 is archived'), 'Device DEV-9 is archived');
    final en = await AppLocalizations.delegate.load(const Locale('en'));
    expect(
      en.msg('Unable to reach the server.'),
      'Unable to reach the server.',
    );
  });

  test('language choice gives the locale; phone language otherwise', () async {
    final s = SettingsController(MemorySettingsRepository());
    expect(s.locale, isNull);
    await s.setLanguage(AppLanguage.ar);
    expect(s.locale, const Locale('ar'));
    expect(resolveLanguage(s.locale), 'ar');
    await s.setLanguage(AppLanguage.en);
    expect(resolveLanguage(s.locale), 'en');
  });

  testWidgets('labels follow the app language, right to left in Arabic', (
    tester,
  ) async {
    late BuildContext ctx;
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('ar'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Builder(
          builder: (c) {
            ctx = c;
            return const SizedBox();
          },
        ),
      ),
    );
    expect(Directionality.of(ctx), TextDirection.rtl);
    expect(TicketStatus.inProgress.labelOf(ctx), 'قيد التنفيذ');
    expect(roleLabelOf(ctx, 'technician'), 'فني');
    expect(roleLabelOf(ctx, 'new_role'), 'new role');
    // The English domain label is unchanged: it is sent to the backend.
    expect(ProblemCategory.notWorking.label, 'Device not working');
  });
}
