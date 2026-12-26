import 'package:flutter/foundation.dart';

import '../../../core/errors/failures.dart';
import '../../../l10n/gen/app_localizations.dart';
import '../../../l10n/messages.dart';
import '../domain/ai_assistant_service.dart';
import '../domain/chat_message.dart';

/// State of ONE chat (the AI tab has one; "Ask AI" from a device opens another).
class AiChatController extends ChangeNotifier {
  /// [l10n]: texts in the app language (English when null, as in tests).
  /// [demo]: the demo assistant (USE_MOCK / AI_MOCK) - only then are
  /// questions about demo records (DEV-001) suggested.
  AiChatController(
    this._service, {
    this.deviceId,
    this.l10n,
    this.demo = false,
  }) {
    _messages.add(_welcome());
  }

  final AiAssistantService _service;
  final String? deviceId;
  final AppLocalizations? l10n;
  final bool demo;

  final List<ChatMessage> _messages = [];
  bool _loading = false;
  String? _error;
  String? _failedQuestion;
  int _counter = 0;
  int _session = 0;
  bool _disposed = false;

  List<ChatMessage> get messages => List.unmodifiable(_messages);
  bool get isLoading => _loading;
  String? get error => _error;

  /// The assistant is off or failing (503 `ai_unavailable` / 502
  /// `ai_bad_response`): the screen shows an "unavailable" state.
  bool get unavailable => _unavailable;
  bool _unavailable = false;

  /// The assistant works but was given no access to live hospital records
  /// (503 `ai_data_access_disabled`): asking again gives the same answer.
  bool get dataAccessOff => _dataAccessOff;
  bool _dataAccessOff = false;

  /// 429: sending is paused until then (`Retry-After`).
  DateTime? get waitUntil => _waitUntil;
  DateTime? _waitUntil;

  bool get canSend =>
      !_loading && (_waitUntil == null || DateTime.now().isAfter(_waitUntil!));

  /// The welcome message is local: it is never sent as history.
  String? _welcomeId;

  List<String> get _deviceQuestions => l10n == null
      ? _deviceQuestionsEn
      : [
          l10n!.aiQDeviceStatus,
          l10n!.aiQLastService,
          l10n!.aiQReport,
          l10n!.aiQStops,
        ];

  List<String> get _generalQuestions => [
    l10n?.aiQReport ?? _generalQuestionsEn[0],
    l10n?.aiQStops ?? _generalQuestionsEn[1],
    if (demo) l10n?.aiQDev001 ?? _generalQuestionsEn[2],
    l10n?.aiQMyTickets ?? _generalQuestionsEn[3],
  ];

  static const _deviceQuestionsEn = [
    'What is the status of this device?',
    'When was this device last serviced?',
    'How can I report a problem?',
    'What should I do if the device stops working?',
  ];

  static const _generalQuestionsEn = [
    'How can I report a problem?',
    'What should I do if the device stops working?',
    'What is the status of DEV-001?',
    'What is the status of my tickets?',
  ];

  ChatMessage _welcome() => ChatMessage(
    id: _welcomeId = 'm${++_counter}',
    role: ChatRole.assistant,
    text: deviceId != null
        ? l10n?.aiWelcomeDevice ?? 'Hi! Ask me about this device: its status, service history, or what to do if something goes wrong.'
        : l10n?.aiWelcome ?? "Hi! I'm the IMedora assistant. I can answer simple questions about devices, tickets and how to use this app.",
    createdAt: DateTime.now(),
    followUps: deviceId != null ? _deviceQuestions : _generalQuestions,
  );

  Future<void> ask(String text) async {
    final q = text.trim();
    if (q.isEmpty || !canSend) return;
    _messages.add(
      ChatMessage(
        id: 'm${++_counter}',
        role: ChatRole.user,
        text: q,
        createdAt: DateTime.now(),
      ),
    );
    _error = null;
    _failedQuestion = null;
    await _send(q);
  }

  /// Re-sends the question that failed (without adding it to the chat again).
  Future<void> retry() async {
    final q = _failedQuestion;
    if (q == null || !canSend) return;
    _error = null;
    _failedQuestion = null;
    await _send(q);
  }

  Future<void> _send(String q) async {
    final session = _session;
    _loading = true;
    _notify();
    try {
      final reply = await _service.ask(
        AiRequest(
          question: q,
          deviceId: deviceId,
          history: [
            for (final m in _messages)
              if (m.id != _welcomeId) m,
          ],
        ),
      );
      if (_disposed || session != _session) return;
      _unavailable = false;
      _dataAccessOff = false;
      _messages.add(
        ChatMessage(
          id: 'm${++_counter}',
          role: ChatRole.assistant,
          text: reply.blocked ? _blockedText() : reply.text,
          createdAt: DateTime.now(),
          followUps: reply.followUps,
          notice: _noticeFor(reply),
          withheld: reply.blocked,
          details: [...reply.details, ?reply.reasonCode],
        ),
      );
    } on RateLimitedFailure catch (f) {
      if (_disposed || session != _session) return;
      final wait = f.retryAfter ?? const Duration(seconds: 30);
      _waitUntil = DateTime.now().add(wait);
      _error =
          l10n?.aiWait(l10n!.msg(f.message), '${wait.inSeconds}') ??
          '${f.message} You can ask again in ${wait.inSeconds} s.';
      _failedQuestion = q;
      Future<void>.delayed(wait, () {
        if (_disposed) return;
        _waitUntil = null;
        _notify();
      });
    } on Failure catch (f) {
      if (_disposed || session != _session) return;
      _unavailable = f.code == 'ai_unavailable' || f.code == 'ai_bad_response';
      _dataAccessOff = f.code == 'ai_data_access_disabled';
      _error = _dataAccessOff ? l10n?.aiDataAccessOff ?? f.message : f.message;
      _failedQuestion = _dataAccessOff ? null : q;
    } catch (_) {
      if (_disposed || session != _session) return;
      _error = l10n?.msgGeneric ?? 'Something went wrong. Please try again.';
      _failedQuestion = q;
    }
    _loading = false;
    _notify();
  }

  String _blockedText() =>
      l10n?.aiNoticeBlocked ??
      'Answer withheld: the automatic check could not confirm it. Ask '
          'again, or check the manual or a colleague.';

  /// One notice, in the language of the app, with the sources of the answer.
  String? _noticeFor(AiReply r) {
    final l = l10n;
    final text = switch (r.notice) {
      AiNotice.blocked => null, // the message itself says so
      AiNotice.verified =>
        l?.aiNoticeVerified ?? 'Verified against IMedora records',
      AiNotice.review =>
        l?.aiNoticeReview ??
            'This answer has not been verified. Check the record before '
                'relying on it',
      AiNotice.documents => l?.aiNoticeDocuments ?? 'From the reference documents',
      AiNotice.documentsReview =>
        l?.aiNoticeDocumentsReview ??
            'This answer has not been verified. Check the document before '
                'relying on it',
      AiNotice.general =>
        l?.aiNoticeGeneral ??
            "General information, not from the hospital's records",
    };
    // Record areas are codes: only documents have a name to show.
    final documents = [
      for (final d in r.references)
        if (d.kind != 'records')
          d.pages.isEmpty ? d.name : '${d.name} (${d.pages.join(', ')})',
    ];
    if (text == null || documents.isEmpty) return text;
    return '$text\n${l?.aiSources ?? 'Sources'}: ${documents.join(' · ')}';
  }

  /// "New chat".
  void reset() {
    _session++;
    _messages
      ..clear()
      ..add(_welcome());
    _loading = false;
    _error = null;
    _failedQuestion = null;
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
