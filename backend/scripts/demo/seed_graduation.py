"""The graduation demonstration dataset: one coherent hospital history in an EMPTY hospital. For demonstrations only.

    cd backend
    python -m scripts.demo.seed_graduation --hospital NKH --admin admin@example.com                       # shows the plan
    python -m scripts.demo.seed_graduation --hospital NKH --admin admin@example.com --apply --database <name>

Adds 5 accounts beside the administrator (engineer, two technicians, two nurses), 6 departments, 10 locations, 14 devices,
12 preventive schedules, 14 tickets in every status, 28 maintenance records (14 preventive, 8 on tickets, 6 company
visits), 5 contracts, 12 spare parts with stock, 10 risk assessments and 14 QA records.

- Everything goes through the services the API uses, each step as the person who would do it: same rules, stock ledger,
  notifications and audit rows. Nothing existing is changed, except that an empty hospital address is filled in.
- All or nothing: one transaction, checked by scripts.demo.validate_graduation before it is committed.
- Only for a hospital without departments, devices, tickets or parts. A second run therefore stops and writes nothing.
- The history is synthetic: rows get their creation time from the story's clock WHEN THEY ARE INSERTED (no audit row is
  ever updated). `updated_at` shows when the seed really ran.
- The five accounts share one password, from IMEDORA_DEMO_PASSWORD or typed in. It is never printed.
"""
import argparse
import getpass
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from pydantic import ValidationError
from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql import ClauseElement

from app.core.access import scope_for
from app.core.database import get_engine
from app.core.enums import ContractType, Criticality, DeviceStatus, QARecordType, QAStatus, RiskLevel, TicketPriority, TicketStatus
from app.core.exceptions import AppError
from app.core.roles import Role
from app.models import Attachment, DeviceCategory, DeviceModel, Hospital, MaintenanceCompany, MaintenanceType, Manufacturer, Part, User
from app.schemas.company import CompanyCreate
from app.schemas.contract import ContractCreate, ContractSign
from app.schemas.device import DeviceCreate, DeviceUpdate
from app.schemas.maintenance import MaintenanceRecordCreate, MaintenanceScheduleCreate
from app.schemas.part import InventoryCreate, PartCreate, PartUse
from app.schemas.qa import QARecordCreate
from app.schemas.risk import RiskAssessmentCreate
from app.schemas.structure import DepartmentCreate, HospitalUpdate, LocationCreate
from app.schemas.ticket import TicketCreate
from app.schemas.user import UserCreate
from app.services.catalog_service import CatalogService
from app.services.company_service import CompanyService
from app.services.contract_service import ContractService
from app.services.device_service import DeviceService
from app.services.inventory_service import InventoryService
from app.services.maintenance_service import MaintenanceService
from app.services.qa_service import QAService
from app.services.risk_service import RiskService
from app.services.structure_service import StructureService
from app.services.ticket_service import TicketService
from app.services.user_service import UserService
from app.storage import get_storage
from app.utils.problem_category import ProblemCategory as P
from scripts.demo import refusal
from scripts.demo.seed_contracts import ADDRESS, COMPANIES, SIGNATURES, Stop
from scripts.demo.validate_graduation import COUNTS, check

START = 450  # days ago: when the story begins
MAKERS = ("Demo MedTech (synthetic)", "Nile Demo Instruments (synthetic)")
DEPARTMENTS = ("العناية المركزة", "الأشعة", "القلب", "العمليات", "التعقيم", "المعمل")
LOCATIONS = (("المبنى الرئيسي", "الأول", "غرفة 101"), ("المبنى الرئيسي", "الأول", "غرفة 102"), ("المبنى الرئيسي", "الأول", "غرفة 103"),
             ("المبنى الرئيسي", "الأرضي", "أشعة 1"), ("المبنى الرئيسي", "الأرضي", "أشعة 2"), ("المبنى الرئيسي", "الثاني", "غرفة 201"),
             ("المبنى الرئيسي", "الثالث", "عمليات 1"), ("المبنى الرئيسي", "الثالث", "عمليات 2"), ("المبنى الشرقي", "الأرضي", "التعقيم"),
             ("المبنى الشرقي", "الأول", "المعمل"))
# key, name, role, department
PEOPLE = (("engineer", "م. سارة عبد الله", Role.BIOMEDICAL_ENGINEER, None), ("technician1", "محمود علي", Role.TECHNICIAN, None),
          ("technician2", "يوسف إبراهيم", Role.TECHNICIAN, None), ("nurse1", "منى أحمد", Role.DEPARTMENT_USER, 0),
          ("nurse2", "هدى سمير", Role.DEPARTMENT_USER, 1))
C, S = Criticality, DeviceStatus
# name, category, model, maker, department, location, criticality, installed (days ago), warranty ends (days from today)
DEVICES = (
    ("جهاز تنفس صناعي", "دعم الحياة", "Demo Ventilator V20", 0, 0, 0, C.CRITICAL, 900, 195),
    ("جهاز تنفس صناعي", "دعم الحياة", "Demo Ventilator V20", 0, 0, 1, C.CRITICAL, 900, 195),
    ("جهاز مراقبة العلامات الحيوية", "مراقبة المرضى", "Demo Monitor M12", 0, 0, 0, C.HIGH, 720, 375),
    ("جهاز مراقبة العلامات الحيوية", "مراقبة المرضى", "Demo Monitor M12", 0, 0, 2, C.HIGH, 720, 375),
    ("مضخة محاليل", "دعم الحياة", "Demo Pump P5", 1, 0, 2, C.MEDIUM, 600, 130),
    ("جهاز أشعة سينية", "التصوير الطبي", "Demo X-ray R70", 1, 1, 3, C.HIGH, 1800, -340),
    ("جهاز أشعة متنقل", "التصوير الطبي", "Demo Mobile X-ray MR30", 1, 1, 4, C.HIGH, 1500, -40),
    ("جهاز موجات فوق صوتية", "التصوير الطبي", "Demo Ultrasound U8", 1, 1, 4, C.MEDIUM, 650, 80),
    ("جهاز تخطيط القلب", "أجهزة القلب", "Demo ECG E12", 0, 2, 5, C.HIGH, 800, 295),
    ("جهاز صدمات القلب", "أجهزة القلب", "Demo Defibrillator D4", 0, 2, 5, C.CRITICAL, 700, 395),
    ("جهاز تخدير", "دعم الحياة", "Demo Anesthesia A9", 0, 3, 6, C.CRITICAL, 1000, 95),
    ("وحدة كي جراحي", "أجهزة الجراحة", "Demo ESU S3", 1, 3, 7, C.HIGH, 950, 145),
    ("جهاز تعقيم بالبخار", "التعقيم", "Demo Sterilizer T6", 1, 4, 8, C.HIGH, 1300, 160),
    ("جهاز طرد مركزي", "أجهزة المعامل", "Demo Centrifuge C2", 1, 5, 9, C.LOW, 550, 180),
)
# device, every (days), preventive work done (days ago): the next date follows from the last one (one overdue, three due soon)
SCHEDULES = ((1, 90, (175, 85)), (2, 90, (60,)), (3, 90, (100,)), (4, 180, (40,)), (6, 180, (173,)), (7, 180, (120,)), (8, 365, (200,)),
             (9, 90, (30,)), (10, 90, (178, 88)), (11, 90, (45,)), (12, 180, (90,)), (13, 90, (20,)))
# name, English name, unit, category, opening stock, minimum, target, unit cost
PARTS = (
    ("بطارية جهاز تنفس", "Ventilator battery", "piece", "battery", 6, 2, 8, "1850"),
    ("حساس أكسجين", "Oxygen sensor", "piece", "sensor", 3, 2, 6, "2400"),
    ("فلتر هواء", "Air filter", "piece", "filter", 40, 10, 50, "95"),
    ("كابل تخطيط القلب", "ECG cable", "piece", "cable", 5, 2, 6, "780"),
    ("كابل قياس الأكسجين", "SpO2 cable", "piece", "cable", 4, 3, 8, "640"),
    ("وحدة إمداد الطاقة", "Power supply unit", "piece", "power", 3, 1, 3, "3200"),
    ("صمام زفير", "Exhalation valve", "piece", "mechanical", 0, 1, 4, None),
    ("شاشة عرض", "Display panel", "piece", "display", 2, 1, 3, "5400"),
    ("حشية باب جهاز التعقيم", "Sterilizer door gasket", "piece", "mechanical", 3, 1, 4, "1150"),
    ("مصهر", "Fuse", "piece", "electronic", 50, 10, 60, "12"),
    ("أقطاب تخطيط القلب", "ECG electrodes", "piece", "consumable", 200, 50, 250, "3"),
    ("طقم أنابيب مضخة", "Pump tubing set", "piece", "consumable", 30, 10, 40, "45"),
)
T, H = TicketStatus, TicketPriority
# device, reporter, technician, status, days ago, priority, category, description, work, parts (part, quantity)
TICKETS = (
    (1, "nurse1", "technician1", T.CLOSED, 75, H.CRITICAL, P.ALARM_PROBLEM, "إنذار بطارية متكرر أثناء تشغيل جهاز التنفس.", "تم استبدال البطارية واختبار التشغيل على البطارية لمدة 30 دقيقة.", ((1, 1),)),
    (9, "nurse2", "technician2", T.CLOSED, 52, H.MEDIUM, P.ABNORMAL_READING, "تشويش في إشارة تخطيط القلب مع أكثر من مريض.", "تم استبدال الكابل والأقطاب والتحقق من الإشارة بجهاز محاكاة.", ((4, 1), (11, 10))),
    (13, "nurse2", "technician1", T.CLOSED, 33, H.HIGH, P.PHYSICAL_DAMAGE, "تسرب بخار من باب جهاز التعقيم.", "تم استبدال حشية الباب وإجراء دورة اختبار كاملة بدون تسرب.", ((9, 1),)),
    (5, "nurse1", "technician2", T.CLOSED, 16, H.MEDIUM, P.POWER_ISSUE, "مضخة المحاليل لا تعمل عند توصيلها بالكهرباء.", "تم استبدال المصهر واختبار معدل التدفق.", ((10, 2),)),
    (3, "nurse1", "technician1", T.RESOLVED, 6, H.HIGH, P.ABNORMAL_READING, "قراءة تشبع الأكسجين غير مستقرة على جهاز المراقبة.", "تم استبدال كابل قياس الأكسجين ومقارنة القراءة بجهاز مرجعي.", ((5, 1),)),
    (12, "nurse2", "technician2", T.RESOLVED, 3, H.HIGH, P.DEVICE_NOT_WORKING, "وحدة الكي الجراحي لا تعطي خرجًا.", "تم استبدال وحدة إمداد الطاقة وقياس القدرة الخارجة.", ((6, 1),)),
    (2, "nurse1", "technician1", T.WAITING_FOR_PARTS, 5, H.CRITICAL, P.ALARM_PROBLEM, "إنذار ضغط الزفير مستمر على جهاز التنفس.", "التشخيص: تلف صمام الزفير. تم استبدال حساس الأكسجين، والصمام غير متوفر بالمخزون.", ((2, 1),)),
    (4, "nurse1", "technician2", T.IN_PROGRESS, 2, H.HIGH, P.DEVICE_NOT_WORKING, "شاشة جهاز المراقبة تنطفئ من وقت لآخر.", "التشخيص الأولي: فحص كابل الشاشة ومصدر الطاقة. العمل مستمر.", ()),
    (7, "nurse2", "technician1", T.IN_PROGRESS, 1.5, H.HIGH, P.POWER_ISSUE, "تعذّر تشغيل جهاز الأشعة المتنقل، إذ لا يستجيب عند الضغط على زر التشغيل.", None, ()),
    (6, "nurse2", "technician2", T.ASSIGNED, 1, H.MEDIUM, P.OTHER, "صوت غير معتاد عند تحريك ذراع جهاز الأشعة.", None, ()),
    (10, "nurse1", "technician1", T.ASSIGNED, 0.8, H.CRITICAL, P.ALARM_PROBLEM, "جهاز الصدمات يطلب فحصًا ذاتيًا عند كل تشغيل.", None, ()),
    (8, "nurse2", None, T.OPEN, 0.4, H.LOW, P.PHYSICAL_DAMAGE, "خدش في غلاف مجس الموجات فوق الصوتية.", None, ()),
    (14, "nurse2", None, T.OPEN, 0.1, H.MEDIUM, P.ALARM_PROBLEM, "إنذار عدم اتزان في جهاز الطرد المركزي.", None, ()),
    (11, "nurse2", None, T.CANCELLED, 20, H.LOW, P.OTHER, "بلاغ مكرر عن جهاز التخدير.", None, ()),
)
# key, company, title, type, start and end (days from today), devices, value, company visits (days ago, device)
CONTRACTS = (
    ("ACTIVE", "horizon", "صيانة شاملة لأجهزة دعم الحياة", ContractType.FULL_SERVICE, -200, 165, (1, 2, 11), "180000", ((150, 1), (65, 11))),
    ("ENDING", "pulse", "صيانة وقائية لأجهزة المراقبة", ContractType.PREVENTIVE_ONLY, -345, 20, (3, 4), "64000", ((240, 3), (130, 4))),
    ("EXPIRED", "gauge", "ضمان ومعايرة أجهزة الأشعة", ContractType.WARRANTY, -430, -66, (6, 7), "38000", ((300, 6), (180, 7))),
    ("UPCOMING", "gauge", "معايرة سنوية لأجهزة القلب", ContractType.LABOUR_ONLY, 30, 394, (9, 10), "42500", ()),
    ("DRAFT", "horizon", "عقد مقترح لأجهزة الأشعة", ContractType.FULL_SERVICE, 21, 385, (6, 7), None, ()),
)
L = RiskLevel
RISKS = ((1, L.HIGH, 70, "جهاز دعم حياة مع بديل متاح في القسم."), (2, L.CRITICAL, 4, "خارج الخدمة لحين توفر صمام الزفير."), (3, L.MEDIUM, 90, "تكرار مشكلة كابل القياس."),
         (4, L.HIGH, 1, "انقطاع الشاشة أثناء المراقبة."), (6, L.MEDIUM, 110, "جهاز قديم خارج الضمان."), (7, L.HIGH, 1, "تعذر التشغيل ولا يوجد ضمان."),
         (9, L.LOW, 45, "أداء مستقر بعد استبدال الكابل."), (10, L.HIGH, 80, "جهاز طوارئ يجب أن يكون جاهزًا دائمًا."), (11, L.HIGH, 60, "جهاز حرج في غرفة العمليات."),
         (13, L.MEDIUM, 30, "مراقبة حشية الباب بعد الاستبدال."))
Q, R = QARecordType, QAStatus
# device, type, result, days ago, next check (days from today), findings
CHECKS = (
    (1, Q.CALIBRATION, R.PASS, 74, 291, "حجم الهواء والضغط ضمن الحدود."), (2, Q.INSPECTION, R.FAIL, 4, 10, "ضغط الزفير خارج الحدود بسبب الصمام."),
    (3, Q.CALIBRATION, R.PASS, 100, 265, "قراءات الضغط والحرارة مطابقة للمرجع."), (4, Q.INSPECTION, R.PASS, 40, 140, "الفحص الظاهري والإنذارات سليمة."),
    (5, Q.CALIBRATION, R.PASS, 15, 350, "معدل التدفق ضمن الحد المسموح."), (6, Q.COMPLIANCE, R.PASS, 170, 12, "قياس التسرب الإشعاعي ضمن الحدود."),
    (7, Q.COMPLIANCE, R.PENDING, 1, None, "مؤجل لحين إصلاح الجهاز."), (8, Q.INSPECTION, R.PASS, 200, 165, "جودة الصورة مقبولة على عينة الاختبار."),
    (9, Q.CALIBRATION, R.PASS, 51, 314, "السعة والسرعة مطابقتان."), (10, Q.CALIBRATION, R.PASS, 372, -7, "الطاقة الخارجة ضمن الحدود. المعايرة التالية مستحقة."),
    (11, Q.CALIBRATION, R.PASS, 45, 320, "تركيز الغازات ضمن الحدود."), (12, Q.INSPECTION, R.PASS, 2, 180, "القدرة الخارجة سليمة بعد الإصلاح."),
    (13, Q.COMPLIANCE, R.PASS, 32, 58, "الاختبار البيولوجي سلبي."), (14, Q.INSPECTION, R.PASS, 150, 215, "سرعة الدوران مطابقة للشاشة."),
)
PREVENTIVE_WORK = "صيانة وقائية: تنظيف وفحص الكابلات واختبار الإنذارات والتحقق من الجاهزية."
VISIT_WORK = "زيارة الشركة: فحص شامل واختبار الأداء وتسليم تقرير الزيارة."


class StoryClock:
    """Gives rows their time while they are inserted, and replaces the database's own clock in the same flush."""

    def __init__(self, db: Session):
        self.db, self.now = db, datetime.now(timezone.utc)
        event.listen(db, "before_flush", self._stamp)

    def _stamp(self, session, *_):
        for obj in session.new:
            for name in ("created_at", "assigned_at"):
                if name in inspect(obj).mapper.column_attrs and getattr(obj, name) is None:
                    setattr(obj, name, self.now)
        for obj in (*session.new, *session.dirty):
            for attr in inspect(obj).mapper.column_attrs:
                if isinstance(value := obj.__dict__.get(attr.key), ClauseElement) and str(value) in ("now()", "clock_timestamp()"):
                    setattr(obj, attr.key, self.now)

    def close(self):
        event.remove(self.db, "before_flush", self._stamp)


class GraduationSeed:
    def __init__(self, db: Session, admin: User, hospital: Hospital, password: str, email_domain: str):
        self.db, self.admin, self.hospital = db, admin, hospital
        self.password, self.domain = password, email_domain
        self.real_now = datetime.now(timezone.utc)
        self.today: date = db.scalar(select(func.current_date()))
        self.scope = {"admin": scope_for(admin)}
        self.user_ids: dict = {}
        self.devices: list = []

    def ago(self, days: float, hours: float = 0) -> datetime:
        return self.real_now - timedelta(days=days) + timedelta(hours=hours)

    def morning(self, days_ago: int, hour: int = 9) -> datetime:
        return datetime.combine(self.today - timedelta(days=days_ago), time(hour), timezone.utc)

    def day(self, offset: int) -> date:
        return self.today + timedelta(days=offset)

    def run(self) -> None:
        self.clock = StoryClock(self.db)
        try:
            self.clock.now = self.ago(START)
            self._setup()
            self._stock()
            self._contracts()
            self._schedules()
            for row in TICKETS:
                self._ticket(*row)
            self._quality()
        finally:
            self.clock.close()

    # ---- parts of the story --------------------------------------------------------------------------------
    def _named(self, cls, name: str):
        return self.db.scalar(select(cls).where(func.lower(cls.name) == name.lower())) or CatalogService(self.db).create_simple(cls, name, actor=self.admin)

    def _setup(self) -> None:
        org, hid, structure = self.hospital.organization_id, self.hospital.id, StructureService(self.db)
        if not self.hospital.address:   # a signed contract needs it
            structure.update_hospital(org, hid, HospitalUpdate(address=ADDRESS), actor=self.admin)
        departments = [structure.create_department(org, DepartmentCreate(hospital_id=hid, name=n), actor=self.admin) for n in DEPARTMENTS]
        locations = [structure.create_location(org, LocationCreate(hospital_id=hid, building=b, floor=f, room=r), actor=self.admin) for b, f, r in LOCATIONS]
        for key, name, role, department in PEOPLE:
            user = UserService(self.db).create_user(org, UserCreate(
                email=f"{key}@{self.domain}", full_name=name, password=self.password, role=role, hospital_id=hid,
                department_id=None if department is None else departments[department].id), acting=self.admin)
            self.user_ids[key], self.scope[key] = user.id, scope_for(user)
        self.types = {n: self._type(n) for n in ("preventive", "corrective")}
        makers = [self._named(Manufacturer, n) for n in MAKERS]
        for number, (name, category, model, maker, department, location, criticality, installed, warranty) in enumerate(DEVICES, 1):
            found = self.db.scalar(select(DeviceModel).where(DeviceModel.manufacturer_id == makers[maker].id, DeviceModel.name == model))
            found = found or CatalogService(self.db).create_model(makers[maker].id, self._named(DeviceCategory, category).id, model, actor=self.admin)
            self.devices.append(DeviceService(self.db).create(self.scope["engineer"], DeviceCreate(
                hospital_id=hid, department_id=departments[department].id, location_id=locations[location].id, device_model_id=found.id,
                device_code=f"GRAD-DEV-{number:02}", name=name, serial_number=f"SYN-GRAD-{number:04}", criticality=criticality,
                installation_date=self.day(-installed), warranty_expiry=self.day(warranty))).id)

    def _type(self, name: str):
        return (self.db.scalar(select(MaintenanceType.id).where(func.lower(MaintenanceType.name) == name))
                or MaintenanceService(self.db).create_type(self.scope["admin"], name).id)

    def device(self, number: int):
        return self.devices[number - 1]

    def _stock(self) -> None:
        service, self.parts = InventoryService(self.db), []
        for number, (name, name_en, unit, category, quantity, minimum, target, cost) in enumerate(PARTS, 1):
            part = service.create_part(self.scope["engineer"], PartCreate(name=name, name_en=name_en, unit=unit, category=category,
                                                                          part_number=f"GRAD-{self.hospital.code}-P{number:02}"))
            service.create_inventory(self.scope["engineer"], InventoryCreate(
                part_id=part.id, hospital_id=self.hospital.id, quantity_on_hand=quantity, reorder_threshold=minimum, target_quantity=target,
                unit_cost=Decimal(cost) if cost else None, reason="رصيد افتتاحي للعرض"))
            self.parts.append(part.id)

    def _contracts(self) -> None:
        service, companies = ContractService(self.db), {}
        for key, company, title, kind, start, end, devices, value, visits in CONTRACTS:
            self.clock.now = self.ago(max(8 - start, 8))
            if company not in companies:
                fields = COMPANIES[company]
                companies[company] = self.db.scalar(select(MaintenanceCompany.id).where(
                    MaintenanceCompany.organization_id == self.hospital.organization_id, MaintenanceCompany.name_ar == fields["name_ar"])) or \
                    CompanyService(self.db).create(self.scope["admin"], CompanyCreate(**fields)).id
            c = service.create(self.scope["admin"], ContractCreate(
                contract_number=f"GRAD-{self.hospital.code}-{key}", title=title, hospital_id=self.hospital.id, company_id=companies[company],
                contract_type=kind, start_date=self.day(start), end_date=self.day(end), device_ids=[self.device(n) for n in devices],
                value=Decimal(value) if value else None, payment_terms="أربع دفعات متساوية كل ثلاثة أشهر", preventive_visits_per_year=4,
                response_time_hours=4, repair_time_hours=48, penalties="خصم 1% من القيمة الشهرية عن كل يوم تأخير",
                exclusions="الأضرار الناتجة عن سوء الاستخدام", parts_included=kind is ContractType.FULL_SERVICE, notes="بيانات تجريبية للعرض فقط"))
            if key != "DRAFT":
                person = COMPANIES[company]["contact_person"]
                service.sign(self.scope["admin"], c.id, ContractSign(signed_date=self.clock.now.date(), second_party_name=person, **SIGNATURES))
            for days, number in visits:
                self._record("engineer", self.morning(days, 10), self.device(number), "preventive", VISIT_WORK, contract_id=c.id,
                             external_technician=f"فني {COMPANIES[company]['contact_person']}")

    def _record(self, who: str, when: datetime, device_id, kind: str, description: str, **more) -> None:
        self.clock.now = when
        MaintenanceService(self.db).create_record(self.scope[who], MaintenanceRecordCreate(
            device_id=device_id, maintenance_type_id=self.types[kind], description=description, performed_at=when, **more))

    def _schedules(self) -> None:
        for index, (number, every, done) in enumerate(SCHEDULES):
            self.clock.now = self.ago(max(done) + 30)
            schedule = MaintenanceService(self.db).create_schedule(self.scope["engineer"], MaintenanceScheduleCreate(
                device_id=self.device(number), maintenance_type_id=self.types["preventive"], frequency_days=every, next_due_date=self.day(-max(done))))
            for days in done:
                self._record(f"technician{index % 2 + 1}", self.morning(days), self.device(number), "preventive", PREVENTIVE_WORK, schedule_id=schedule.id)

    def _ticket(self, number, reporter, technician, status, days, priority, category, description, work, parts) -> None:
        """Report, assignment (+1 h), start (+3 h), work (+6 h), resolution (+7 h), closing (+24 h), each by its own person."""
        service, device_id = TicketService(self.db), self.device(number)
        self.clock.now = self.ago(days)
        ticket = service.create(self.scope[reporter], TicketCreate(device_id=device_id, category=category, description=description, priority=priority)).id

        def step(hours: float, who: str, target: TicketStatus) -> None:
            self.clock.now = self.ago(days, hours)
            service.change_status(self.scope[who], ticket, target)

        def device_becomes(value: DeviceStatus) -> None:
            DeviceService(self.db).update(self.scope["engineer"], device_id, DeviceUpdate(status=value))

        if status is T.CANCELLED:
            step(2, "engineer", T.CANCELLED)
        if technician is None:
            return
        self.clock.now = self.ago(days, 1)
        service.assign(self.scope["engineer"], ticket, self.user_ids[technician])
        if status is T.ASSIGNED:
            return
        step(3, technician, T.IN_PROGRESS)
        device_becomes(S.OUT_OF_SERVICE if status is T.WAITING_FOR_PARTS else S.UNDER_MAINTENANCE)
        if work:
            self._record(technician, self.ago(days, 6), device_id, "corrective", work, ticket_id=ticket,
                         parts=[PartUse(part_id=self.parts[p - 1], quantity=q) for p, q in parts])
        if status is T.WAITING_FOR_PARTS:
            step(7, technician, T.WAITING_FOR_PARTS)
        if status in (T.RESOLVED, T.CLOSED):
            step(7, technician, T.RESOLVED)
            device_becomes(S.ACTIVE)
        if status is T.CLOSED:
            step(24, "engineer", T.CLOSED)

    def _quality(self) -> None:
        for number, level, days, notes in RISKS:
            self.clock.now = self.ago(days, 0.5)
            RiskService(self.db).create(self.scope["engineer"], RiskAssessmentCreate(
                device_id=self.device(number), risk_level=level, notes=notes, assessed_at=self.clock.now))
        for number, kind, result, days, due, findings in CHECKS:
            self.clock.now = self.ago(days, 0.7)
            QAService(self.db).create(self.scope["engineer"], QARecordCreate(
                device_id=self.device(number), record_type=kind, status=result, findings=findings, performed_at=self.clock.now,
                next_due_date=None if due is None else self.day(due)))


def not_ready(db: Session, hospital: Hospital, email_domain: str) -> str | None:
    """Why this hospital cannot take the dataset; None if it can."""
    if not hospital.is_active:
        return "The hospital is not active."
    used = [t for t in COUNTS if db.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {t} WHERE hospital_id = :h)"), {"h": hospital.id})]
    if used:
        return f"The hospital already has data ({', '.join(used)}). The dataset is only for an empty hospital."
    taken = db.scalars(select(User.email).where(User.email.in_([f"{k}@{email_domain}" for k, *_ in PEOPLE]))).all()
    if taken:
        return f"These accounts already exist: {', '.join(sorted(taken))}. Use another --email-domain."
    if db.scalar(select(func.count()).select_from(Part).where(Part.part_number.startswith(f"GRAD-{hospital.code}-P", autoescape=True))):
        return "The demo part numbers are already used."
    return None


def seed(connection, admin_id, hospital_id, password: str, email_domain: str) -> dict:
    """Writes the dataset inside the caller's open transaction on `connection`: the services' commits are only savepoints
    in it. Checks it and returns the counts. On any problem it raises, removes the files it stored, and the caller rolls back."""
    with Session(bind=connection, join_transaction_mode="create_savepoint", autoflush=False, expire_on_commit=False) as db:
        admin, hospital = db.get(User, admin_id), db.get(Hospital, hospital_id)
        if reason := not_ready(db, hospital, email_domain):
            raise Stop(reason)
        try:
            GraduationSeed(db, admin, hospital, password, email_domain).run()
            db.expire_all()
            found, wrong = check(db, hospital_id)
            if wrong:
                raise Stop("the finished dataset did not pass its checks: " + "; ".join(wrong))
            return found
        except BaseException:
            db.rollback()       # the last, unfinished savepoint; the finished ones are still visible here
            remove_files(db, hospital)
            raise


def remove_files(db: Session, hospital: Hospital) -> None:
    """The signed protocols of an abandoned run. The hospital had no contract before, so every contract file is the run's own."""
    storage = get_storage()
    for url in db.scalars(select(Attachment.file_url).where(Attachment.organization_id == hospital.organization_id,
                                                            Attachment.contract_id.in_(text("SELECT id FROM maintenance_contracts WHERE hospital_id = :h").bindparams(h=hospital.id)))):
        storage.delete(url.partition(":")[2])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Fills an empty hospital with the graduation dataset. Deletes nothing.")
    p.add_argument("--hospital", required=True, help="code of the empty hospital")
    p.add_argument("--admin", required=True, help="email of an active administrator of the same organization")
    p.add_argument("--email-domain", default="imedora.example", help="the five accounts are engineer@, technician1@, technician2@, nurse1@, nurse2@ this domain")
    p.add_argument("--apply", action="store_true", help="write; without it only the plan is shown")
    p.add_argument("--database", help="name of the connected database, required with --apply")
    args = p.parse_args(argv)
    if reason := refusal():
        print(f"Stopped: {reason}", file=sys.stderr)
        return 2
    with get_engine().connect() as connection, connection.begin() as transaction:
        name = connection.scalar(select(func.current_database()))
        if args.apply and args.database != name:
            print(f"Stopped: connected to database '{name}'. Repeat with --database {name} if that is the one you mean.", file=sys.stderr)
            return 2
        with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
            admin = db.scalar(select(User).where(func.lower(User.email) == args.admin.strip().lower(), User.is_active.is_(True)))
            if admin is None or admin.role.name != Role.ADMIN.value:
                print("Stopped: no active administrator with this email.", file=sys.stderr)
                return 2
            hospital = db.scalar(select(Hospital).where(Hospital.code == args.hospital, Hospital.organization_id == admin.organization_id))
            if hospital is None:
                print("Stopped: no hospital with this code in the administrator's organization.", file=sys.stderr)
                return 2
            reason = not_ready(db, hospital, args.email_domain)
            admin_id, hospital_id = admin.id, hospital.id
        if reason:
            print(f"Stopped, nothing was written: {reason}", file=sys.stderr)
            return 1
        if not args.apply:
            print(f"database {name}: would create 5 users, " + ", ".join(f"{n} {t}" for t, n in COUNTS.items()) + " (nothing written)")
            return 0
        password = os.environ.get("IMEDORA_DEMO_PASSWORD") or getpass.getpass("Password for the five demo accounts: ")
        try:
            found = seed(connection, admin_id, hospital_id, password, args.email_domain)
        except (Stop, AppError) as problem:
            transaction.rollback()
            print(f"Stopped, nothing was written: {problem}", file=sys.stderr)
            return 1
        except ValidationError as problem:      # its own text would repeat the password
            transaction.rollback()
            print("Stopped, nothing was written: not accepted: " + ", ".join(sorted({".".join(map(str, e["loc"])) + ": " + e["msg"] for e in problem.errors()})), file=sys.stderr)
            return 1
    print(f"database {name}: created and checked: " + ", ".join(f"{n} {t}" for t, n in found.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
