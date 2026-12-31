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

/// Asks for a quantity (1 to 100000). Returns null when dismissed.
Future<int?> showQuantityDialog(
  BuildContext context, {
  required String title,
  required String actionLabel,
  required InputDecoration decoration,
  int initial = 1,
}) => showDialog<int>(
  context: context,
  builder: (_) => _QuantityDialog(
    title: title,
    actionLabel: actionLabel,
    decoration: decoration,
    initial: initial,
  ),
);

/// Owns its text controller: the field is still on screen while the dialog
/// closes, so only this state's dispose (after the closing animation) may
/// dispose the controller, never the code that awaits the dialog.
class _QuantityDialog extends StatefulWidget {
  const _QuantityDialog({
    required this.title,
    required this.actionLabel,
    required this.decoration,
    required this.initial,
  });
  final String title;
  final String actionLabel;
  final InputDecoration decoration;
  final int initial;

  @override
  State<_QuantityDialog> createState() => _QuantityDialogState();
}

class _QuantityDialogState extends State<_QuantityDialog> {
  late final _quantity = TextEditingController(text: '${widget.initial}');

  @override
  void dispose() {
    _quantity.dispose();
    super.dispose();
  }

  void _submit() {
    final n = int.tryParse(_quantity.text.trim());
    if (n != null && n >= 1 && n <= 100000) Navigator.of(context).pop(n);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: TextField(
      controller: _quantity,
      autofocus: true,
      keyboardType: TextInputType.number,
      decoration: widget.decoration,
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.of(context).pop(),
        child: Text(context.l10n.back),
      ),
      FilledButton(onPressed: _submit, child: Text(widget.actionLabel)),
    ],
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
    final qty = await showQuantityDialog(
      context,
      title: s.part.name,
      actionLabel: context.l10n.add,
      decoration: InputDecoration(
        labelText: context.l10n.quantityUnit(s.part.unit),
        helperText: context.l10n.inStock('${s.quantityOnHand}'),
      ),
    );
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
