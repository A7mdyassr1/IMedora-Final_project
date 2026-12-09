import '../../../core/network/paged_result.dart';
import '../../tickets/domain/ticket.dart';
import 'maintenance.dart';

/// Maintenance work (approved prompt §5.3). Writes are never retried.
abstract class MaintenanceRepository {
  /// `GET /maintenance-types` (plain array). Empty: ask an administrator.
  Future<List<MaintenanceType>> getTypes();

  /// `POST /maintenance-records`. 409 `insufficient_stock` /
  /// `part_not_stocked` undo the whole record.
  Future<MaintenanceRecord> createRecord(NewMaintenanceRecord record);

  Future<MaintenanceRecord> getRecord(String id);

  /// `GET /maintenance-records?device_id=&ticket_id=`, newest first.
  Future<PagedResult<MaintenanceRecord>> listRecords({
    String? deviceId,
    String? ticketId,
    int page = 1,
    int pageSize = 20,
  });

  /// `POST /maintenance-records/{id}/parts`: the performer (or an engineer).
  Future<MaintenanceRecord> addPart(String recordId, PartUse part);

  /// `PATCH /maintenance-records/{id}`: engineers (own hospital) and
  /// administrators correct the description and/or the work date (not on
  /// scheduled records: 409). Records are never deleted.
  Future<MaintenanceRecord> correctRecord(
    String recordId, {
    String? description,
    DateTime? performedAt,
  });

  /// `PATCH /maintenance-records/{id}/parts/{part_id}` (engineers, admins):
  /// [partId] is the catalog part's id. The difference is taken from (or
  /// given back to) stock: 409 `insufficient_stock`.
  Future<MaintenanceRecord> changePartQuantity(
      String recordId, String partId, int quantity);

  /// `DELETE /maintenance-records/{id}/parts/{part_id}` (engineers, admins):
  /// the quantity goes back to stock.
  Future<MaintenanceRecord> removePart(String recordId, String partId);

  /// `GET /maintenance-records/{id}/attachments` (plain array).
  Future<List<TicketAttachment>> getRecordDocuments(String recordId);

  /// `POST /maintenance-records/{id}/attachments`, one file per call
  /// (max 20 per record).
  Future<TicketAttachment> uploadRecordDocument(String recordId, String filePath);

  /// `GET /maintenance-schedules`: active schedules, soonest first.
  /// [overdueOnly] or [dueBefore] narrow it.
  Future<PagedResult<MaintenanceSchedule>> getDueSchedules({
    bool overdueOnly = false,
    DateTime? dueBefore,
    int page = 1,
    int pageSize = 20,
  });

  /// `GET /devices/{id}/maintenance-schedules`.
  Future<PagedResult<MaintenanceSchedule>> getDeviceSchedules(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  });
}
