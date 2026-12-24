import 'chat_message.dart';

class AiRequest {
  const AiRequest({
    required this.question,
    this.deviceId,
    this.history = const [],
  });

  final String question;

  /// Set when the chat was opened from a device ("Ask AI" on Device Overview).
  final String? deviceId;

  /// Conversation so far (includes the new question as the last message).
  final List<ChatMessage> history;
}

/// Where an answer comes from (`source_type`).
enum AiSource {
  structuredData,
  generalKnowledge,
  ragDocument,
  mixed,
  unavailable,
  unknown;

  static AiSource fromApi(String? v) => switch (v) {
        'structured_data' => structuredData,
        'general_knowledge' => generalKnowledge,
        'rag_document' => ragDocument,
        'mixed' => mixed,
        'unavailable' => unavailable,
        _ => unknown,
      };
}

class AiReply {
  const AiReply({
    required this.text,
    this.followUps = const [],
    this.source = AiSource.unknown,
    this.dataAvailable = true,
    this.needsReview = false,
    this.blocked = false,
  });
  final String text;
  final List<String> followUps;
  final AiSource source;

  /// False when the answer had to say that the data is not available.
  final bool dataAvailable;

  /// The answer was not verified automatically (`verification.outcome` =
  /// `REVIEW_REQUIRED`, an additive field of newer backends): a person must
  /// confirm it.
  final bool needsReview;

  /// The automatic check withheld the generated answer
  /// (`verification.outcome` = `BLOCK`): [text] is the server's fixed
  /// message, not an answer, and must not be shown like one.
  final bool blocked;
}

/// UI depends on this interface only: MockAiAssistantService (demo) or
/// ApiAiAssistantService (`POST /ai/chat`; the backend proxies to the AI
/// service: the app never talks to an AI provider and holds no AI key).
abstract class AiAssistantService {
  /// Throws a [Failure] (e.g. NetworkFailure) if the assistant is unreachable.
  Future<AiReply> ask(AiRequest request);
}
