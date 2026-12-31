"""Printed reports (POST /reports). A report shows what the caller may already read, nothing else: every row and every
figure comes from the service that serves the same data to the app, with the caller's own scope.

    report                  data from                                     roles
    ----------------------  --------------------------------------------  ------------------------------------------
    maintenance_record      MaintenanceService.get_record                 technician, biomedical_engineer, admin
    maintenance_records     MaintenanceService.list_records               technician, biomedical_engineer, admin
    preventive_schedule     MaintenanceService.list_schedules +           technician, biomedical_engineer, admin
                            AnalyticsService (compliance)
    device_history          DeviceHistoryService.history                  every role; a department user gets only the
                                                                          tickets they reported, as on the device page
    tickets                 TicketService.list                            every role; department users: own reports
    contract_performance    ContractService.performance                   technician, biomedical_engineer, admin
    contracts               ContractService.list                          the same; a technician's copy has no prices
    inventory_stock         InventoryService.list_inventory + summary     the same; a technician's copy has no prices
    stock_movements         InventoryService.list_movements               the same; a technician's copy has no prices
    parts_usage             MaintenanceService.list_usage                 biomedical_engineer, admin (a price report)
    purchase_list           InventoryService.purchase_list                biomedical_engineer, admin (a price report)
    stock_count             StockCountService                             biomedical_engineer, admin (a price report)

- Role first = 403, out of scope = 404, as in those services.
- A report is complete or refused: more rows than MAX_ROWS is a 422 `report_too_large`, never a shortened list.
- All reads happen in one REPEATABLE READ snapshot, so totals and rows agree.
- Issuing stores the number, the filters and an audit row, in one transaction with the finished file. If drawing
  fails nothing is stored (the sequence may skip a number, never repeat one).
"""
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.access import AccessScope, scope_for
from app.core.contract_status import contract_status
from app.core.database import start_snapshot_read
from app.core.exceptions import AppError
from app.documents import labels as L
from app.documents.layout import Brand, short_date
from app.documents.protocol import company_name
from app.documents.report import Facts, Paragraph, Report, Table, Tiles, report_pdf, report_xlsx
from app.models.catalog import DeviceModel, Manufacturer
from app.models.company import MaintenanceCompany
from app.models.department import Department
from app.models.device import Device
from app.models.hospital import Hospital
from app.models.maintenance import MaintenanceType
from app.models.organization import Organization
from app.models.part import Part, PartInventory
from app.models.report import IssuedReport
from app.models.ticket import MaintenanceTicket
from app.models.user import User
from app.repositories.analytics_repository import AnalyticsFilters
from app.repositories.contract_repository import ContractFilters
from app.repositories.maintenance_repository import RecordFilters, ScheduleFilters
from app.repositories.part_repository import InventoryFilters, MovementFilters, UsageFilters
from app.repositories.ticket_repository import TicketFilters
from app.schemas.contract import ContractResponse, sees_prices
from app.schemas.maintenance import MaintenanceRecordResponse
from app.schemas.report import ReportRequest
from app.schemas.ticket import TicketResponse
from app.services.analytics_service import AnalyticsService
from app.services.audit_service import AuditService
from app.services.contract_service import ContractService
from app.services.device_history import DeviceHistoryService
from app.services.inventory_service import InventoryService, require_prices
from app.services.logo_service import LogoService
from app.services.maintenance_service import MaintenanceService
from app.services.stock_costs import amount, total as total_cost
from app.services.stock_count_service import StockCountService
from app.services.ticket_service import TicketService
from app.utils.problem_category import parse
from app.utils.ticket_number import ticket_number

# A PDF of more rows would keep a worker busy for too long; a spreadsheet is cheaper to write.
MAX_ROWS = {"pdf": 500, "xlsx": 5000}
DUE_SOON_DAYS = 30


class ReportTooLargeError(AppError):
    status_code = 422
    code = "report_too_large"
    default_message = "The report has too many rows. Choose a shorter period or more filters."


class ReportService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    # ---- issuing ------------------------------------------------------------------------------------------
    def issue(self, user: User, request: ReportRequest) -> Tuple[bytes, IssuedReport]:
        scope = scope_for(user)
        self.scope, self.f, self.ar = scope, request.filters, request.language == "ar"
        self.language, self.zone, self.limit = request.language, ZoneInfo(request.timezone), MAX_ROWS[request.format]
        start_snapshot_read(self.db)
        builders: Dict[str, Callable[[], Report]] = {
            "maintenance_record": self._maintenance_record, "maintenance_records": self._maintenance_records,
            "preventive_schedule": self._preventive_schedule, "device_history": self._device_history,
            "tickets": self._tickets, "contract_performance": self._contract_performance, "contracts": self._contracts,
            "inventory_stock": self._inventory_stock, "stock_movements": self._stock_movements, "parts_usage": self._parts_usage,
            "purchase_list": self._purchase_list, "stock_count": self._stock_count}
        report = builders[request.type]()
        now, value = self.db.execute(text("SELECT now(), nextval('issued_report_number_seq')")).one()
        issued = self.local(now)
        report.language, report.created_at, report.created_by = request.language, issued, self.db.get(User, scope.user_id).full_name
        report.number = f"RPT-{issued.year}-{value:06d}"
        content = (report_pdf if request.format == "pdf" else report_xlsx)(report)
        row = IssuedReport(organization_id=scope.organization_id, report_number=report.number, report_type=request.type,
                           language=request.language, file_format=request.format,
                           filters=request.filters.model_dump(mode="json", exclude_none=True),
                           row_count=report.row_count, created_by=scope.user_id)
        self.db.add(row)
        self.db.flush()
        self.audit.inserted(scope.user_id, row)
        self.db.commit()
        return content, row

    # ---- helpers --------------------------------------------------------------------------------------------
    def say(self, ar: str, en: str) -> str:
        return ar if self.ar else en

    def word(self, table, value) -> str:
        return L.label(table, value, self.language)

    def local(self, value: Optional[datetime]) -> Optional[datetime]:
        """The clock time of the reader (naive: spreadsheets have no time zones)."""
        return value.astimezone(self.zone).replace(tzinfo=None) if value else None

    def _bounds(self) -> Tuple[Optional[datetime], Optional[datetime]]:
        """First moment of the first day, first moment AFTER the last day."""
        def midnight(day: date) -> datetime:
            return datetime.combine(day, time(), self.zone)
        f = self.f
        return (midnight(f.date_from) if f.date_from else None,
                midnight(f.date_to + timedelta(days=1)) if f.date_to else None)

    def _period(self) -> str:
        a, b = self.f.date_from, self.f.date_to
        if a and b:
            return self.say(f"من {short_date(a)} إلى {short_date(b)}", f"{short_date(a)} to {short_date(b)}")
        if a:
            return self.say(f"من {short_date(a)}", f"From {short_date(a)}")
        if b:
            return self.say(f"حتى {short_date(b)}", f"Until {short_date(b)}")
        return self.say("كل الفترات", "All dates")

    def _all(self, result: Tuple[list, int]) -> list:
        rows, total = result
        self._fits(total)
        return rows

    def _fits(self, total: int) -> None:
        if total > self.limit:
            raise ReportTooLargeError(details=[{"rows": total, "limit": self.limit}])

    def _brand(self, hospital_id: Optional[uuid.UUID] = None) -> Brand:
        """The hospital the report is about (its logo, else the organization's); the organization for all hospitals."""
        logos, scope = LogoService(self.db), self.scope
        organization = self.db.get(Organization, scope.organization_id)
        hospital = self.db.get(Hospital, hospital_id or scope.device_hospital_id) if hospital_id or scope.device_hospital_id else None
        if hospital is None or hospital.organization_id != scope.organization_id:
            return Brand(organization.name, logos.content(organization))
        return Brand(hospital.name, logos.content(hospital) or logos.content(organization))

    def _filters(self) -> List[Tuple[str, str]]:
        """The filters in words. A name is printed only when it belongs to the caller's scope."""
        f, scope, out = self.f, self.scope, []

        def named(model, value, *conditions) -> str:
            row = self.db.scalar(select(model).where(model.id == value, *conditions))
            return "—" if row is None else getattr(row, "name", None) or getattr(row, "full_name", None) or (
                (row.name_en if not self.ar else None) or row.name_ar)
        hospital = scope.device_hospital_id
        if f.hospital_id:
            out.append((self.say("المستشفى", "Hospital"), named(
                Hospital, f.hospital_id, Hospital.organization_id == scope.organization_id, *([Hospital.id == hospital] if hospital else []))))
        if f.department_id:
            out.append((self.say("القسم", "Department"), named(Department, f.department_id, Department.hospital_id.in_(
                select(Hospital.id).where(Hospital.organization_id == scope.organization_id, *([Hospital.id == hospital] if hospital else []))))))
        if f.device_id:
            mine = [Device.organization_id == scope.organization_id]
            if hospital:
                mine.append(Device.hospital_id == hospital)
            if scope.device_department_id:
                mine.append(Device.department_id == scope.device_department_id)
            out.append((self.say("الجهاز", "Device"), named(Device, f.device_id, *mine)))
        if f.maintenance_type_id:
            row = self.db.get(MaintenanceType, f.maintenance_type_id)
            out.append((self.say("نوع الصيانة", "Maintenance type"), self.word(L.MAINTENANCE_TYPE, row.name if row else None)))
        if f.performed_by:
            out.append((self.say("المنفذ", "Performed by"), named(
                User, f.performed_by, User.organization_id == scope.organization_id, *([User.hospital_id == hospital] if hospital else []))))
        if f.company_id:
            out.append((self.say("الشركة", "Company"), named(
                MaintenanceCompany, f.company_id, MaintenanceCompany.organization_id == scope.organization_id)))
        if f.manufacturer_id:
            out.append((self.say("الشركة المصنعة", "Manufacturer"), named(Manufacturer, f.manufacturer_id)))
        if f.inventory_id:
            part = self.db.scalar(select(Part).join(PartInventory, PartInventory.part_id == Part.id).where(
                PartInventory.id == f.inventory_id, PartInventory.organization_id == scope.organization_id,
                *([PartInventory.hospital_id == hospital] if hospital else [])))
            out.append((self.say("القطعة", "Part"), self._part_name(part).replace("\n", " – ") if part else "—"))
        join = self.say("، ", ", ").join
        for title, table, values in (
                (self.say("الحالة", "Status"), L.TICKET_STATUS, f.ticket_status), (self.say("الأولوية", "Priority"), L.LEVEL, f.priority),
                (self.say("الحالة", "Status"), L.CONTRACT_STATUS, f.contract_status),
                (self.say("نوع العقد", "Contract type"), L.CONTRACT_TYPE, [f.contract_type] if f.contract_type else None),
                (self.say("الحالة", "Status"), L.SCHEDULE_STATE, [f.schedule_state] if f.schedule_state else None),
                (self.say("الفئة", "Category"), L.PART_CATEGORY, [f.category] if f.category else None),
                (self.say("الحالة", "Status"), L.STOCK_STATUS, [f.stock_status] if f.stock_status else None),
                (self.say("الحركة", "Movement"), L.MOVEMENT, f.movement_kind)):
            if values:
                out.append((title, join(self.word(table, v) for v in values)))
        if f.assigned_to_me:
            out.append((self.say("المسند إليه", "Assigned to"), self.db.get(User, scope.user_id).full_name))
        if f.unpriced:
            out.append((self.say("السعر", "Price"), self.say("بدون سعر", "No price")))
        if f.place:
            out.append((self.say("المكان", "Place"), f.place))
        if f.search:
            out.append((self.say("بحث", "Search"), f.search))
        return out

    def _device_text(self, d) -> str:
        return f"{d.name} ({d.device_code})"

    # ---- maintenance ------------------------------------------------------------------------------------------
    def _worker(self, r: MaintenanceRecordResponse) -> str:
        if r.company is None:
            return r.performed_by.name
        name = (None if self.ar else r.company.name_en) or r.company.name_ar
        return f"{name} – {r.external_technician}" if r.external_technician else name

    def _maintenance_record(self) -> Report:
        row = MaintenanceService(self.db).get_record(self.scope, self.f.record_id)
        r, d, say = MaintenanceRecordResponse.build(row), row.device, self.say
        model: DeviceModel = d.model
        work = [(say("نوع الصيانة", "Maintenance type"), self.word(L.MAINTENANCE_TYPE, r.maintenance_type.name)),
                (say("وقت التنفيذ", "Performed at"), self.local(r.performed_at)),
                (say("سجّلها", "Recorded by"), r.performed_by.name),
                (say("طلب الصيانة", "Maintenance request"), r.ticket_number)]
        if r.company:
            work += [(say("شركة الصيانة", "Maintenance company"), (None if self.ar else r.company.name_en) or r.company.name_ar),
                     (say("فني الشركة", "Company technician"), r.external_technician),
                     (say("رقم العقد", "Contract number"), r.contract.contract_number if r.contract else None)]
        blocks = [
            Facts(say("بيانات الجهاز", "Device"), [
                (say("الجهاز", "Device"), d.name), (say("كود الجهاز", "Device code"), d.device_code),
                (say("الشركة المصنعة", "Manufacturer"), model.manufacturer.name), (say("الموديل", "Model"), model.name),
                (say("الرقم التسلسلي", "Serial number"), d.serial_number), (say("القسم", "Department"), d.department.name)]),
            Facts(say("بيانات الصيانة", "Work"), work),
            Paragraph(say("الأعمال المنفذة", "Work performed"), r.description)]
        ticket = self.db.get(MaintenanceTicket, row.ticket_id) if row.ticket_id else None
        if ticket is not None:
            category, problem = parse(ticket.problem_description)
            blocks.insert(1, Paragraph(say("المشكلة المبلّغ عنها", "Reported problem"),
                                       f"{self.word(L.CATEGORY, category)}: {problem}" if problem else self.word(L.CATEGORY, category)))
        blocks.append(Table(say("قطع الغيار المستخدمة", "Spare parts used"),
                            [say("القطعة", "Part"), say("رقم القطعة", "Part number"), say("الكمية", "Quantity"), say("الوحدة", "Unit")],
                            [[p.part.name, p.part.part_number, p.quantity, p.part.unit] for p in r.parts], [70, 45, 25, 30], numbers=[2]))
        company = None
        if row.company is not None:
            company = Brand((None if self.ar else row.company.name_en) or row.company.name_ar, LogoService(self.db).content(row.company))
        name = say("الاسم", "Name")
        return Report(say("تقرير صيانة", "Maintenance service report"), blocks, self._brand(row.hospital_id), company,
                      subtitle=self._device_text(d), signatures=[
                          (say("منفذ الصيانة", "Work done by"), [(name, r.external_technician or r.performed_by.name)]),
                          (say("استلام القسم", "Received by department"), []), (say("اعتماد الهندسة الطبية", "Biomedical engineering"), [])])

    def _records_table(self, rows: Sequence, title: str, device: bool = True) -> Table:
        say = self.say
        built = [MaintenanceRecordResponse.build(r) for r in rows]
        return Table(title, [say("وقت التنفيذ", "Performed at"), say("الجهاز", "Device"), say("القسم", "Department"),
                             say("نوع الصيانة", "Type"), say("المنفذ", "Performed by"), say("الأعمال المنفذة", "Work performed"),
                             say("طلب الصيانة", "Request"), say("قطع مختلفة", "Parts")],
                     [[self.local(r.performed_at), f"{r.device.name}\n{r.device.device_code}", o.device.department.name,
                       self.word(L.MAINTENANCE_TYPE, r.maintenance_type.name), self._worker(r), r.description, r.ticket_number,
                       len(r.parts)] for r, o in zip(built, rows)], [27, 40, 27, 28, 32, 72, 26, 17], numbers=[7])

    def _maintenance_records(self) -> Report:
        f, say = self.f, self.say
        start, end = self._bounds()
        rows = self._all(MaintenanceService(self.db).list_records(self.scope, RecordFilters(
            device_id=f.device_id, hospital_id=f.hospital_id, department_id=f.department_id, maintenance_type_id=f.maintenance_type_id,
            performed_by=f.performed_by, contract_id=f.contract_id, company_id=f.company_id, performed_from=start, performed_to=end,
            search=f.search or None), "performed_at", True, 1, self.limit))
        by_type: Dict[str, int] = {}
        for r in rows:
            by_type[r.maintenance_type.name] = by_type.get(r.maintenance_type.name, 0) + 1
        tiles = [(say("عدد السجلات", "Records"), len(rows)), (say("عدد الأجهزة", "Devices"), len({r.device_id for r in rows})),
                 *((self.word(L.MAINTENANCE_TYPE, name), n) for name, n in sorted(by_type.items(), key=lambda x: -x[1]))]
        return Report(say("تقرير أعمال الصيانة", "Maintenance records report"),
                      [Tiles(tiles), self._records_table(rows, say("سجلات الصيانة", "Maintenance records"))],
                      self._brand(f.hospital_id), period=self._period(), filters=self._filters(), landscape=True)

    def _preventive_schedule(self) -> Report:
        f, say, service = self.f, self.say, MaintenanceService(self.db)
        state = f.schedule_state
        rows = self._all(service.list_schedules(self.scope, ScheduleFilters(
            device_id=f.device_id, hospital_id=f.hospital_id, department_id=f.department_id, maintenance_type_id=f.maintenance_type_id,
            include_inactive=state in (None, "inactive"), overdue=state == "overdue", due=state if state in ("upcoming", "due_today") else None,
            active=False if state == "inactive" else None, search=f.search or None), "next_due_date", False, 1, self.limit))
        today = service.today()
        data = AnalyticsService(self.db).maintenance(self.scope, AnalyticsFilters(f.hospital_id, f.department_id), None, None,
                                                     DUE_SOON_DAYS, 1)["preventive_compliance"]
        counts, rate = data["counts"], data["compliance_rate_pct"]

        def state_of(s) -> str:
            if not s.is_active:
                return "inactive"
            return "overdue" if s.next_due_date < today else "due_today" if s.next_due_date == today else "upcoming"
        table = Table(say("جداول الصيانة", "Maintenance schedules"),
                      [say("الجهاز", "Device"), say("الكود", "Code"), say("القسم", "Department"), say("نوع الصيانة", "Type"),
                       say("كل (يوم)", "Every (days)"), say("آخر تنفيذ", "Last done"), say("الموعد القادم", "Next due"),
                       say("أيام التأخير", "Days overdue"), say("الحالة", "Status")],
                      [[s.device.name, s.device.device_code, s.device.department.name, self.word(L.MAINTENANCE_TYPE, s.maintenance_type.name),
                        s.frequency_days, s.last_performed_date, s.next_due_date,
                        (today - s.next_due_date).days if state_of(s) == "overdue" else None, self.word(L.SCHEDULE_STATE, state_of(s))]
                       for s in rows], [48, 30, 34, 34, 22, 25, 25, 24, 27], numbers=[4, 7])
        return Report(say("تقرير الصيانة الوقائية والالتزام", "Preventive maintenance and compliance"), [
            Tiles([(say("نسبة الالتزام", "Compliance"), "—" if rate is None else f"{rate}%"), (say("أجهزة متأخرة", "Overdue devices"), counts["overdue"]),
                   (say(f"مستحقة خلال {DUE_SOON_DAYS} يومًا", f"Due within {DUE_SOON_DAYS} days"), counts["due_soon"]),
                   (say("أجهزة في موعدها", "On track"), counts["on_track"]), (say("بلا جدول وقائي", "No preventive schedule"), counts["no_schedule"]),
                   (say("أجهزة تم تقييمها", "Devices evaluated"), data["devices_evaluated"])]),
            Paragraph(say("طريقة الحساب", "How it is calculated"), say(
                "الالتزام = الأجهزة غير المتأخرة ÷ الأجهزة التي لها جدول وقائي نشط. تشمل الأرقام كل أجهزة المستشفى أو القسم المختار، أما الجدول التالي فيتبع كل الفلاتر.",
                "Compliance = devices that are not overdue ÷ devices with an active preventive schedule. These figures cover every device of the chosen hospital or department; the table below follows all filters.")),
            table], self._brand(f.hospital_id), period=say(f"كما في {short_date(today)}", f"As of {short_date(today)}"),
            filters=self._filters(), landscape=True)

    # ---- devices and tickets -------------------------------------------------------------------------------------
    def _device_history(self) -> Report:
        say, service = self.say, DeviceHistoryService(self.db)
        start, end = self._bounds()
        rows = self._all(service.history(self.scope, self.f.device_id, None, start, end - timedelta(microseconds=1) if end else None,
                                         1, self.limit))
        d = service.devices.get(self.scope, self.f.device_id)
        records = service.repo.records({e.maintenance_record.id for e in rows if e.maintenance_record})
        problems = service.repo.tickets({e.ticket.id for e in rows if e.ticket})
        titles = {"ticket_reported": say("بلاغ عطل", "Problem reported"), "ticket_resolved": say("حل البلاغ", "Request resolved"),
                  "maintenance_record": say("صيانة", "Maintenance"), "risk_assessment": say("تقييم مخاطر", "Risk assessment"),
                  "qa_record": say("فحص جودة", "Quality check")}

        def line(e) -> list:
            if e.ticket:
                category, problem = parse(problems[e.ticket.id].problem_description)
                details = self.word(L.CATEGORY, category) + (f": {problem}" if problem else "") + f"\n{e.ticket.number}"
                return [details, e.ticket.reported_by.name if e.ticket.reported_by else None, self.word(L.TICKET_STATUS, e.ticket.status)]
            if e.maintenance_record:
                m = MaintenanceRecordResponse.build(records[e.maintenance_record.id])
                return [m.description, self._worker(m), self.word(L.MAINTENANCE_TYPE, m.maintenance_type.name)]
            if e.risk_assessment:
                return [say("مستوى المخاطر", "Risk level"), e.risk_assessment.assessed_by.name, self.word(L.LEVEL, e.risk_assessment.risk_level)]
            q = e.qa_record
            return [self.word(L.QA_TYPE, q.record_type) + (say(f" · الموعد القادم {short_date(q.next_due_date)}", f" · next due {short_date(q.next_due_date)}")
                                                          if q.next_due_date else ""), q.performed_by.name, self.word(L.QA_STATUS, q.status)]
        kinds = {k: sum(e.type == k for e in rows) for k in titles}
        staff = self.scope.sees_staff_names
        shown = [k for k in titles if staff or k.startswith("ticket_")]
        return Report(say("السجل الكامل للجهاز", "Full device history"), [
            Facts(say("بيانات الجهاز", "Device"), [
                (say("الجهاز", "Device"), d.name), (say("كود الجهاز", "Device code"), d.device_code),
                (say("الشركة المصنعة", "Manufacturer"), d.model.manufacturer.name), (say("الموديل", "Model"), d.model.name),
                (say("الرقم التسلسلي", "Serial number"), d.serial_number), (say("القسم", "Department"), d.department.name),
                (say("الحالة", "Status"), self.word(L.DEVICE_STATUS, d.status)),
                (say("تاريخ التركيب", "Installed on"), d.installation_date), (say("انتهاء الضمان", "Warranty until"), d.warranty_expiry),
                (say("الصيانة القادمة", "Next maintenance"), d.next_maintenance_due_date)]),
            Tiles([(titles[k], kinds[k]) for k in shown]),
            Table(say("الأحداث (الأحدث أولًا)", "Events (newest first)"),
                  [say("الوقت", "Time"), say("الحدث", "Event"), say("التفاصيل", "Details"), say("بواسطة", "By"), say("الحالة / النتيجة", "Status / result")],
                  [[self.local(e.at), titles[e.type], *line(e)] for e in rows], [27, 27, 74, 30, 28])],
            self._brand(d.hospital_id), subtitle=self._device_text(d), period=self._period())

    def _tickets(self) -> Report:
        f, say, scope = self.f, self.say, self.scope
        start, end = self._bounds()
        rows = self._all(TicketService(self.db).list(scope, TicketFilters(
            status=list(f.ticket_status or []), priority=list(f.priority or []), device_id=f.device_id, hospital_id=f.hospital_id,
            department_id=f.department_id, assigned_to=scope.user_id if f.assigned_to_me else None, created_from=start, created_to=end,
            q=f.search or None), "created_at", True, 1, self.limit))
        tickets = [TicketResponse.build(t, scope) for t in rows]
        by_status: Dict[str, int] = {}
        for t in tickets:
            by_status[t.status.value] = by_status.get(t.status.value, 0) + 1
        return Report(say("تقرير طلبات الصيانة", "Maintenance requests report"), [
            Tiles([(say("عدد الطلبات", "Requests"), len(tickets)),
                   *((self.word(L.TICKET_STATUS, s), by_status[s]) for s in L.TICKET_STATUS if s in by_status)]),
            Table(say("طلبات الصيانة", "Maintenance requests"),
                  [say("الرقم", "Number"), say("وقت البلاغ", "Reported at"), say("الجهاز", "Device"), say("القسم", "Department"),
                   say("المشكلة", "Problem"), say("الأولوية", "Priority"), say("الحالة", "Status"), say("المبلّغ", "Reported by"),
                   say("المسند إليه", "Assigned to"), say("وقت الحل", "Resolved at")],
                  [[t.number, self.local(t.created_at), f"{t.device.name}\n{t.device.device_code}", t.device.department_name,
                    self.word(L.CATEGORY, t.category) + (f": {t.description}" if t.description else ""), self.word(L.LEVEL, t.priority),
                    self.word(L.TICKET_STATUS, t.status), t.reported_by.name, say("، ", ", ").join(a.name for a in t.assignees) or None,
                    self.local(t.resolved_at)] for t in tickets], [27, 27, 36, 26, 54, 18, 24, 28, 28, 27])],
            self._brand(f.hospital_id), period=self._period(), filters=self._filters(), landscape=True)

    # ---- contracts ---------------------------------------------------------------------------------------------------
    def _contract_performance(self) -> Report:
        say, service = self.say, ContractService(self.db)
        c = service.get(self.scope, self.f.contract_id)
        p, today = service.performance(self.scope, c.id), service.repo.today()
        devices = service.covered_devices(self.scope, c.id)
        visits = self._all(MaintenanceService(self.db).list_records(self.scope, RecordFilters(contract_id=c.id), "performed_at", True, 1, self.limit))
        faults = service.repo.faults(c)
        self._fits(len(faults) + len(visits) + len(devices))

        def hours(value: Optional[float]) -> str:
            return "—" if value is None else say(f"{value:g} ساعة", f"{value:g} h")

        def taken(a, b) -> Optional[Decimal]:
            return round(Decimal((b - a).total_seconds()) / 3600, 1) if a and b else None

        def compared(title: str, t) -> list:
            return [title, hours(t.agreed_hours), hours(t.average_hours), t.measured, t.within]
        company = Brand(company_name(c, self.language), LogoService(self.db).content(c.company))
        return Report(say("تقرير أداء عقد الصيانة", "Maintenance contract performance"), [
            Facts(say("بيانات العقد", "Contract"), [
                (say("رقم العقد", "Contract number"), c.contract_number), (say("الشركة", "Company"), company.name),
                (say("نوع العقد", "Contract type"), self.word(L.CONTRACT_TYPE, c.contract_type)),
                (say("الحالة", "Status"), self.word(L.CONTRACT_STATUS, contract_status(c, today))),
                (say("تاريخ البداية", "Start date"), c.start_date), (say("تاريخ النهاية", "End date"), c.end_date)]),
            Tiles([(say("أيام زيارات وقائية منفذة", "Preventive visit days done"), p.preventive_visits_done),
                   (say("المتوقع حتى الآن", "Expected to date"), p.visits_expected_to_date), (say("المتفق عليه للعقد", "Agreed for the contract"), p.visits_agreed_total),
                   (say("سجلات الصيانة", "Maintenance records"), p.records_total), (say("الأجهزة المغطاة", "Covered devices"), len(devices)),
                   (say("بلاغات الأعطال", "Faults reported"), p.faults), (say("أعطال تمت زيارتها", "Faults visited"), p.faults_visited)]),
            Table(say("أزمنة الاستجابة والإصلاح", "Response and repair times"),
                  [say("القياس", "Measure"), say("المتفق عليه", "Agreed"), say("المتوسط الفعلي", "Average"), say("عدد الحالات", "Cases"),
                   say("ضمن المتفق عليه", "Within agreement")],
                  [compared(say("من البلاغ إلى أول زيارة", "Report to first visit"), p.response),
                   compared(say("من البلاغ إلى الحل", "Report to resolution"), p.repair)], [60, 30, 32, 26, 34], numbers=[3, 4]),
            Table(say("بلاغات الأعطال على الأجهزة المغطاة", "Faults on covered devices"),
                  [say("الطلب", "Request"), say("الجهاز", "Device"), say("وقت البلاغ", "Reported at"), say("أول زيارة", "First visit"),
                   say("وقت الحل", "Resolved at"), say("الاستجابة (ساعة)", "Response (h)"), say("الإصلاح (ساعة)", "Repair (h)")],
                  [[ticket_number(t), self._device_text(d), self.local(at), self.local(first), self.local(done), taken(at, first),
                    taken(at, done) if first else None] for at, first, done, t, d in faults], [30, 60, 30, 30, 30, 24, 24], numbers=[5, 6]),
            self._records_table(visits, say("زيارات وأعمال الشركة", "Company visits and work")),
            Table(say("الأجهزة المغطاة حاليًا", "Devices covered now"),
                  [say("الجهاز", "Device"), say("الكود", "Code"), say("القسم", "Department"), say("الرقم التسلسلي", "Serial number"), say("الحالة", "Status")],
                  [[d.name, d.device_code, d.department.name, d.serial_number, self.word(L.DEVICE_STATUS, d.status)] for d in devices], [60, 40, 45, 45, 30])],
            self._brand(c.hospital_id), company, subtitle=c.title,
            period=say(f"من {short_date(p.period_from)} إلى {short_date(p.period_to)}", f"{short_date(p.period_from)} to {short_date(p.period_to)}"),
            landscape=True)

    def _contracts(self) -> Report:
        f, say, service = self.f, self.say, ContractService(self.db)
        cf = ContractFilters(search=f.search or None, hospital_id=f.hospital_id, company_id=f.company_id, contract_type=f.contract_type,
                             status=[s.value for s in f.contract_status or []] or None, device_id=f.device_id)
        items, total, counts, today = service.list(self.scope, cf, "end_date", False, 1, self.limit)
        self._fits(total)
        rows = [ContractResponse.build(c, self.scope, today, counts.get(c.id, 0)) for c in items]
        summary, prices = service.summary(self.scope, cf), sees_prices(self.scope)
        tiles = [(say("عدد العقود", "Contracts"), summary.total),
                 *((self.word(L.CONTRACT_STATUS, s), n) for s, n in summary.by_status.items() if n)]
        if prices:
            tiles += [(say("قيمة العقود السارية", "Value in force") + f" ({currency})", Decimal(value))
                      for currency, value in sorted((summary.value_in_force or {}).items())]
        headings = [say("رقم العقد", "Number"), say("العنوان", "Title"), say("الشركة", "Company"), say("المستشفى", "Hospital"),
                    say("النوع", "Type"), say("البداية", "Start"), say("النهاية", "End"), say("أيام متبقية", "Days left"),
                    say("الأجهزة", "Devices"), say("الحالة", "Status")]
        table = [[c.contract_number, c.title, (None if self.ar else c.company.name_en) or c.company.name_ar, c.hospital.name,
                  self.word(L.CONTRACT_TYPE, c.contract_type), c.start_date, c.end_date, c.days_remaining, c.device_count,
                  self.word(L.CONTRACT_STATUS, c.status)] for c in rows]
        widths, numbers = [41, 35, 33, 28, 25, 23, 23, 18, 17, 24], [7, 8]
        if prices:
            headings += [say("القيمة", "Value"), say("العملة", "Currency")]
            table = [[*line, c.value, c.currency if c.value is not None else None] for line, c in zip(table, rows)]
            widths, numbers = [*widths, 27, 20], [*numbers, 10]
        ending = [s.value for s in f.contract_status or []] == ["expiring_soon"]
        return Report(say("العقود التي تنتهي قريبًا", "Contracts ending soon") if ending else say("قائمة عقود الصيانة", "Maintenance contracts"),
                      [Tiles(tiles), Table(say("العقود (الأقرب انتهاءً أولًا)", "Contracts (earliest end first)"), headings, table, widths, numbers=numbers)],
                      self._brand(f.hospital_id), period=say(f"كما في {short_date(today)}", f"As of {short_date(today)}"),
                      filters=self._filters(), landscape=True)

    # ---- inventory --------------------------------------------------------------------------------------------------
    def _part_name(self, part) -> str:
        return f"{(None if self.ar else part.name_en) or part.name}\n{part.part_number}"

    def _cost(self, value: Optional[Decimal]):
        return self.say("بدون سعر", "No price") if value is None else value

    @staticmethod
    def _place(row) -> Optional[str]:
        """Store on one line, shelf and bin on the next: a mixed Arabic/Latin line would wrap badly."""
        return "\n".join(x for x in (row.store, " / ".join(y for y in (row.shelf, row.bin) if y)) if x) or None

    def _stock_filters(self) -> InventoryFilters:
        f = self.f
        return InventoryFilters(hospital_id=f.hospital_id, category=f.category, manufacturer_id=f.manufacturer_id,
                                status=f.stock_status, place=f.place or None, q=f.search or None, unpriced=bool(f.unpriced))

    def _currency_note(self, unpriced: int = 0) -> str:
        note = self.say("كل المبالغ بالجنيه المصري (EGP).", "All amounts are in Egyptian pounds (EGP).")
        if unpriced:
            note += self.say(f" الأصناف التي ليس لها سعر ({unpriced}) غير داخلة في الإجمالي.",
                             f" Parts without a price ({unpriced}) are not included in the total.")
        return note

    def _inventory_stock(self) -> Report:
        say, service, filters = self.say, InventoryService(self.db), self._stock_filters()
        rows = self._all(service.list_inventory(self.scope, filters, "part_name", False, 1, self.limit))
        totals, prices = service.summary(self.scope, filters), sees_prices(self.scope)
        tiles = [(say("عدد الأصناف", "Parts"), totals["parts"]), (say("منخفضة", "Low"), totals["low_stock"]),
                 (say("نفدت", "Out of stock"), totals["out_of_stock"])]
        headings = [say("القطعة", "Part"), say("الفئة", "Category"), say("المستشفى", "Hospital"), say("المكان", "Place"), say("الوحدة", "Unit"),
                    say("الكمية", "On hand"), say("الحد الأدنى", "Minimum"), say("الهدف", "Target"), say("الحالة", "Status")]
        table = [[self._part_name(i.part), self.word(L.PART_CATEGORY, i.part.category), i.hospital.name,
                  self._place(i), self.word(L.UNIT, i.part.unit), i.quantity_on_hand,
                  i.reorder_threshold, i.target_quantity, self.word(L.STOCK_STATUS, i.status)] for i in rows]
        widths, numbers, total = [48, 30, 34, 32, 16, 18, 18, 18, 22], [5, 6, 7], None
        if prices:
            tiles += [(say("قيمة المخزون (EGP)", "Stock value (EGP)"), totals["total_value"]), (say("بدون سعر", "Without a price"), totals["unpriced"])]
            headings += [say("متوسط التكلفة", "Average cost"), say("القيمة", "Value")]
            table = [[*line, self._cost(i.average_cost), None if i.average_cost is None else amount(i.quantity_on_hand, i.average_cost)]
                     for line, i in zip(table, rows)]
            widths, numbers = [*widths, 26, 28], [*numbers, 9, 10]
            total = [say("الإجمالي", "Total"), *[None] * 9, totals["total_value"]]
        return Report(say("قائمة المخزون", "Stock list") + (say(" بالقيمة", " with values") if prices else ""), [
            Tiles(tiles), Table(say("قطع الغيار", "Spare parts"), headings, table, widths, numbers=numbers, total=total if rows else None,
                                note=self._currency_note(totals["unpriced"]) if prices else None)],
            self._brand(self.f.hospital_id), period=say(f"كما في {short_date(service.today())}", f"As of {short_date(service.today())}"),
            filters=self._filters(), landscape=True)

    def _stock_movements(self) -> Report:
        f, say = self.f, self.say
        start, end = self._bounds()
        rows = self._all(InventoryService(self.db).list_movements(self.scope, MovementFilters(
            hospital_id=f.hospital_id, inventory_id=f.inventory_id, kinds=[k.value for k in f.movement_kind or []], supplier_id=f.company_id,
            category=f.category, q=f.search or None, created_from=start, created_to=end), True, 1, self.limit))
        prices = sees_prices(self.scope)
        by_kind: Dict[str, int] = {}
        for m, _ in rows:
            by_kind[m.kind] = by_kind.get(m.kind, 0) + 1

        def details(m) -> Optional[str]:
            parts = []
            if m.supplier:
                parts.append((None if self.ar else m.supplier.name_en) or m.supplier.name_ar)
            if m.invoice_number:
                parts.append(say(f"فاتورة {m.invoice_number}", f"Invoice {m.invoice_number}"))
            if m.other_hospital:
                parts.append(m.other_hospital.name)
            if m.reason:
                parts.append(m.reason)
            return " – ".join(parts) or None
        headings = [say("الوقت", "Time"), say("القطعة", "Part"), say("المستشفى", "Hospital"), say("الحركة", "Movement"), say("الكمية", "Change"),
                    say("قبل", "Before"), say("بعد", "After"), say("المورد / السبب", "Supplier / reason"), say("بواسطة", "By")]
        table = [[self.local(m.created_at), self._part_name(m.part), m.hospital.name, self.word(L.MOVEMENT, m.kind), m.quantity_change,
                  m.quantity_before, m.quantity_after, details(m), person.full_name if person else None] for m, person in rows]
        widths, numbers = [27, 46, 32, 32, 16, 16, 16, 58, 28], [4, 5, 6]
        if prices:
            headings += [say("تكلفة الوحدة", "Unit cost"), say("القيمة", "Value")]
            table = [[*line, m.unit_cost, amount(m.quantity_change, m.unit_cost) if m.quantity_change else None] for line, (m, _) in zip(table, rows)]
            widths, numbers = [27, 42, 30, 28, 16, 16, 16, 48, 26, 24, 26], [*numbers, 9, 10]
        return Report(say("حركات المخزون", "Stock movements"), [
            Tiles([(say("عدد الحركات", "Movements"), len(rows)), *((self.word(L.MOVEMENT, k), by_kind[k]) for k in L.MOVEMENT if k in by_kind)]),
            Table(say("الحركات (الأحدث أولًا)", "Movements (newest first)"), headings, table, widths, numbers=numbers,
                  note=self._currency_note() if prices else None)],
            self._brand(f.hospital_id), period=self._period(), filters=self._filters(), landscape=True)

    def _parts_usage(self) -> Report:
        f, say = self.f, self.say
        require_prices(self.scope)
        start, end = self._bounds()
        rows = self._all(MaintenanceService(self.db).list_usage(self.scope, UsageFilters(
            hospital_id=f.hospital_id, device_id=f.device_id, performed_from=start, performed_to=end), "performed_at", True, 1, self.limit))
        devices: Dict[uuid.UUID, list] = {}
        for mp, record in rows:
            devices.setdefault(record.device_id, [record.device, []])[1].append((mp.quantity, mp.unit_cost))
        cost, unpriced = total_cost((mp.quantity, mp.unit_cost) for mp, _ in rows)
        summary = []
        for device, lines in devices.values():
            value, missing = total_cost(lines)
            summary.append([self._device_text(device), device.department.name, len(lines), sum(q for q, _ in lines), missing, value])
        summary.sort(key=lambda line: (-line[5], line[0]))
        return Report(say("استخدام قطع الغيار وتكلفتها حسب الجهاز", "Spare parts used and their cost by device"), [
            Tiles([(say("عدد الأجهزة", "Devices"), len(devices)), (say("مرات الاستخدام", "Usage lines"), len(rows)),
                   (say("بدون سعر", "Without a price"), unpriced), (say("إجمالي التكلفة (EGP)", "Total cost (EGP)"), cost)]),
            Table(say("التكلفة لكل جهاز", "Cost by device"), [
                say("الجهاز", "Device"), say("القسم", "Department"), say("مرات الاستخدام", "Usage lines"), say("الكمية", "Quantity"),
                say("بدون سعر", "Without a price"), say("التكلفة", "Cost")], summary, [70, 45, 28, 24, 28, 32], numbers=[2, 3, 4, 5],
                total=[say("الإجمالي", "Total"), None, len(rows), sum(line[3] for line in summary), unpriced, cost] if rows else None,
                note=self._currency_note() + say(" التكلفة هي متوسط تكلفة القطعة وقت استخدامها.", " The cost is the part's average cost when it was used.")),
            Table(say("تفاصيل الاستخدام (الأحدث أولًا)", "Usage details (newest first)"), [
                say("وقت التنفيذ", "Performed at"), say("الجهاز", "Device"), say("القطعة", "Part"), say("الكمية", "Quantity"),
                say("تكلفة الوحدة", "Unit cost"), say("التكلفة", "Cost")],
                [[self.local(r.performed_at), self._device_text(r.device), self._part_name(mp.part), mp.quantity, self._cost(mp.unit_cost),
                  amount(mp.quantity, mp.unit_cost)] for mp, r in rows], [30, 65, 60, 20, 28, 30], numbers=[3, 4, 5])],
            self._brand(f.hospital_id), period=self._period(), filters=self._filters(), landscape=True)

    def _purchase_list(self) -> Report:
        say, service = self.say, InventoryService(self.db)
        rows = service.purchase_list(self.scope, self._stock_filters())
        self._fits(len(rows))
        lines = [(inv, q, price, source, amount(q, price) if q is not None else None) for inv, q, price, source in rows]
        grand = sum((x[4] for x in lines if x[4] is not None), Decimal("0.00"))
        missing = sum(x[2] is None for x in lines)
        source_word = {"target": say("السعر المستهدف", "Target price"), "last_purchase": say("آخر سعر شراء", "Last purchase")}
        return Report(say("قائمة الشراء", "Purchase list"), [
            Tiles([(say("أصناف مطلوبة", "Parts to buy"), len(lines)), (say("بدون سعر متوقع", "Without an expected price"), missing),
                   (say("بدون كمية مستهدفة", "Without a target quantity"), sum(x[1] is None for x in lines)),
                   (say("الإجمالي المتوقع (EGP)", "Expected total (EGP)"), grand)]),
            Table(say("القطع عند الحد الأدنى أو أقل", "Parts at or below their minimum"), [
                say("القطعة", "Part"), say("الفئة", "Category"), say("المستشفى", "Hospital"), say("الكمية الحالية", "On hand"),
                say("الحد الأدنى", "Minimum"), say("الهدف", "Target"), say("الكمية المقترحة", "Suggested"), say("الوحدة", "Unit"),
                say("السعر المتوقع", "Expected price"), say("مصدر السعر", "Price from"), say("الإجمالي", "Line total")],
                [[self._part_name(inv.part), self.word(L.PART_CATEGORY, inv.part.category), inv.hospital.name, inv.quantity_on_hand,
                  inv.reorder_threshold, inv.target_quantity, q, self.word(L.UNIT, inv.part.unit), self._cost(price), source_word.get(source), value]
                 for inv, q, price, source, value in lines], [48, 28, 34, 20, 18, 18, 22, 16, 26, 28, 28], numbers=[3, 4, 5, 6, 8, 10],
                total=[say("الإجمالي", "Total"), *[None] * 9, grand] if lines else None, note=self._currency_note(missing))],
            self._brand(self.f.hospital_id), period=say(f"كما في {short_date(service.today())}", f"As of {short_date(service.today())}"),
            filters=self._filters(), landscape=True)

    def _stock_count(self) -> Report:
        say, service = self.say, StockCountService(self.db)
        c = service.describe([service.get(self.scope, self.f.stock_count_id)], True)[0]
        self._fits(len(c.lines))
        return Report(say("نتيجة الجرد", "Stock count result"), [
            Facts(say("بيانات الجرد", "Stock count"), [
                (say("المستشفى", "Hospital"), c.hospital.name), (say("الحالة", "Status"), self.word(L.COUNT_STATUS, c.status)),
                (say("أدخله", "Entered by"), c.created_by.name if c.created_by else None), (say("وقت الإدخال", "Entered at"), self.local(c.created_at)),
                (say("اعتمده", "Approved by"), c.approved_by.name if c.approved_by else None), (say("وقت الاعتماد", "Approved at"), self.local(c.approved_at)),
                (say("ملاحظات", "Notes"), c.note)]),
            Tiles([(say("أصناف تم جردها", "Parts counted"), c.lines_total), (say("أصناف بها فرق", "With a difference"), c.lines_different),
                   (say("قيمة الزيادة (EGP)", "Surplus (EGP)"), c.surplus_value), (say("قيمة العجز (EGP)", "Shortage (EGP)"), c.shortage_value),
                   (say("صافي الفرق (EGP)", "Net difference (EGP)"), c.net_value)]),
            Table(say("تفاصيل الجرد", "Counted parts"), [
                say("القطعة", "Part"), say("المكان", "Place"), say("الكمية المسجلة", "Recorded"), say("الكمية الفعلية", "Counted"),
                say("الفرق", "Difference"), say("تكلفة الوحدة", "Unit cost"), say("قيمة الفرق", "Difference value")],
                [[self._part_name(x.part), self._place(x), x.system_quantity, x.counted_quantity,
                  x.difference, self._cost(x.unit_cost), x.difference_value] for x in c.lines], [62, 50, 28, 28, 22, 30, 32], numbers=[2, 3, 4, 5, 6],
                total=[say("صافي الفرق", "Net difference"), *[None] * 5, c.net_value] if c.lines else None,
                note=self._currency_note(c.unpriced_differences))],
            self._brand(c.hospital.id), landscape=True)
