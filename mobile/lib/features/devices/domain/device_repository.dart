import '../../../core/network/paged_result.dart';
import 'device.dart';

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
}
