import '../../../core/constants/app_config.dart';
import '../../../core/network/api_client.dart';
import '../domain/ai_assistant_service.dart';
import '../domain/chat_message.dart';

/// `POST /ai/chat` (approved prompt §5.1, §8). Sent once, never retried
/// (the user retries). Questions and answers are never logged.
///
/// Errors: 503 `ai_unavailable` (assistant off / unreachable) and 502
/// `ai_bad_response` -> the screen shows "assistant unavailable"; 404 the
/// device is not visible; 422 too long; 429 wait `Retry-After`.
class ApiAiAssistantService implements AiAssistantService {
  ApiAiAssistantService(this._api);

  final ApiClient _api;

  /// Backend defaults: question 2000 characters, history 20 messages of
  /// 4000 characters.
  static const maxQuestion = 2000;
  static const maxHistory = 20;
  static const maxHistoryText = 4000;

  @override
  Future<AiReply> ask(AiRequest request) async {
    final json = await _api.post(
      '/ai/chat',
      body: {
        'question': request.question.trim(),
        // This app shows the one notice itself (AiReply.notice).
        'structured_notice': true,
        if (request.deviceId != null) 'device_id': request.deviceId,
        'history': historyToApi(request.history),
      },
      timeout: AppConfig.aiTimeout,
    ) as Map<String, dynamic>;
    return aiReplyFromJson(json);
  }
}

/// The last [ApiAiAssistantService.maxHistory] non-empty messages, each cut
/// to the backend's limit, oldest first.
List<Map<String, String>> historyToApi(List<ChatMessage> history) {
  final usable = [
    for (final m in history)
      if (m.text.trim().isNotEmpty) m,
  ];
  final start = usable.length > ApiAiAssistantService.maxHistory
      ? usable.length - ApiAiAssistantService.maxHistory
      : 0;
  return [
    for (final m in usable.skip(start))
      {
        'role': m.role == ChatRole.user ? 'user' : 'assistant',
        'text': m.text.length > ApiAiAssistantService.maxHistoryText
            ? m.text.substring(0, ApiAiAssistantService.maxHistoryText)
            : m.text,
      },
  ];
}

AiReply aiReplyFromJson(Map<String, dynamic> j) {
  final verification = j['verification'];
  final outcome = verification is Map ? verification['outcome'] : null;
  return AiReply(
    text: j['text'] as String? ?? '',
    followUps: [
      for (final f in (j['follow_ups'] as List? ?? const []))
        if (f is String && f.trim().isNotEmpty) f,
    ],
    source: AiSource.fromApi(j['source_type'] as String?),
    dataAvailable: j['data_available'] as bool? ?? true,
    // No (or an unknown) status is never a verified answer.
    needsReview: outcome != 'PASS' && outcome != 'BLOCK',
    checked: verification is Map && verification['checked'] == true,
    reasonCode: verification is Map
        ? verification['reason_code'] as String?
        : null,
    details: [
      for (final d in (j['details'] as List? ?? const []))
        if (d is String) d,
    ],
    answerType: j['answer_type'] as String?,
    references: [
      for (final r in (j['references'] as List? ?? const []))
        if (r is Map && r['name'] is String)
          AiReference(
            kind: r['kind'] as String? ?? 'document',
            name: r['name'] as String,
            pages: [
              for (final p in (r['pages'] as List? ?? const []))
                if (p is int) p,
            ],
          ),
    ],
    blocked: outcome == 'BLOCK',
  );
}
