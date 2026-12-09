import '../../../core/network/paged_result.dart';
import '../../devices/domain/device.dart';
import '../../maintenance/domain/maintenance.dart';
import '../../tickets/domain/ticket.dart';

enum QaRecordType { inspection, calibration, compliance }

enum QaStatus { pending, pass, fail }

extension QaRecordTypeX on QaRecordType {
  String get label => switch (this) {
        QaRecordType.inspection => 'Inspection',
        QaRecordType.calibration => 'Calibration',
        QaRecordType.compliance => 'Compliance',
      };
}

extension QaStatusX on QaStatus {
  String get label => switch (this) {
        QaStatus.pending => 'Pending',
        QaStatus.pass => 'Pass',
        QaStatus.fail => 'Fail',
      };
}

/// `QARecordResponse`, or a `QADueItem` (with [dueStatus] / [daysUntilDue]).
class QaRecord {
  const QaRecord({
    required this.id,
    required this.device,
    required this.recordType,
    required this.status,
    required this.performedAt,
    required this.performedBy,
    this.findings,
    this.nextDueDate,
    this.dueStatus,
    this.daysUntilDue,
  });
  final String id;
  final WorkDevice device;
  final QaRecordType recordType;
  final QaStatus status;
  final String? findings;
  final DateTime performedAt;
  final DateTime? nextDueDate;
  final TicketPerson performedBy;

  /// `overdue` or `upcoming` (due list only).
  final String? dueStatus;

  /// Negative when overdue (due list only).
  final int? daysUntilDue;

  bool get isOverdue => dueStatus == 'overdue';
}

/// `RiskAssessmentResponse`.
class RiskAssessment {
  const RiskAssessment({
    required this.id,
    required this.device,
    required this.riskLevel,
    required this.assessedAt,
    required this.assessedBy,
    this.notes,
  });
  final String id;
  final WorkDevice device;
  final RiskLevel riskLevel;
  final String? notes;
  final DateTime assessedAt;
  final TicketPerson assessedBy;
}

/// `POST /qa-records`. A `pass` / `fail` [status] is final; `pending` can
/// get its result later with [QualityRepository.recordQaResult].
class NewQaRecord {
  const NewQaRecord({
    required this.deviceId,
    required this.recordType,
    this.status = QaStatus.pending,
    this.findings,
    this.nextDueDate,
  });
  final String deviceId;
  final QaRecordType recordType;
  final QaStatus status;
  final String? findings;

  /// On or after today (422 otherwise).
  final DateTime? nextDueDate;
}

/// QA checks and risk assessments. Reads are for technical staff; writes
/// for biomedical engineers (own hospital) and administrators (403 for
/// others). Writes are never retried.
abstract class QualityRepository {
  /// `POST /qa-records` (performed now, by the signed-in user).
  Future<QaRecord> createQa(NewQaRecord record);

  /// `PATCH /qa-records/{id}`: the result of a pending check ([status]
  /// pass / fail; anything else 409 `invalid_qa_status_transition`) and/or
  /// corrected [findings] / [nextDueDate].
  Future<QaRecord> recordQaResult(
    String recordId, {
    QaStatus? status,
    String? findings,
    DateTime? nextDueDate,
  });

  /// `POST /risk-assessments` (assessed now). Updates the device's
  /// current risk level.
  Future<RiskAssessment> createRisk(String deviceId, RiskLevel level,
      {String? notes});

  /// `PATCH /risk-assessments/{id}`: corrects the level and/or notes.
  Future<RiskAssessment> correctRisk(String assessmentId,
      {RiskLevel? level, String? notes});

  /// `GET /qa-records/due`: overdue and upcoming checks, soonest first.
  Future<PagedResult<QaRecord>> getDueQa({
    int withinDays = 30,
    bool includeOverdue = true,
    int page = 1,
    int pageSize = 20,
  });

  /// `GET /devices/{id}/qa-records`.
  Future<PagedResult<QaRecord>> getDeviceQaRecords(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  });

  /// `GET /devices/{id}/risk-assessments`.
  Future<PagedResult<RiskAssessment>> getDeviceRiskAssessments(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  });
}
