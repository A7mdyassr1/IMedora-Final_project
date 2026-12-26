"""Money arithmetic of the stock. Decimal only; a missing price stays None and is never treated as zero.

The average cost of a part at a hospital changes only when priced units come in:

    new average = (on hand x average + received x price) / (on hand + received)

Taking units out leaves the average as it is. A unit cost is kept with 4 decimals, an amount of money with 2.
"""
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional, Tuple

COST = Decimal("0.0001")
MONEY = Decimal("0.01")


def blend(on_hand: int, average: Optional[Decimal], received: int, price: Decimal) -> Decimal:
    """The average after `received` units at `price`. The caller makes sure that stock on hand has a price."""
    if on_hand == 0 or average is None:
        return Decimal(price).quantize(COST, ROUND_HALF_UP)
    return ((on_hand * average + received * price) / (on_hand + received)).quantize(COST, ROUND_HALF_UP)


def amount(quantity: int, unit_cost: Optional[Decimal]) -> Optional[Decimal]:
    return None if unit_cost is None else (quantity * unit_cost).quantize(MONEY, ROUND_HALF_UP)


def total(lines: Iterable[Tuple[int, Optional[Decimal]]]) -> Tuple[Decimal, int]:
    """(sum of the priced lines, number of lines without a price)."""
    amounts = [amount(q, c) for q, c in lines]
    return sum((a for a in amounts if a is not None), Decimal("0.00")), sum(a is None for a in amounts)
