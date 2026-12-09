import '../../../core/network/paged_result.dart';
import '../../tickets/domain/ticket.dart';
import 'device.dart';
import 'device_history.dart';

/// UI depends on this interface only.
/// MockDeviceRepository (demo) / ApiDeviceRepository (backend).
abstract class DeviceRepository {
  /// Resolves a scanned QR value (`GET /devices/qr/{qr}`). May return a
  /// limited view ([Device.isLimited]). Throws [NotFoundFailure] if unknown
  /// or out of scope, [ForbiddenFailure] (`department_required`).
  Future<Device> getByQrIdentifier(String qrIdentifier);

  /// Throws [NotFoundFailure] if unknown or out of scope.
  Future<Device> getById(String id);

  /// Devices the user can see (first page, at most 100).
  Future<List<Device>> listDevices();

  /// Paged search: `q` matches name, code, serial number, QR identifier and
  /// department name. Sorted by name.
  Future<PagedResult<Device>> searchDevices({
    String? query,
    int page = 1,
    int pageSize = 20,
  });

  /// `GET /devices/{id}/attachments` (plain array): manuals, certificates,
  /// photos. Technical staff only (department users: 403).
  Future<List<TicketAttachment>> getDeviceDocuments(String deviceId);

  /// `PATCH /devices/{id}` `{status}`: administrators and biomedical
  /// engineers of the device's hospital (others 403). Only active,
  /// under_maintenance and out_of_service ([DeviceStatus.decommissioned] is
  /// the archive endpoint, never sent from the app).
  Future<Device> updateStatus(String deviceId, DeviceStatus status);

  /// `POST /devices/{id}/attachments`: one document (photo; PDF when a file
  /// picker is available). Administrators and engineers; max 20 per device
  /// (409 `attachment_limit_reached`); not on archived devices (400).
  Future<TicketAttachment> uploadDeviceDocument(
      String deviceId, String filePath);

  /// `DELETE /attachments/{id}`: administrators and engineers of the hospital.
  Future<void> deleteDeviceDocument(String attachmentId);

  /// `GET /devices/{id}/history`, newest first. Technical staff see every
  /// type; department users only their own tickets.
  Future<PagedResult<DeviceHistoryEntry>> getDeviceHistory(
    String deviceId, {
    int page = 1,
    int pageSize = 20,
  });
}
