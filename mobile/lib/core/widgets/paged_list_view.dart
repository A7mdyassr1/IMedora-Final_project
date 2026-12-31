import 'package:flutter/material.dart';

import '../errors/failures.dart';
import '../network/paged_result.dart';
import 'state_views.dart';
import '../../core/theme/app_tokens.dart';
import '../../l10n/l10n.dart';

/// A backend list page by page: infinite scroll, pull to refresh, and the
/// loading / empty / error / forbidden / not-found states.
class PagedListView<T> extends StatefulWidget {
  const PagedListView({
    super.key,
    required this.load,
    required this.itemBuilder,
    required this.emptyMessage,
    this.emptyIcon = Icons.inbox_outlined,
    this.pageSize = 20,
    this.padding = const EdgeInsets.fromLTRB(
      AppSpacing.md,
      AppSpacing.sm,
      AppSpacing.md,
      AppSpacing.xl,
    ),
  });

  final Future<PagedResult<T>> Function(int page, int pageSize) load;
  final Widget Function(BuildContext context, T item) itemBuilder;
  final String emptyMessage;
  final IconData emptyIcon;
  final int pageSize;
  final EdgeInsets padding;

  @override
  State<PagedListView<T>> createState() => PagedListViewState<T>();
}

class PagedListViewState<T> extends State<PagedListView<T>> {
  final _scroll = ScrollController();
  final List<T> _items = [];
  int _page = 0;
  int _total = 0;
  bool _loading = false;
  Failure? _error;
  int _requestId = 0;

  bool get _hasMore => _items.length < _total;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.position.extentAfter < 300 && !_loading && _hasMore) {
        _loadNext();
      }
    });
    reload();
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  /// Starts again from page 1 (e.g. after an action changed the list).
  Future<void> reload() {
    _items.clear();
    _page = 0;
    _total = 0;
    return _loadNext();
  }

  Future<void> _loadNext() async {
    final id = ++_requestId;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await widget.load(_page + 1, widget.pageSize);
      if (!mounted || id != _requestId) return;
      setState(() {
        _items.addAll(r.items);
        _page = r.page;
        _total = r.total;
        _loading = false;
      });
    } catch (e) {
      if (!mounted || id != _requestId) return;
      setState(() {
        _error = e is Failure ? e : Failure(context.l10n.loadListFailed);
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final error = _error;
    if (_items.isEmpty) {
      if (_loading) return const LoadingView();
      if (error is ForbiddenFailure) {
        return EmptyView(
          icon: Icons.lock_outline,
          message: context.l10n.msg(error.message),
        );
      }
      if (error is NotFoundFailure) {
        return EmptyView(
          icon: Icons.search_off,
          message: context.l10n.msgNotAvailable,
        );
      }
      if (error != null) {
        return ErrorView(message: error.message, onRetry: reload);
      }
      return RefreshIndicator(
        onRefresh: reload,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            const SizedBox(height: AppSpacing.xxxl),
            EmptyView(icon: widget.emptyIcon, message: widget.emptyMessage),
          ],
        ),
      );
    }
    return RefreshIndicator(
      onRefresh: reload,
      child: ListView.builder(
        controller: _scroll,
        physics: const AlwaysScrollableScrollPhysics(),
        padding: widget.padding,
        itemCount: _items.length + 1,
        itemBuilder: (context, i) {
          if (i < _items.length) return widget.itemBuilder(context, _items[i]);
          if (_loading) {
            return const Padding(
              padding: EdgeInsets.all(AppSpacing.lg),
              child: Center(child: CircularProgressIndicator()),
            );
          }
          if (error != null) {
            return Center(
              child: TextButton.icon(
                onPressed: _loadNext,
                icon: const Icon(Icons.refresh),
                label: Text(
                  context.l10n.errorTryAgain(context.l10n.msg(error.message)),
                ),
              ),
            );
          }
          return const SizedBox(height: AppSpacing.sm);
        },
      ),
    );
  }
}
