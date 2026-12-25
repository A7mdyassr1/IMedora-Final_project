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

/// A source of an answer: a record area (`records`), a document, or a manual
/// to read beside the answer (`see_also`).
class AiReference {
  const AiReference({
    required this.kind,
    required this.name,
    this.pages = const [],
  });
  final String kind;
  final String name;
  final List<int> pages;
}

/// The ONE notice shown under an answer (same rule as the backend's
/// `ai_notice.py` and the web app).
enum AiNotice { verified, review, documents, documentsReview, general, blocked }

class AiReply {
  const AiReply({
    required this.text,
    this.followUps = const [],
    this.source = AiSource.unknown,
    this.dataAvailable = true,
    this.needsReview = false,
    this.blocked = false,
    this.checked = false,
    this.reasonCode,
    this.answerType,
    this.references = const [],
    this.details = const [],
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

  /// The claim-by-claim check ran over the answer.
  final bool checked;

  /// `hospital_records`, `documents` or `general_knowledge`; null from an
  /// older backend.
  final String? answerType;
  final List<AiReference> references;

  /// Name of the rule that decided the outcome, and what the checks found.
  final String? reasonCode;
  final List<String> details;

  /// Only an answer from hospital records that passed the claim-by-claim check
  /// is called verified.
  AiNotice get notice {
    if (blocked) return AiNotice.blocked;
    final type =
        answerType ??
        switch (source) {
          AiSource.generalKnowledge => 'general_knowledge',
          AiSource.ragDocument => 'documents',
          _ => 'hospital_records',
        };
    if (type == 'general_knowledge') return AiNotice.general;
    // It passed because there was nothing to check: nothing was verified.
    final passed =
        !needsReview &&
        checked &&
        reasonCode != 'NO_CHECKABLE_CLAIMS' &&
        source != AiSource.mixed;
    if (type == 'documents') {
      return passed ? AiNotice.documents : AiNotice.documentsReview;
    }
    return passed ? AiNotice.verified : AiNotice.review;
  }
}

/// UI depends on this interface only: MockAiAssistantService (demo) or
/// ApiAiAssistantService (`POST /ai/chat`; the backend proxies to the AI
/// service: the app never talks to an AI provider and holds no AI key).
abstract class AiAssistantService {
  /// Throws a [Failure] (e.g. NetworkFailure) if the assistant is unreachable.
  Future<AiReply> ask(AiRequest request);
}
