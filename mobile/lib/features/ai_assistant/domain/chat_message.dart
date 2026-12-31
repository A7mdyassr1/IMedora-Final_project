enum ChatRole { user, assistant }

class ChatMessage {
  const ChatMessage({
    required this.id,
    required this.role,
    required this.text,
    required this.createdAt,
    this.followUps = const [],
    this.notice,
    this.withheld = false,
    this.details = const [],
  });

  final String id;
  final ChatRole role;
  final String text;
  final DateTime createdAt;

  /// Suggested next questions (assistant messages only).
  final List<String> followUps;

  /// How far to trust an answer, shown under it (assistant messages only):
  /// e.g. general knowledge, data not available, not verified.
  final String? notice;

  /// The answer was withheld by the automatic check ([notice] says so): the
  /// bubble is shown as a warning, not as an answer.
  final bool withheld;

  /// Technical reason of the notice, behind the "Details" button.
  final List<String> details;
}
