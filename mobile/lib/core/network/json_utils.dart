/// Small, strict helpers for reading backend JSON.
DateTime? parseDateTime(Object? value) =>
    value is String ? DateTime.tryParse(value)?.toLocal() : null;

/// `YYYY-MM-DD` -> local date (no time zone shift).
DateTime? parseDate(Object? value) {
  if (value is! String) return null;
  final d = DateTime.tryParse(value);
  return d == null ? null : DateTime(d.year, d.month, d.day);
}

/// `YYYY-MM-DD` for request bodies and query parameters.
String formatApiDate(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-'
    '${d.month.toString().padLeft(2, '0')}-'
    '${d.day.toString().padLeft(2, '0')}';
