"""Demo data for the spare parts inventory: 20 fictional parts with drawn photos, limits, prices, receipts, use in
maintenance, a loss, a stock count and (when there is a second hospital) a transfer. For demonstrations only.

    cd backend
    python -m scripts.demo.seed_inventory --hospital NKH --admin admin@example.com                  # shows the plan
    python -m scripts.demo.seed_inventory --hospital NKH --admin admin@example.com --apply --database <name>

- Everything goes through the services the API uses: same checks, average cost, ledger rows and audit rows.
- Safe to run again: a part this hospital already stocks is left exactly as it is, with its stock and prices.
  Nothing is deleted and existing parts, stock and devices are not changed.
- Two suppliers are added when their (fictional) names do not exist: the companies of scripts.demo.seed_contracts.
- Among the parts there are low ones, empty ones and one without a price.
- `--apply` needs the name of the connected database, so it cannot run on another one by mistake.
"""
import argparse
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.core.access import scope_for
from app.core.database import get_session_factory
from app.core.roles import Role
from app.models import Device, Hospital, MaintenanceCompany, MaintenanceType, Part, PartInventory, User
from app.schemas.company import CompanyCreate
from app.schemas.maintenance import MaintenanceRecordCreate
from app.schemas.part import (
    AdjustmentKind, CountCreate, CountEntry, InventoryAdjustment, InventoryCreate, InventoryUpdate, PartCreate, PartUse, ReceiptCreate,
    TransferCreate,
)
from app.services.company_service import CompanyService
from app.services.inventory_service import InventoryService
from app.services.maintenance_service import MaintenanceService
from app.services.part_photo_service import PartPhotoService
from app.services.stock_count_service import StockCountService
from scripts.demo.drawings import part_photo
from scripts.demo.seed_contracts import COMPANIES, Stop
from scripts.demo import protected_database

GREEN, BLUE, PURPLE = "#0f766e", "#1d4ed8", "#6d28d9"
# number, Arabic name, English name, category, unit, photo colour (None = no photo), minimum, target, target price,
# shelf, receipts (days ago, quantity, unit price), used (device index, quantity)
PARTS = (
    ("BAT-12V", "بطارية احتياطية 12 فولت", "Backup battery 12 V", "battery", "piece", GREEN, 4, 12, "850.00", "A1", ((150, 6, "780.00"), (40, 6, "900.00")), ((0, 2),)),
    ("BAT-LI", "بطارية ليثيوم لجهاز المراقبة", "Monitor lithium battery", "battery", "piece", BLUE, 3, 8, "1400.00", "A1", ((95, 5, "1350.00"),), ((1, 2),)),
    ("CBL-ECG", "كابل تخطيط قلب بخمسة أطراف", "ECG cable, 5 leads", "cable", "piece", GREEN, 3, 10, "650.00", "A2", ((120, 8, "600.00"), (20, 4, "690.00")), ((0, 1), (1, 1))),
    ("CBL-PWR", "كابل طاقة طبي", "Medical power cord", "cable", "piece", PURPLE, 5, 15, "120.00", "A2", ((80, 12, "110.00"),), ((2, 2),)),
    ("SEN-O2", "حساس أكسجين", "Oxygen sensor", "sensor", "piece", GREEN, 4, 10, "2100.00", "A3", ((140, 4, "1950.00"), (35, 3, "2250.00")), ((0, 3), (0, 1))),
    ("SEN-SPO2", "حساس تشبع الأكسجين للإصبع", "SpO2 finger sensor", "sensor", "piece", BLUE, 5, 20, "480.00", "A3", ((60, 15, "450.00"),), ((1, 3),)),
    ("SEN-TMP", "حساس حرارة الجلد", "Skin temperature sensor", "sensor", "piece", None, 3, 8, "320.00", "A3", ((70, 3, "300.00"),), ((1, 3),)),
    ("FLT-HEPA", "فلتر هواء عالي الكفاءة", "HEPA air filter", "filter", "piece", GREEN, 6, 24, "260.00", "B1", ((110, 12, "240.00"), (15, 12, "275.00")), ((0, 4), (2, 2))),
    ("FLT-DUST", "فلتر أتربة للمروحة", "Fan dust filter", "filter", "box", PURPLE, 2, 6, "95.00", "B1", ((50, 6, "90.00"),), ((2, 1),)),
    ("TUB-SIL", "خرطوم سيليكون طبي", "Medical silicone tubing", "tubing", "metre", GREEN, 10, 50, "45.00", "B2", ((130, 40, "42.50"), (25, 20, "48.00")), ((0, 12),)),
    ("TUB-NIBP", "خرطوم قياس ضغط الدم", "NIBP hose", "tubing", "piece", BLUE, 2, 6, "390.00", "B2", ((90, 2, "370.00"),), ((1, 2),)),
    ("PSU-24V", "وحدة تغذية 24 فولت", "Power supply 24 V", "power", "piece", GREEN, 2, 4, "3200.00", "C1", ((100, 3, "3100.00"), (10, 1, "3650.00")), ((2, 1),)),
    ("PCB-MAIN", "لوحة تحكم رئيسية", "Main control board", "electronic", "piece", GREEN, 1, 2, "9800.00", "C1", ((160, 2, "9500.00"),), ((0, 1),)),
    ("PCB-DRV", "لوحة تشغيل المحرك", "Motor driver board", "electronic", "piece", BLUE, 1, 3, None, "C1", ((85, 2, "4150.00"),), ()),
    ("DSP-LCD", "شاشة عرض 12 بوصة", "LCD display, 12 inch", "display", "piece", GREEN, 1, 2, "5600.00", "C2", ((75, 2, "5400.00"),), ((1, 1),)),
    ("FAN-80", "مروحة تبريد 80 مم", "Cooling fan, 80 mm", "mechanical", "piece", GREEN, 3, 10, "180.00", "C2", ((65, 8, "165.00"),), ((2, 1),)),
    ("VLV-CHK", "صمام عدم رجوع", "Check valve", "mechanical", "piece", PURPLE, 4, 12, "210.00", "C3", ((55, 4, "205.00"),), ((0, 4),)),
    ("GEL-US", "جل توصيل", "Coupling gel", "consumable", "box", GREEN, 3, 12, "75.00", "D1", ((30, 12, "70.00"),), ()),
    ("ELC-PAD", "لاصقات أقطاب كهربائية", "Electrode pads", "consumable", "box", None, 5, 20, "140.00", "D1", ((45, 6, "135.00"),), ((1, 2),)),
    ("KIT-SEAL", "طقم حلقات إحكام", "Seal ring kit", "other", "box", None, 2, 5, None, "D2", (), ()),   # stock without a price
)
UNPRICED = "KIT-SEAL"


class InventorySeed:
    def __init__(self, db, admin: User, hospital: Hospital, apply: bool, say=print):
        self.db, self.admin, self.scope, self.hospital, self.apply, self.say = db, admin, scope_for(admin), hospital, apply, say
        self.stock = InventoryService(db)
        self.today: date = self.stock.today()
        self.new = {"parts": 0, "stock rows": 0, "receipts": 0, "uses": 0}

    def run(self) -> dict:
        devices = list(self.db.scalars(select(Device).where(Device.hospital_id == self.hospital.id, Device.deleted_at.is_(None))
                                       .order_by(Device.device_code).limit(3)).unique())
        if len(devices) < 3:
            raise Stop("The hospital needs at least three active devices.")
        kind = self.db.scalar(select(MaintenanceType).where(func.lower(MaintenanceType.name) == "corrective"))
        if kind is None:
            raise Stop("The maintenance type 'corrective' does not exist.")
        suppliers = [self._supplier(key) for key in ("horizon", "pulse")]
        rows = {spec[0]: self._part(spec, devices, kind.id, suppliers) for spec in PARTS}
        self._extras(rows)
        return self.new

    def _supplier(self, key: str):
        found = self.db.scalar(select(MaintenanceCompany).where(MaintenanceCompany.organization_id == self.scope.organization_id,
                                                                MaintenanceCompany.name_ar == COMPANIES[key]["name_ar"]))
        if found is None and self.apply:
            found = CompanyService(self.db).create(self.scope, CompanyCreate(**COMPANIES[key]))
        return found.id if found else None

    def _part(self, spec, devices, type_id, suppliers):
        """The stock row when it was made in this run, else None."""
        code, name, name_en, category, unit, colour, minimum, target, price, shelf, receipts, uses = spec
        number = f"DEMO-{code}"
        part = self.db.scalar(select(Part).where(Part.part_number == number))
        if part is not None and self.db.scalar(select(PartInventory.id).where(PartInventory.hospital_id == self.hospital.id,
                                                                              PartInventory.part_id == part.id)):
            return None
        self.new["parts"] += part is None
        self.new["stock rows"] += 1
        self.new["receipts"] += len(receipts)
        self.new["uses"] += len(uses)
        self.say(f"{'create' if self.apply else 'would create'}: {number} {name_en}")
        if not self.apply:
            return None
        if part is None:
            device = devices[uses[0][0]] if uses else devices[0]
            part = self.stock.create_part(self.scope, PartCreate(
                name=name, name_en=name_en, part_number=number, unit=unit, category=category, manufacturer_id=device.model.manufacturer_id,
                device_model_ids=sorted({devices[i].device_model_id for i, _ in uses}), description="قطعة تجريبية للعرض فقط"))
            if colour:
                PartPhotoService(self.db).add(self.scope, part.id, part_photo(category, colour))
        inv = self.stock.create_inventory(self.scope, InventoryCreate(
            part_id=part.id, hospital_id=self.hospital.id, quantity_on_hand=6 if code == UNPRICED else 0, target_quantity=target,
            target_price=Decimal(price) if price else None, store="المخزن الرئيسي", shelf=shelf, bin=f"{shelf}-{len(code)}",
            reason="رصيد تجريبي بدون فاتورة" if code == UNPRICED else None))
        for i, (ago, quantity, unit_price) in enumerate(receipts):
            inv, _, _ = self.stock.receive(self.scope, inv.id, ReceiptCreate(
                quantity=quantity, unit_price=Decimal(unit_price), supplier_id=suppliers[i % 2], received_on=self.today - timedelta(days=ago),
                invoice_number=f"DEMO-{code}-{i + 1}"))
        for i, (device, quantity) in enumerate(uses):
            MaintenanceService(self.db).create_record(self.scope, MaintenanceRecordCreate(
                device_id=devices[device].id, maintenance_type_id=type_id, description=f"إصلاح تجريبي: استبدال {name}.",
                performed_at=datetime.combine(self.today - timedelta(days=2 + 3 * i), time(8 + device), timezone.utc),
                parts=[PartUse(part_id=part.id, quantity=quantity)]))
        # the minimum comes last: the engineers get one message per part that ends up low, not one per step
        return self.stock.update_inventory(self.scope, inv.id, InventoryUpdate(reorder_threshold=minimum))

    def _extras(self, rows: dict) -> None:
        """A loss, an approved count and a transfer, only for rows made in this run."""
        if not self.apply:
            return
        lost, counted, sent = rows.get("FLT-DUST"), [rows.get(k) for k in ("CBL-PWR", "FAN-80", "GEL-US")], rows.get("SEN-SPO2")
        if lost is not None:
            self.stock.adjust(self.scope, lost.id, InventoryAdjustment(kind=AdjustmentKind.LOSS, quantity_change=-1, reason="عبوة تالفة"))
        if all(counted):
            lines = [CountEntry(inventory_id=r.id, counted_quantity=r.quantity_on_hand + d) for r, d in zip(counted, (-1, 0, 1))]
            service = StockCountService(self.db)
            service.approve(self.scope, service.create(self.scope, CountCreate(hospital_id=self.hospital.id, note="جرد تجريبي", lines=lines)).id)
        other = self.db.scalar(select(Hospital).where(Hospital.organization_id == self.scope.organization_id, Hospital.is_active.is_(True),
                                                      Hospital.id != self.hospital.id).order_by(Hospital.code))
        if sent is not None and other is not None:
            self.stock.transfer(self.scope, TransferCreate(inventory_id=sent.id, to_hospital_id=other.id, quantity=4, reason="تحويل تجريبي"))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Adds demo spare parts with stock, prices and movements. Deletes nothing.")
    p.add_argument("--hospital", required=True, help="code of the hospital that gets the stock")
    p.add_argument("--admin", required=True, help="email of an active administrator of the same organization: the author in the audit log")
    p.add_argument("--apply", action="store_true", help="write; without it only the plan is shown")
    p.add_argument("--database", help="name of the connected database, required with --apply")
    args = p.parse_args(argv)
    if refused := protected_database():
        print(f"Stopped: '{refused}' is a protected demo database.", file=sys.stderr)
        return 2
    with get_session_factory()() as db:
        name = db.scalar(select(func.current_database()))
        if args.apply and args.database != name:
            print(f"Stopped: connected to database '{name}'. Repeat with --database {name} if that is the one you mean.", file=sys.stderr)
            return 2
        admin = db.scalar(select(User).where(func.lower(User.email) == args.admin.strip().lower(), User.is_active.is_(True)))
        if admin is None or admin.role.name != Role.ADMIN.value:
            print("Stopped: no active administrator with this email.", file=sys.stderr)
            return 2
        hospital = db.scalar(select(Hospital).where(Hospital.code == args.hospital, Hospital.organization_id == admin.organization_id))
        if hospital is None:
            print("Stopped: no hospital with this code in the administrator's organization.", file=sys.stderr)
            return 2
        try:
            new = InventorySeed(db, admin, hospital, args.apply).run()
        except Stop as reason:
            print(f"Stopped, nothing was written: {reason}", file=sys.stderr)
            return 1
        print(f"database {name}: " + ", ".join(f"{n} {k}" for k, n in new.items()) + (" created" if args.apply else " to create (nothing written)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
