import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/errors/failures.dart';
import '../../../core/utils/date_format.dart';
import '../../devices/domain/device.dart';
import '../domain/quality.dart';

/// QA and risk forms for biomedical engineers and administrators.
///
/// Each dialog sends its write ONCE: Save is disabled while it runs, the
/// dialog closes with the server's answer on success, and on an error it
/// stays open with the message (nothing was saved).

/// `POST /qa-records`. Returns the created record, or null if cancelled.
Future<QaRecord?> showNewQaDialog(BuildContext context,
        {required String deviceId}) =>
    showDialog<QaRecord>(
      context: context,
      builder: (_) => _QaDialog(deviceId: deviceId),
    );

/// `PATCH /qa-records/{id}`: the result of a pending check, or corrected
/// findings / next due date of a final one.
Future<QaRecord?> showQaResultDialog(BuildContext context,
        {required QaRecord record}) =>
    showDialog<QaRecord>(
      context: context,
      builder: (_) => _QaDialog(existing: record),
    );

/// `POST /risk-assessments`, or `PATCH /risk-assessments/{id}` when
/// [existing] is given.
Future<RiskAssessment?> showRiskDialog(BuildContext context,
        {String? deviceId, RiskAssessment? existing}) =>
    showDialog<RiskAssessment>(
      context: context,
      builder: (_) => _RiskDialog(deviceId: deviceId, existing: existing),
    );

String riskLevelLabel(RiskLevel l) => switch (l) {
      RiskLevel.low => 'Low',
      RiskLevel.medium => 'Medium',
      RiskLevel.high => 'High',
      RiskLevel.critical => 'Critical',
    };

class _QaDialog extends StatefulWidget {
  const _QaDialog({this.deviceId, this.existing});
  final String? deviceId;
  final QaRecord? existing;

  @override
  State<_QaDialog> createState() => _QaDialogState();
}

class _QaDialogState extends State<_QaDialog> {
  late QaRecordType _type =
      widget.existing?.recordType ?? QaRecordType.inspection;
  late QaStatus _status = widget.existing?.status ?? QaStatus.pending;
  late final _findings =
      TextEditingController(text: widget.existing?.findings ?? '');
  late DateTime? _nextDue = widget.existing?.nextDueDate;
  bool _saving = false;
  String? _error;

  bool get _isNew => widget.existing == null;

  /// A pass / fail result is final: only pending records can get one.
  bool get _resultLocked =>
      !_isNew && widget.existing!.status != QaStatus.pending;

  @override
  void dispose() {
    _findings.dispose();
    super.dispose();
  }

  Future<void> _pickDue() async {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final picked = await showDatePicker(
      context: context,
      initialDate: _nextDue != null && !_nextDue!.isBefore(today)
          ? _nextDue!
          : today.add(const Duration(days: 180)),
      firstDate: today,
      lastDate: today.add(const Duration(days: 3650)),
    );
    if (picked != null && mounted) setState(() => _nextDue = picked);
  }

  Future<void> _save() async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    final repo = context.read<QualityRepository>();
    try {
      final QaRecord result;
      if (_isNew) {
        result = await repo.createQa(NewQaRecord(
          deviceId: widget.deviceId!,
          recordType: _type,
          status: _status,
          findings: _findings.text,
          nextDueDate: _nextDue,
        ));
      } else {
        final e = widget.existing!;
        final findings = _findings.text.trim();
        result = await repo.recordQaResult(
          e.id,
          status: _status != e.status ? _status : null,
          findings: findings != (e.findings ?? '') ? findings : null,
          nextDueDate: _nextDue != e.nextDueDate ? _nextDue : null,
        );
      }
      if (mounted) Navigator.of(context).pop(result);
    } on Failure catch (f) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = f.fieldErrors.isEmpty
            ? f.message
            : f.fieldErrors.values.join('\n');
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = 'Unable to save the QA check.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AlertDialog(
      title: Text(_isNew ? 'New QA check' : 'QA result'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (_isNew)
              DropdownButtonFormField<QaRecordType>(
                isExpanded: true,
                initialValue: _type,
                decoration: const InputDecoration(labelText: 'Type of check'),
                items: [
                  for (final t in QaRecordType.values)
                    DropdownMenuItem(value: t, child: Text(t.label)),
                ],
                onChanged: _saving ? null : (v) => setState(() => _type = v!),
              )
            else
              Text(widget.existing!.recordType.label,
                  style: theme.textTheme.titleMedium),
            const SizedBox(height: 12),
            Text('Result', style: theme.textTheme.labelLarge),
            const SizedBox(height: 4),
            SegmentedButton<QaStatus>(
              segments: [
                for (final s in QaStatus.values)
                  ButtonSegment(value: s, label: Text(s.label)),
              ],
              selected: {_status},
              onSelectionChanged: _saving || _resultLocked
                  ? null
                  : (v) => setState(() => _status = v.first),
            ),
            if (_resultLocked)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text('A final result cannot change.',
                    style: theme.textTheme.bodySmall),
              )
            else if (_status != QaStatus.pending)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text('Pass and fail are final.',
                    style: theme.textTheme.bodySmall),
              ),
            const SizedBox(height: 12),
            TextField(
              controller: _findings,
              enabled: !_saving,
              minLines: 2,
              maxLines: 5,
              maxLength: 4000,
              decoration: const InputDecoration(labelText: 'Findings'),
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Next due date'),
              subtitle: Text(_nextDue == null ? 'None' : formatDate(_nextDue!)),
              trailing: TextButton(
                onPressed: _saving ? null : _pickDue,
                child: const Text('Change'),
              ),
            ),
            if (_error != null)
              Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(),
          child: const Text('Back'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Saving...' : 'Save'),
        ),
      ],
    );
  }
}

class _RiskDialog extends StatefulWidget {
  const _RiskDialog({this.deviceId, this.existing});
  final String? deviceId;
  final RiskAssessment? existing;

  @override
  State<_RiskDialog> createState() => _RiskDialogState();
}

class _RiskDialogState extends State<_RiskDialog> {
  late RiskLevel? _level = widget.existing?.riskLevel;
  late final _notes =
      TextEditingController(text: widget.existing?.notes ?? '');
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _notes.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_saving || _level == null) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    final repo = context.read<QualityRepository>();
    try {
      final e = widget.existing;
      final RiskAssessment result;
      if (e == null) {
        result = await repo.createRisk(widget.deviceId!, _level!,
            notes: _notes.text);
      } else {
        final notes = _notes.text.trim();
        result = await repo.correctRisk(e.id,
            level: _level != e.riskLevel ? _level : null,
            notes: notes != (e.notes ?? '') ? notes : null);
      }
      if (mounted) Navigator.of(context).pop(result);
    } on Failure catch (f) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = f.message;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = 'Unable to save the risk assessment.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AlertDialog(
      title: Text(widget.existing == null
          ? 'New risk assessment'
          : 'Correct the assessment'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final l in RiskLevel.values)
                ChoiceChip(
                  label: Text(riskLevelLabel(l)),
                  selected: _level == l,
                  onSelected: _saving ? null : (_) => setState(() => _level = l),
                ),
            ]),
            const SizedBox(height: 12),
            TextField(
              controller: _notes,
              enabled: !_saving,
              minLines: 2,
              maxLines: 5,
              maxLength: 4000,
              decoration: const InputDecoration(labelText: 'Notes'),
            ),
            if (_error != null)
              Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.of(context).pop(),
          child: const Text('Back'),
        ),
        FilledButton(
          onPressed: _saving || _level == null ? null : _save,
          child: Text(_saving ? 'Saving...' : 'Save'),
        ),
      ],
    );
  }
}
