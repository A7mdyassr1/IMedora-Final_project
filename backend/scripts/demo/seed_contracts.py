"""Demo data for maintenance contracts: three fictional companies with drawn logos, one contract in every status,
company visits. For demonstrations only.

    cd backend
    python -m scripts.demo.seed_contracts --hospital NKH --admin admin@example.com                  # shows the plan
    python -m scripts.demo.seed_contracts --hospital NKH --admin admin@example.com --apply --database <name>

- Everything goes through the services the API uses: same checks, audit rows and stored protocols.
- Safe to run again: what exists (company by Arabic name, contract by number, visit by contract, device and day) is
  left exactly as it is, also when someone edited it. Nothing is changed or deleted.
- It uses the hospital's existing devices and creates no device, user or hospital.
- `--apply` needs the name of the connected database, so it cannot run on another one by mistake.
- Signing needs the hospital's address. If it is empty the script stops before writing; `--fill-address` writes a
  clearly made-up one, only into an empty field.
"""
import argparse
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.core.access import scope_for
from app.core.contract_status import contract_status
from app.core.database import get_session_factory
from app.core.enums import ContractType
from app.core.roles import Role
from app.models import Device, Hospital, MaintenanceCompany, MaintenanceContract, MaintenanceRecord, MaintenanceType, User
from app.schemas.company import CompanyCreate
from app.schemas.contract import AmendmentCreate, ContractCreate, ContractSign
from app.schemas.maintenance import MaintenanceRecordCreate
from app.services.audit_service import AuditService, snapshot
from app.services.company_service import CompanyService
from app.services.contract_service import ContractService
from app.services.logo_service import LogoService
from app.services.maintenance_service import MaintenanceService
from scripts.demo.drawings import company_logo
from scripts.demo import protected_database

ADDRESS = "1 شارع البيانات التجريبية"
COMPANIES = {
    "horizon": dict(name_ar="شركة أفق التجريبية لصيانة الأجهزة", name_en="Horizon Demo Biomedical Services", contact_person="ياسر كمال",
                    address="10 شارع المثال، المدينة التجريبية", phone="000-1000-001", email="service@horizon.example",
                    commercial_register="DEMO-1001", tax_number="DEMO-T-1001", specialities="أجهزة العناية المركزة والتنفس الصناعي"),
    "pulse": dict(name_ar="شركة نبض التجريبية للأنظمة الطبية", name_en="Pulse Demo Medical Systems", contact_person="Nadia Sample",
                  address="22 Example Road, Demo City", phone="000-1000-002", email="support@pulse.example",
                  commercial_register="DEMO-1002", tax_number="DEMO-T-1002", specialities="أجهزة المراقبة والقلب"),
    "gauge": dict(name_ar="شركة مقياس التجريبية للمعايرة", name_en="Gauge Demo Calibration", contact_person="رنا فريد",
                  address="7 ميدان النموذج، المدينة التجريبية", phone="000-1000-003", email="hello@gauge.example",
                  commercial_register="DEMO-1003", tax_number="DEMO-T-1003", specialities="المعايرة واختبارات السلامة الكهربائية"),
}
# number, company, title, type, start and end in days from today, devices (first, count), value, visits a year, days of visits
CONTRACTS = (
    ("active", "horizon", "صيانة شاملة لأجهزة العناية", ContractType.FULL_SERVICE, -200, 165, (0, 3), "180000.00", 4, (-190, -100, -12)),
    ("ending", "pulse", "صيانة وقائية لأجهزة المراقبة", ContractType.PREVENTIVE_ONLY, -345, 20, (1, 2), "64000.00", 4, (-330, -240, -150, -60)),
    ("upcoming", "gauge", "معايرة سنوية للأجهزة", ContractType.LABOUR_ONLY, 30, 394, (0, 2), "42500.50", 2, ()),
    ("draft", "pulse", "تجديد عقد أجهزة المراقبة", ContractType.PREVENTIVE_ONLY, 21, 385, (1, 2), None, 4, ()),
    ("expired", "gauge", "ضمان ومعايرة العام السابق", ContractType.WARRANTY, -430, -66, (0, 2), "38000.00", 2, (-400, -220)),
    ("cancelled", "horizon", "صيانة أجهزة الأشعة", ContractType.FULL_SERVICE, -120, 245, (2, 1), "95000.00", 4, ()),
)
SIGNATURES = dict(first_party_name="د. سامي تجريبي", first_party_title="مدير المستشفى", second_party_title="المدير التنفيذي")


class Stop(Exception):
    pass


class Seed:
    def __init__(self, db, admin: User, hospital: Hospital, apply: bool, say=print):
        self.db, self.admin, self.scope, self.hospital, self.apply, self.say = db, admin, scope_for(admin), hospital, apply, say
        self.today: date = db.scalar(select(func.current_date()))
        self.new = {"companies": 0, "contracts": 0, "visits": 0}

    def number(self, key: str) -> str:
        return f"DEMO-{self.hospital.code}-{key.upper()}"

    def _new(self, kind: str, what: str) -> bool:
        self.new[kind] += 1
        self.say(f"{'create' if self.apply else 'would create'}: {what}")
        return self.apply

    def run(self, fill_address: bool = False) -> dict:
        devices = list(self.db.scalars(select(Device).where(Device.hospital_id == self.hospital.id, Device.deleted_at.is_(None))
                                       .order_by(Device.device_code).limit(3)).unique())
        if len(devices) < 3:
            raise Stop("The hospital needs at least three active devices.")
        prev = self.db.scalar(select(MaintenanceType).where(func.lower(MaintenanceType.name) == "preventive"))
        if prev is None:
            raise Stop("The maintenance type 'preventive' does not exist.")
        if not self.hospital.address:
            if not fill_address:
                raise Stop("The hospital has no address, which a signed contract needs. Add it in the settings, or use --fill-address.")
            self.say(f"{'fill' if self.apply else 'would fill'}: hospital address")
            if self.apply:
                before = snapshot(self.hospital)
                self.hospital.address = ADDRESS
                self.db.flush()
                AuditService(self.db).updated(self.admin.id, self.hospital, before)
                self.db.commit()
        companies = {key: self._company(key, fields) for key, fields in COMPANIES.items()}
        for row in CONTRACTS:
            self._contract(row, companies, devices, prev.id)
        return self.new

    def _company(self, key: str, fields: dict):
        found = self.db.scalar(select(MaintenanceCompany).where(MaintenanceCompany.organization_id == self.scope.organization_id,
                                                                MaintenanceCompany.name_ar == fields["name_ar"]))
        if found is None:
            if not self._new("companies", f"company {fields['name_en']}"):
                return None
            found = CompanyService(self.db).create(self.scope, CompanyCreate(**fields))
        elif self.db.scalar(select(func.count()).select_from(MaintenanceContract).where(MaintenanceContract.company_id == found.id)):
            return found            # in use: a logo someone removed stays removed
        if self.apply and found.logo_url is None:
            LogoService(self.db).upload(self.admin, found, company_logo(key))
        return found

    def _contract(self, row, companies: dict, devices: list, type_id) -> None:
        key, company, title, kind, start, end, (first, count), value, per_year, visits = row
        service, number = ContractService(self.db), self.number(key)
        covered = devices[first:first + count]
        c = self.db.scalar(select(MaintenanceContract).where(MaintenanceContract.hospital_id == self.hospital.id,
                                                             MaintenanceContract.contract_number == number))
        if c is None:
            if not self._new("contracts", f"contract {number} ({key}) with {len(covered)} devices"):
                for v in visits:
                    self._new("visits", f"visit {number} on {self.today + timedelta(days=v)}")
                return
            c = service.create(self.scope, ContractCreate(
                contract_number=number, title=title, hospital_id=self.hospital.id, company_id=companies[company].id, contract_type=kind,
                start_date=self.today + timedelta(days=start), end_date=self.today + timedelta(days=end), device_ids=[d.id for d in covered],
                value=Decimal(value) if value else None, payment_terms="أربع دفعات متساوية كل ثلاثة أشهر", preventive_visits_per_year=per_year,
                response_time_hours=4, repair_time_hours=48, penalties="خصم 1% من القيمة الشهرية عن كل يوم تأخير",
                exclusions="الأضرار الناتجة عن سوء الاستخدام", parts_included=kind is ContractType.FULL_SERVICE,
                notes="بيانات تجريبية للعرض فقط"))
            # Only a contract made in this run is signed: one that was found belongs to its users.
            if key != "draft":
                signed = self.today + timedelta(days=min(start - 10, 0))
                c = service.sign(self.scope, c.id, ContractSign(signed_date=signed, second_party_name=COMPANIES[company]["contact_person"], **SIGNATURES))
            if key == "active":
                service.amend(self.scope, c.id, AmendmentCreate(
                    signed_date=self.today - timedelta(days=90), description="تقليل زمن الاستجابة وتعديل القيمة بعد مراجعة نصف سنوية",
                    second_party_name=COMPANIES[company]["contact_person"], changes={"value": "196500.00", "response_time_hours": 3}, **SIGNATURES))
            if key == "cancelled":
                service.cancel(self.scope, c.id, "إلغاء تجريبي: نقل الأجهزة إلى عقد آخر")
        if visits:
            self._visits(c, covered, [self.today + timedelta(days=v) for v in visits] if self._fresh(c) else [], type_id, company)

    def _fresh(self, c: MaintenanceContract) -> bool:
        """Visits are added to a contract that has none (also when an earlier run stopped before them)."""
        return contract_status(c, self.today).value != "cancelled" and c.signed_date is not None and not self.db.scalar(
            select(func.count()).select_from(MaintenanceRecord).where(MaintenanceRecord.contract_id == c.id))

    def _visits(self, c: MaintenanceContract, covered: list, days: list, type_id, company: str) -> None:
        for day in days:
            if not c.start_date <= day <= c.end_date:
                continue
            if self._new("visits", f"visit {c.contract_number} on {day}"):
                for hour, device in enumerate(covered, 9):
                    MaintenanceService(self.db).create_record(self.scope, MaintenanceRecordCreate(
                        device_id=device.id, maintenance_type_id=type_id, contract_id=c.id,
                        external_technician=f"فني {COMPANIES[company]['contact_person']}",
                        description="زيارة وقائية تجريبية: تنظيف وفحص الكابلات واختبار الإنذارات.",
                        performed_at=datetime.combine(day, time(hour), timezone.utc)))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Adds demo companies, contracts and visits. Deletes nothing.")
    p.add_argument("--hospital", required=True, help="code of the hospital that gets the contracts")
    p.add_argument("--admin", required=True, help="email of an active administrator of the same organization: the author in the audit log")
    p.add_argument("--apply", action="store_true", help="write; without it only the plan is shown")
    p.add_argument("--database", help="name of the connected database, required with --apply")
    p.add_argument("--fill-address", action="store_true", help="write a made-up address if the hospital has none")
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
            new = Seed(db, admin, hospital, args.apply).run(args.fill_address)
        except Stop as reason:
            print(f"Stopped, nothing was written: {reason}", file=sys.stderr)
            return 1
        print(f"database {name}: " + ", ".join(f"{n} {k}" for k, n in new.items()) + (" created" if args.apply else " to create (nothing written)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
