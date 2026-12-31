"""Demo devices: four fictional devices with models and preventive schedules, so that scripts.demo.seed_contracts and
scripts.demo.seed_inventory have devices of their own. For demonstrations only.

    cd backend
    python -m scripts.demo.seed_devices --hospital NKH --admin admin@example.com                  # shows the plan
    python -m scripts.demo.seed_devices --hospital NKH --admin admin@example.com --apply --database <name>

- Everything goes through the services the API uses: same checks and audit rows; QR identifiers are generated.
- Safe to run again: a device code this organization already uses is left exactly as it is. Nothing is changed or deleted.
- Run it first. The other two use a hospital's first three devices by code, and these codes sort before DEMO-MON-*.
"""
import argparse
import sys
from datetime import date, timedelta

from sqlalchemy import func, select

from app.core.access import scope_for
from app.core.database import get_session_factory
from app.core.enums import Criticality
from app.core.roles import Role
from app.models import Department, Device, DeviceCategory, DeviceModel, Hospital, MaintenanceType, Manufacturer, User
from app.schemas.device import DeviceCreate
from app.schemas.maintenance import MaintenanceScheduleCreate
from app.services.catalog_service import CatalogService
from app.services.device_service import DeviceService
from app.services.maintenance_service import MaintenanceService
from scripts.demo.seed_contracts import Stop
from scripts.demo import protected_database

MANUFACTURER = "Demo MedTech (synthetic)"
# code, name, category, model, serial number, criticality, installed (days ago), warranty (days from today),
# preventive every (days), next due (days from today)
DEVICES = (
    ("DEMO-DEV-01", "جهاز تنفس صناعي تجريبي", "Demo Ventilator", "Demo Ventilator V20", "SYN-SN-0101", Criticality.CRITICAL, 700, 395, 90, 25),
    ("DEMO-DEV-02", "جهاز تخطيط قلب تجريبي", "Demo ECG Machine", "Demo ECG E12", "SYN-SN-0102", Criticality.HIGH, 500, 230, 90, 10),
    ("DEMO-DEV-03", "جهاز أشعة متنقل تجريبي", "Demo Mobile X-ray", "Demo X-ray R70", "SYN-SN-0103", Criticality.HIGH, 1200, -105, 180, 60),
    ("DEMO-DEV-04", "مضخة محاليل تجريبية", "Demo Infusion Pump", "Demo Pump P5", "SYN-SN-0104", Criticality.MEDIUM, 300, 430, 180, -3),
)


class DeviceSeed:
    def __init__(self, db, admin: User, hospital: Hospital, apply: bool, say=print):
        self.db, self.admin, self.scope, self.hospital, self.apply, self.say = db, admin, scope_for(admin), hospital, apply, say
        self.today: date = db.scalar(select(func.current_date()))
        self.new = {"devices": 0, "schedules": 0}

    def run(self) -> dict:
        department = self.db.scalar(select(Department).where(Department.hospital_id == self.hospital.id).order_by(Department.name).limit(1))
        if department is None:
            raise Stop("The hospital has no department.")
        kind = self.db.scalar(select(MaintenanceType).where(func.lower(MaintenanceType.name) == "preventive"))
        if kind is None:
            raise Stop("The maintenance type 'preventive' does not exist.")
        for row in DEVICES:
            self._device(row, department.id, kind.id)
        return self.new

    def _named(self, cls, name: str):
        return (self.db.scalar(select(cls).where(func.lower(cls.name) == name.lower()))
                or CatalogService(self.db).create_simple(cls, name, actor=self.admin))

    def _device(self, row, department_id, type_id) -> None:
        code, name, category, model_name, serial, criticality, installed, warranty, every, due = row
        # Archived devices count too: their codes stay taken.
        if self.db.scalar(select(Device.id).where(Device.organization_id == self.hospital.organization_id, Device.device_code == code)):
            return
        self.new["devices"] += 1
        self.new["schedules"] += 1
        self.say(f"{'create' if self.apply else 'would create'}: {code} {name}, preventive every {every} days, "
                 f"next {self.today + timedelta(days=due)}")
        if not self.apply:
            return
        maker, kind = self._named(Manufacturer, MANUFACTURER), self._named(DeviceCategory, category)
        model = self.db.scalar(select(DeviceModel).where(DeviceModel.manufacturer_id == maker.id, DeviceModel.name == model_name))
        model = model or CatalogService(self.db).create_model(maker.id, kind.id, model_name, actor=self.admin)
        device = DeviceService(self.db).create(self.scope, DeviceCreate(
            hospital_id=self.hospital.id, department_id=department_id, device_model_id=model.id, device_code=code, name=name,
            serial_number=serial, criticality=criticality, installation_date=self.today - timedelta(days=installed),
            warranty_expiry=self.today + timedelta(days=warranty)))
        MaintenanceService(self.db).create_schedule(self.scope, MaintenanceScheduleCreate(
            device_id=device.id, maintenance_type_id=type_id, frequency_days=every, next_due_date=self.today + timedelta(days=due)))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Adds four demo devices with preventive schedules. Deletes nothing.")
    p.add_argument("--hospital", required=True, help="code of the hospital that gets the devices")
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
            new = DeviceSeed(db, admin, hospital, args.apply).run()
        except Stop as reason:
            print(f"Stopped, nothing was written: {reason}", file=sys.stderr)
            return 1
        print(f"database {name}: " + ", ".join(f"{n} {k}" for k, n in new.items()) + (" created" if args.apply else " to create (nothing written)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
