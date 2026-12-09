import '../../../core/network/api_client.dart';
import '../../../core/network/paged_result.dart';
import '../../maintenance/data/api_maintenance_repository.dart';
import '../domain/inventory.dart';

/// Stock levels through the backend (read only).
class ApiInventoryRepository implements InventoryRepository {
  ApiInventoryRepository(this._api);

  final ApiClient _api;

  @override
  Future<PagedResult<StockItem>> searchStock({
    String? hospitalId,
    String? query,
    int page = 1,
    int pageSize = 20,
  }) async {
    final q = query?.trim();
    final json = await _api.get('/inventory', query: {
      'hospital_id': hospitalId,
      'q': (q == null || q.isEmpty) ? null : q,
      'page': page,
      'page_size': pageSize,
    }) as Map<String, dynamic>;
    return PagedResult.fromJson(json, stockItemFromJson);
  }
}

StockItem stockItemFromJson(Map<String, dynamic> j) {
  final hospital = j['hospital'] as Map<String, dynamic>?;
  return StockItem(
    id: j['id'] as String,
    hospitalId: hospital?['id'] as String?,
    hospitalName: hospital?['name'] as String?,
    part: partRefFromJson(j['part'] as Map<String, dynamic>),
    quantityOnHand: (j['quantity_on_hand'] as num?)?.toInt() ?? 0,
    reorderThreshold: (j['reorder_threshold'] as num?)?.toInt(),
    isLowStock: j['is_low_stock'] as bool? ?? false,
  );
}
