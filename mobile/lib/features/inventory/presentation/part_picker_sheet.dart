import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/widgets/paged_list_view.dart';
import '../../maintenance/domain/maintenance.dart';
import '../domain/inventory.dart';
import '../../../core/theme/app_tokens.dart';
import '../../../l10n/l10n.dart';

/// A part picked from stock, with the quantity used.
class PickedPart {
  const PickedPart({required this.stock, required this.quantity});
  final StockItem stock;
  final int quantity;
  PartRef get part => stock.part;
}

/// Bottom sheet: search the stock of [hospitalId] (the DEVICE's hospital)
/// and pick a part and a quantity. Returns null when dismissed.
Future<PickedPart?> showPartPicker(BuildContext context, {String? hospitalId}) {
  return showModalBottomSheet<PickedPart>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (_) => _PartPicker(hospitalId: hospitalId),
  );
}

class _PartPicker extends StatefulWidget {
  const _PartPicker({this.hospitalId});
  final String? hospitalId;

  @override
  State<_PartPicker> createState() => _PartPickerState();
}

class _PartPickerState extends State<_PartPicker> {
  String _query = '';
  final _listKey = GlobalKey<PagedListViewState<StockItem>>();

  Future<void> _pick(StockItem s) async {
    final ctrl = TextEditingController(text: '1');
    final qty = await showDialog<int>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(s.part.name),
        content: TextField(
          controller: ctrl,
          autofocus: true,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: context.l10n.quantityUnit(s.part.unit),
            helperText: context.l10n.inStock('${s.quantityOnHand}'),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(c).pop(),
            child: Text(context.l10n.back),
          ),
          FilledButton(
            onPressed: () {
              final n = int.tryParse(ctrl.text.trim());
              if (n != null && n >= 1 && n <= 100000) Navigator.of(c).pop(n);
            },
            child: Text(context.l10n.add),
          ),
        ],
      ),
    );
    ctrl.dispose();
    if (qty != null && mounted) {
      Navigator.of(context).pop(PickedPart(stock: s, quantity: qty));
    }
  }

  @override
  Widget build(BuildContext context) {
    final repo = context.read<InventoryRepository>();
    return SizedBox(
      height: MediaQuery.sizeOf(context).height * 0.8,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(
              AppSpacing.lg,
              AppSpacing.lg,
              AppSpacing.lg,
              AppSpacing.sm,
            ),
            child: TextField(
              decoration: InputDecoration(
                hintText: context.l10n.searchParts,
                prefixIcon: Icon(Icons.search),
              ),
              textInputAction: TextInputAction.search,
              onSubmitted: (v) {
                setState(() => _query = v.trim());
                _listKey.currentState?.reload();
              },
            ),
          ),
          Expanded(
            child: PagedListView<StockItem>(
              key: _listKey,
              load: (page, size) => repo.searchStock(
                hospitalId: widget.hospitalId,
                query: _query,
                page: page,
                pageSize: size,
              ),
              emptyIcon: Icons.inventory_2_outlined,
              emptyMessage: context.l10n.noParts,
              itemBuilder: (context, s) => ListTile(
                leading: const Icon(Icons.inventory_2_outlined),
                title: Text(s.part.name),
                subtitle: Text(
                  context.l10n.partStockLine(
                        s.part.partNumber,
                        '${s.quantityOnHand}',
                        s.part.unit,
                      ) +
                      (s.isLowStock ? context.l10n.lowStock : ''),
                ),
                enabled: s.quantityOnHand > 0,
                onTap: () => _pick(s),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
