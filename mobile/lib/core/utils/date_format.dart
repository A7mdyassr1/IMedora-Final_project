import '../../l10n/gen/app_localizations.dart';

String _two(int n) => n.toString().padLeft(2, '0');

/// 2026-10-02 (numeric, the same in English and Arabic).
String formatDate(DateTime d) {
  final l = d.toLocal();
  return '${l.year}-${_two(l.month)}-${_two(l.day)}';
}

/// 2026-10-02 14:05
String formatDateTime(DateTime d) {
  final l = d.toLocal();
  return '${formatDate(l)} ${_two(l.hour)}:${_two(l.minute)}';
}

/// "Just now", "5 min ago", "3 h ago", "2 d ago", then a plain date.
/// In the app language when [l10n] is given (English otherwise).
String formatRelative(DateTime d, {DateTime? now, AppLocalizations? l10n}) {
  final diff = (now ?? DateTime.now()).difference(d);
  if (diff.inMinutes < 1) return l10n?.justNow ?? 'Just now';
  if (diff.inMinutes < 60) {
    return l10n?.minutesAgo('${diff.inMinutes}') ?? '${diff.inMinutes} min ago';
  }
  if (diff.inHours < 24) {
    return l10n?.hoursAgo('${diff.inHours}') ?? '${diff.inHours} h ago';
  }
  if (diff.inDays < 7) {
    return l10n?.daysAgo('${diff.inDays}') ?? '${diff.inDays} d ago';
  }
  return formatDate(d);
}
