import 'dart:async';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/widgets/state_views.dart';
import '../domain/device.dart';
import '../domain/device_repository.dart';
import 'device_badges.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// Browse and search the devices the user can see (department users: their
/// department; staff: their hospital; admins: the organization).
/// Loads pages of 20 as the list scrolls.
class DevicesScreen extends StatefulWidget {
  const DevicesScreen({super.key});

  @override
  State<DevicesScreen> createState() => _DevicesScreenState();
}

class _DevicesScreenState extends State<DevicesScreen> {
  static const _pageSize = 20;

  final _scroll = ScrollController();
  final List<Device> _items = [];
  Timer? _debounce;
  String _query = '';
  int _page = 0;
  int _total = 0;
  bool _loading = false;
  Failure? _error;
  int _requestId = 0;

  bool get _hasMore => _items.length < _total;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_onScroll);
    _reload();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _scroll.dispose();
    super.dispose();
  }

  void _onScroll() {
    if (_scroll.position.extentAfter < 300 && !_loading && _hasMore) {
      _loadNext();
    }
  }

  void _onQueryChanged(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 400), () {
      final q = value.trim();
      if (q == _query) return;
      _query = q;
      _reload();
    });
  }

  Future<void> _reload() async {
    _items.clear();
    _page = 0;
    _total = 0;
    _error = null;
    await _loadNext();
  }

  Future<void> _loadNext() async {
    final id = ++_requestId;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final result = await context.read<DeviceRepository>().searchDevices(
        query: _query,
        page: _page + 1,
        pageSize: _pageSize,
      );
      if (!mounted || id != _requestId) return;
      setState(() {
        _items.addAll(result.items);
        _page = result.page;
        _total = result.total;
        _loading = false;
      });
    } on Failure catch (f) {
      if (!mounted || id != _requestId) return;
      setState(() {
        _error = f;
        _loading = false;
      });
    } catch (_) {
      if (!mounted || id != _requestId) return;
      setState(() {
        _error = Failure(context.l10n.loadDevicesFailed);
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.navDevices)),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(
              AppSpacing.lg,
              AppSpacing.sm,
              AppSpacing.lg,
              AppSpacing.sm,
            ),
            child: TextField(
              onChanged: _onQueryChanged,
              textInputAction: TextInputAction.search,
              decoration: InputDecoration(
                hintText: context.l10n.searchDevices,
                prefixIcon: Icon(Icons.search),
              ),
            ),
          ),
          Expanded(child: _body()),
        ],
      ),
    );
  }

  Widget _body() {
    final error = _error;
    if (_items.isEmpty) {
      if (_loading) return LoadingView(message: context.l10n.loadingDevices);
      if (error != null) {
        return ErrorView(message: error.message, onRetry: _reload);
      }
      return EmptyView(
        icon: Icons.medical_services_outlined,
        message: _query.isEmpty
            ? context.l10n.noDevices
            : context.l10n.noDevicesMatch(_query),
      );
    }
    return RefreshIndicator(
      onRefresh: _reload,
      child: ListView.builder(
        controller: _scroll,
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          0,
          AppSpacing.md,
          AppSpacing.xl,
        ),
        itemCount: _items.length + 1,
        itemBuilder: (context, i) {
          if (i < _items.length) return _DeviceTile(device: _items[i]);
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

class _DeviceTile extends StatelessWidget {
  const _DeviceTile({required this.device});
  final Device device;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    // With large text the status goes under the name (no room at the end).
    final largeText = MediaQuery.textScalerOf(context).scale(1) > 1.3;
    final details = Text(
      [
        device.deviceCode,
        device.department,
        if (device.isArchived) context.l10n.archived,
      ].where((s) => s.isNotEmpty).join(' - '),
      style: theme.textTheme.bodySmall,
    );
    return Card(
      child: ListTile(
        leading: const Icon(Icons.monitor_heart_outlined),
        title: Text(device.name),
        subtitle: largeText
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  details,
                  const SizedBox(height: AppSpacing.sm),
                  DeviceStatusChip(status: device.status),
                ],
              )
            : details,
        trailing: largeText ? null : DeviceStatusChip(status: device.status),
        onTap: () =>
            context.push(AppRoutes.devicePath(device.id), extra: device),
      ),
    );
  }
}
