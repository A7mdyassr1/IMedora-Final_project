import '../../../core/network/paged_result.dart';
import '../../maintenance/domain/maintenance.dart';

/// `InventoryResponse`: one part's stock at one hospital. Read only.
class StockItem {
  const StockItem({
    required this.id,
    required this.part,
    required this.quantityOnHand,
    this.hospitalId,
    this.hospitalName,
    this.reorderThreshold,
    this.isLowStock = false,
  });
  final String id;
  final String? hospitalId;
  final String? hospitalName;
  final PartRef part;
  final int quantityOnHand;
  final int? reorderThreshold;
  final bool isLowStock;
}

/// Stock levels, for picking parts (approved prompt §5.3). Read only.
abstract class InventoryRepository {
  /// `GET /inventory?hospital_id=&q=`. Pass the DEVICE's hospital: a part
  /// not stocked there cannot be used (409 `part_not_stocked`).
  Future<PagedResult<StockItem>> searchStock({
    String? hospitalId,
    String? query,
    int page = 1,
    int pageSize = 20,
  });
}
