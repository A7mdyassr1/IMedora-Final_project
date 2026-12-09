/// One page of a backend list: `{"items", "total", "page", "page_size"}`.
/// (Not called `Page` to avoid clashing with Flutter's navigator `Page`.)
class PagedResult<T> {
  const PagedResult({
    required this.items,
    required this.total,
    required this.page,
    required this.pageSize,
  });

  final List<T> items;
  final int total;
  final int page;
  final int pageSize;

  bool get hasMore => page * pageSize < total;

  static PagedResult<T> fromJson<T>(
    Map<String, dynamic> json,
    T Function(Map<String, dynamic>) item,
  ) {
    final raw = json['items'] as List<dynamic>? ?? const [];
    return PagedResult<T>(
      items: [for (final e in raw) item(e as Map<String, dynamic>)],
      total: (json['total'] as num?)?.toInt() ?? raw.length,
      page: (json['page'] as num?)?.toInt() ?? 1,
      pageSize: (json['page_size'] as num?)?.toInt() ?? raw.length,
    );
  }
}
