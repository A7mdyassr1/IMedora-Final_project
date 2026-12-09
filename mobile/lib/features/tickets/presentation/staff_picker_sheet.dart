import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../../core/widgets/state_views.dart';
import '../domain/staff_member.dart';
import '../domain/ticket_workflow_repository.dart';

/// Pick a technician or engineer of [hospitalId] to assign to a ticket
/// (`GET /staff?sort=workload`: least busy first). People in [exclude]
/// (already assigned) are shown but cannot be picked.
Future<StaffMember?> showStaffPicker(
  BuildContext context, {
  required String? hospitalId,
  Set<String> exclude = const {},
}) =>
    showModalBottomSheet<StaffMember>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => FractionallySizedBox(
        heightFactor: 0.85,
        child: _StaffPicker(hospitalId: hospitalId, exclude: exclude),
      ),
    );

class _StaffPicker extends StatefulWidget {
  const _StaffPicker({required this.hospitalId, required this.exclude});
  final String? hospitalId;
  final Set<String> exclude;

  @override
  State<_StaffPicker> createState() => _StaffPickerState();
}

class _StaffPickerState extends State<_StaffPicker> {
  late Future<PagedResult<StaffMember>> _future;
  String _query = '';
  Timer? _debounce;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  void _load() {
    _future = context.read<TicketWorkflowRepository>().getStaff(
        hospitalId: widget.hospitalId, query: _query, pageSize: 50);
  }

  void _onSearch(String v) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), () {
      if (!mounted) return;
      setState(() {
        _query = v;
        _load();
      });
    });
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
          child: Row(
            children: [
              Expanded(
                child: Text('Assign to',
                    style: Theme.of(context).textTheme.titleLarge),
              ),
              IconButton(
                tooltip: 'Close',
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: TextField(
            decoration: const InputDecoration(
              prefixIcon: Icon(Icons.search),
              hintText: 'Search name or e-mail',
            ),
            onChanged: _onSearch,
          ),
        ),
        const SizedBox(height: 8),
        Expanded(
          child: FutureBuilder<PagedResult<StaffMember>>(
            future: _future,
            builder: (context, snap) {
              if (snap.connectionState != ConnectionState.done) {
                return const LoadingView();
              }
              if (snap.hasError) {
                final e = snap.error;
                if (e is ForbiddenFailure) {
                  return EmptyView(icon: Icons.lock_outline, message: e.message);
                }
                return ErrorView(
                  message: e is Failure ? e.message : 'Unable to load staff.',
                  onRetry: () => setState(_load),
                );
              }
              final people = snap.data!.items;
              if (people.isEmpty) {
                return const EmptyView(
                    icon: Icons.person_search_outlined,
                    message: 'No technician or engineer matches.');
              }
              return ListView.builder(
                itemCount: people.length,
                itemBuilder: (context, i) {
                  final p = people[i];
                  final taken = widget.exclude.contains(p.id);
                  return ListTile(
                    enabled: !taken,
                    leading: CircleAvatar(
                        child: Text(p.fullName.isEmpty
                            ? '?'
                            : p.fullName.characters.first.toUpperCase())),
                    title: Text(p.fullName),
                    subtitle: Text(taken
                        ? '${p.roleLabel} - already assigned'
                        : '${p.roleLabel} - ${p.openAssignments} open '
                            '${p.openAssignments == 1 ? 'ticket' : 'tickets'}'),
                    onTap: taken ? null : () => Navigator.of(context).pop(p),
                  );
                },
              );
            },
          ),
        ),
      ],
    );
  }
}
