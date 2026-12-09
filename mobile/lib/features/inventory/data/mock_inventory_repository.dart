import '../../../core/errors/failures.dart';
import '../../../core/network/paged_result.dart';
import '../../maintenance/domain/maintenance.dart';
import '../domain/inventory.dart';

/// Demo stock (one hospital). MockMaintenanceRepository takes parts from it.
class MockInventoryRepository implements InventoryRepository {
  MockInventoryRepository() {
    _stock.addAll([
      _item('inv-1', const PartRef(
          id: 'part-1', name: 'Pressure sensor', partNumber: 'PN-PS-010', unit: 'piece'), 4),
      _item('inv-2', const PartRef(
          id: 'part-2', name: 'Power supply unit', partNumber: 'PN-PSU-016', unit: 'piece'), 0,
          threshold: 1),
      _item('inv-3', const PartRef(
          id: 'part-3', name: 'Patient tubing set', partNumber: 'PN-TUB-200', unit: 'set'), 25),
      _item('inv-4', const PartRef(
          id: 'part-4', name: 'Fuse 5A', partNumber: 'PN-FUSE-5A', unit: 'piece'), 2,
          threshold: 5),
    ]);
  }

  static const _hospitalId = '33333333-3333-3333-3333-000000000001';
  final List<StockItem> _stock = [];

  static StockItem _item(String id, PartRef part, int qty, {int? threshold}) =>
      StockItem(
        id: id,
        hospitalId: _hospitalId,
        hospitalName: 'Cairo Medical Center - Main Campus',
        part: part,
        quantityOnHand: qty,
        reorderThreshold: threshold,
        isLowStock: threshold != null && qty <= threshold,
      );

  @override
  Future<PagedResult<StockItem>> searchStock({
    String? hospitalId,
    String? query,
    int page = 1,
    int pageSize = 20,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    final q = query?.trim().toLowerCase() ?? '';
    final list = _stock
        .where((s) =>
            q.isEmpty ||
            s.part.name.toLowerCase().contains(q) ||
            s.part.partNumber.toLowerCase().contains(q))
        .toList()
      ..sort((a, b) => a.part.name.compareTo(b.part.name));
    final start = ((page - 1) * pageSize).clamp(0, list.length);
    final end = (start + pageSize).clamp(0, list.length);
    return PagedResult(
        items: list.sublist(start, end),
        total: list.length,
        page: page,
        pageSize: pageSize);
  }

  /// Mock-only: checks every line first, then takes them all (one
  /// transaction, like the backend). Throws 409 `part_not_stocked` /
  /// `insufficient_stock`.
  List<UsedPart> take(List<PartUse> lines, String recordId) {
    for (final l in lines) {
      final s = _find(l.partId);
      if (s == null) {
        throw const ConflictFailure(
            'This part is not stocked at the device\'s hospital.',
            code: 'part_not_stocked');
      }
      if (s.quantityOnHand < l.quantity) {
        throw ConflictFailure(
            'Not enough ${s.part.name} in stock: ${s.quantityOnHand} '
            'available, ${l.quantity} requested.',
            code: 'insufficient_stock');
      }
    }
    return [
      for (final l in lines)
        () {
          final s = _find(l.partId)!;
          _set(s, s.quantityOnHand - l.quantity);
          return UsedPart(
              id: '$recordId-${l.partId}', part: s.part, quantity: l.quantity);
        }(),
    ];
  }

  /// Mock-only: a part-line correction. [extra] > 0 takes more from stock
  /// (409 `insufficient_stock`), < 0 gives it back.
  void adjust(String partId, int extra) {
    final s = _find(partId);
    if (s == null) return;
    if (extra > s.quantityOnHand) {
      throw ConflictFailure(
          'Not enough ${s.part.name} in stock: ${s.quantityOnHand} '
          'available, $extra more requested.',
          code: 'insufficient_stock');
    }
    _set(s, s.quantityOnHand - extra);
  }

  StockItem? _find(String partId) {
    for (final s in _stock) {
      if (s.part.id == partId) return s;
    }
    return null;
  }

  void _set(StockItem s, int qty) {
    final i = _stock.indexOf(s);
    _stock[i] = _item(s.id, s.part, qty, threshold: s.reorderThreshold);
  }
}
