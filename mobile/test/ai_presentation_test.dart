import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:imedora_mobile/features/ai_assistant/data/api_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/data/mock_ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/ai_assistant_service.dart';
import 'package:imedora_mobile/features/ai_assistant/domain/chat_message.dart';
import 'package:imedora_mobile/features/ai_assistant/presentation/ai_assistant_screen.dart';
import 'package:imedora_mobile/features/ai_assistant/presentation/ai_chat_controller.dart';
import 'package:imedora_mobile/features/devices/data/mock_device_repository.dart';
import 'package:imedora_mobile/features/devices/domain/device_repository.dart';
import 'package:imedora_mobile/features/tickets/data/mock_ticket_repository.dart';
import 'package:imedora_mobile/l10n/gen/app_localizations.dart';
import 'package:provider/provider.dart';

/// Phase 2 (live integration) findings on how answers are presented:
/// BLOCK shown like a normal answer, no source note for document answers,
/// Arabic answers laid out left to right in the English app, and a demo-only
/// suggestion (DEV-001) offered against the real backend.
class _Scripted implements AiAssistantService {
  _Scripted(this.reply);
  final AiReply Function(AiRequest) reply;
  @override
  Future<AiReply> ask(AiRequest request) async => reply(request);
}

Map<String, dynamic> _json(String outcome, {String source = 'rag_document'}) => {
  'text': 'fixed or generated text',
  'follow_ups': <String>[],
  'source_type': source,
  'data_available': true,
  'verification': {
    'outcome': outcome,
    'checked': true,
    'rule_ids': ['QVL-GRD-002'],
    'checks_evaluated': 3,
    'policy_version': 'qvl-1.1',
  },
};

List<ChatMessage> _answers(AiChatController c) => c.messages
    .where((m) => m.role == ChatRole.assistant)
    .skip(1) // the local welcome message
    .toList();

void main() {
  group('verification outcome from POST /ai/chat', () {
    test('BLOCK: withheld, not "needs review"', () {
      final r = aiReplyFromJson(_json('BLOCK'));
      expect(r.blocked, isTrue);
      expect(r.needsReview, isFalse);
    });

    test('REVIEW_REQUIRED and PASS are not withheld', () {
      expect(aiReplyFromJson(_json('REVIEW_REQUIRED')).blocked, isFalse);
      expect(aiReplyFromJson(_json('REVIEW_REQUIRED')).needsReview, isTrue);
      final pass = aiReplyFromJson(_json('PASS'));
      expect(pass.blocked, isFalse);
      expect(pass.needsReview, isFalse);
    });
  });

  test('only a checked PASS from hospital records is called verified', () {
    for (final outcome in ['PASS', 'REVIEW_REQUIRED', 'BLOCK', null]) {
      for (final checked in [true, false]) {
        for (final type in [
          'hospital_records',
          'documents',
          'general_knowledge',
          null,
        ]) {
          for (final source in ['structured_data', 'mixed']) {
            for (final reason in [null, 'NO_CHECKABLE_CLAIMS']) {
              final r = aiReplyFromJson({
                'text': 'x',
                'source_type': source,
                'answer_type': type,
                if (outcome != null)
                  'verification': {
                    'outcome': outcome,
                    'checked': checked,
                    'reason_code': reason,
                  },
              });
              final expected =
                  outcome == 'PASS' &&
                  checked &&
                  (type == 'hospital_records' || type == null) &&
                  source != 'mixed' &&
                  reason == null;
              expect(
                r.notice == AiNotice.verified,
                expected,
                reason: '$outcome $checked $type $source $reason',
              );
            }
          }
        }
      }
    }
  });

  test('a date keeps its order inside Arabic text', () {
    expect(
      isolateDates('الموعد 2026-12-20 للجهاز NKH-002'),
      'الموعد \u20662026-12-20\u2069 للجهاز NKH-002',
    );
  });

  group('chat notes', () {
    test('a BLOCK reply is marked withheld, whatever its source', () async {
      final c = AiChatController(
        _Scripted((_) => aiReplyFromJson(_json('BLOCK'))),
      );
      await c.ask('q');
      final a = _answers(c).single;
      expect(a.withheld, isTrue);
      expect(a.text, contains('Answer withheld'));
      expect(a.notice, isNull); // the message is the notice
      c.dispose();
    });

    test('document answers say where they are from; others unchanged',
        () async {
      final replies = [
        aiReplyFromJson(_json('PASS')),
        aiReplyFromJson(_json('REVIEW_REQUIRED')),
        aiReplyFromJson(_json('PASS', source: 'structured_data')),
      ];
      var i = 0;
      final c = AiChatController(_Scripted((_) => replies[i++]));
      for (final q in ['1', '2', '3']) {
        await c.ask(q);
      }
      final notes = _answers(c).map((m) => m.notice).toList();
      expect(notes[0], contains('reference documents'));
      expect(notes[1], contains('has not been verified'));
      expect(notes[2], contains('Verified against'));
      expect(_answers(c).any((m) => m.withheld), isFalse);
      c.dispose();
    });

    test('demo-only suggestion (DEV-001) only for the demo assistant', () {
      final real = AiChatController(_Scripted((_) => const AiReply(text: '')));
      final demo = AiChatController(
        _Scripted((_) => const AiReply(text: '')),
        demo: true,
      );
      expect(real.messages.first.followUps.join(' '), isNot(contains('DEV-001')));
      expect(real.messages.first.followUps, isNotEmpty);
      expect(demo.messages.first.followUps.join(' '), contains('DEV-001'));
      real.dispose();
      demo.dispose();
    });
  });

  group('AI screen', () {
    Future<void> pump(WidgetTester tester, AiAssistantService service) async {
      tester.view.physicalSize = const Size(1000, 2400);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final devices = MockDeviceRepository();
      await tester.pumpWidget(
        MultiProvider(
          providers: [
            Provider<AiAssistantService>.value(value: service),
            Provider<DeviceRepository>.value(value: devices),
          ],
          child: const MaterialApp(
            locale: Locale('en'),
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: AiAssistantScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    Future<void> ask(WidgetTester tester, String q) async {
      await tester.enterText(find.byType(TextField), q);
      await tester.testTextInput.receiveAction(TextInputAction.send);
      await tester.pumpAndSettle();
    }

    TextDirection? dirOf(WidgetTester tester, String text) =>
        tester.widget<Text>(find.text(text)).textDirection;

    testWidgets('Arabic answer in the English app is laid out right to left',
        (tester) async {
      const ar = 'لا توجد إجراءات تشغيل قياسية لتنظيف المضخة في الدليل.';
      const en = 'Clean the pump with a soft cloth.';
      var n = 0;
      await pump(
        tester,
        _Scripted((_) => AiReply(text: n++ == 0 ? ar : en)),
      );
      await ask(tester, 'ما هي إجراءات التنظيف؟');
      await ask(tester, 'And in English?');
      expect(dirOf(tester, ar), TextDirection.rtl);
      expect(dirOf(tester, 'ما هي إجراءات التنظيف؟'), TextDirection.rtl);
      expect(dirOf(tester, en), TextDirection.ltr);
    });

    testWidgets('a withheld (BLOCK) answer is shown as a warning',
        (tester) async {
      await pump(tester, _Scripted((_) => aiReplyFromJson(_json('BLOCK'))));
      await ask(tester, 'How do I clean the pump?');
      expect(find.byIcon(Icons.block_outlined), findsOneWidget);
      expect(find.textContaining('Answer withheld'), findsOneWidget);
    });

    testWidgets('real assistant: no demo suggestion', (tester) async {
      await pump(tester, _Scripted((_) => const AiReply(text: 'ok')));
      expect(find.textContaining('DEV-001'), findsNothing);
      expect(find.text('How can I report a problem?'), findsOneWidget);
    });

    testWidgets('demo assistant: demo suggestion kept', (tester) async {
      final devices = MockDeviceRepository();
      await pump(
        tester,
        MockAiAssistantService(devices, MockTicketRepository(devices)),
      );
      expect(find.textContaining('DEV-001'), findsOneWidget);
    });
  });
}
