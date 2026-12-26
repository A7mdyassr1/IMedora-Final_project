import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/features/tickets/domain/ticket.dart';
import 'package:imedora_mobile/l10n/gen/app_localizations.dart';
import 'package:imedora_mobile/l10n/ticket_timeline.dart';

/// The backend writes the ticket history in English
/// (backend/app/services/ticket_timeline.py): the Arabic app must not show
/// those sentences in English (seen in the running system, 2026-12-26).
void main() {
  Future<String Function(String, String)> translator(
      WidgetTester tester, String language) async {
    late BuildContext context;
    await tester.pumpWidget(MaterialApp(
      locale: Locale(language),
      supportedLocales: AppLocalizations.supportedLocales,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: Builder(builder: (c) {
        context = c;
        return const SizedBox();
      }),
    ));
    await tester.pumpAndSettle();
    return (kind, message) => ticketTimelineText(
        context,
        TicketUpdate(
            status: TicketStatus.open,
            message: message,
            at: DateTime(2026),
            kind: kind));
  }

  const sentences = [
    ('created', 'Ticket created.'),
    ('deleted', 'Ticket deleted.'),
    ('assigned', 'Assigned to Technician.'),
    ('assigned', 'Assigned to a staff member.'),
    ('unassigned', 'Biomedical engineer unassigned.'),
    ('priority_changed', 'Priority changed from Low to Critical.'),
    ('priority_changed', 'Priority changed to High.'),
    ('status_changed', 'Status changed to Open.'),
    ('status_changed', 'Status changed to Assigned.'),
    ('status_changed', 'Status changed to In Progress.'),
    ('status_changed', 'Status changed to Waiting for Parts.'),
    ('status_changed', 'Status changed to Resolved.'),
    ('status_changed', 'Status changed to Closed.'),
    ('status_changed', 'Status changed to Cancelled.'),
  ];

  testWidgets('every backend sentence is Arabic in the Arabic app',
      (tester) async {
    final show = await translator(tester, 'ar');
    for (final (kind, message) in sentences) {
      expect(show(kind, message), isNot(contains(RegExp('[A-Za-z]'))),
          reason: message);
    }
    expect(show('assigned', 'Assigned to Mona Ali.'),
        'تم إسناد البلاغ إلى Mona Ali.');
  });

  testWidgets('what staff wrote and unknown sentences are kept as sent',
      (tester) async {
    final show = await translator(tester, 'ar');
    expect(show('work_performed', 'Work performed: Replaced fuse.\nTested.'),
        'العمل المنفذ: Replaced fuse.\nTested.');
    expect(show('status_changed', 'Status changed to Paused.'),
        'Status changed to Paused.');
    expect(show('something_new', 'Something new.'), 'Something new.');
  });

  testWidgets('the English app shows English', (tester) async {
    final show = await translator(tester, 'en');
    for (final (kind, message) in sentences) {
      expect(show(kind, message), isNot(contains(RegExp('[\u0600-\u06FF]'))));
    }
    expect(show('created', 'Ticket created.'), 'Ticket created.');
  });
}
