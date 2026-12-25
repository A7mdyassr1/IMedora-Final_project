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
from app.models.catalog import DeviceModel
from app.models.company import MaintenanceCompany
from app.models.department import Department
from app.models.device import Device
from app.models.hospital import Hospital
from app.models.maintenance import MaintenanceType
from app.models.organization import Organization
from app.models.report import IssuedReport
from app.models.ticket import MaintenanceTicket
from app.models.user import User
from app.repositories.analytics_repository import AnalyticsFilters
from app.repositories.contract_repository import ContractFilters
from app.repositories.maintenance_repository import RecordFilters, ScheduleFilters
from app.repositories.ticket_repository import TicketFilters
from app.schemas.contract import ContractResponse, sees_prices
from app.schemas.maintenance import MaintenanceRecordResponse
from app.schemas.report import ReportRequest
from app.schemas.ticket import TicketResponse
from app.services.analytics_service import AnalyticsService
from app.services.audit_service import AuditService
from app.services.contract_service import ContractService
from app.services.device_history import DeviceHistoryService
from app.services.logo_service import LogoService
from app.services.maintenance_service import MaintenanceService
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
            "tickets": self._tickets, "contract_performance": self._contract_performance, "contracts": self._contracts}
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
        join = self.say("، ", ", ").join
        for title, table, values in (
                (self.say("الحالة", "Status"), L.TICKET_STATUS, f.ticket_status), (self.say("الأولوية", "Priority"), L.LEVEL, f.priority),
                (self.say("الحالة", "Status"), L.CONTRACT_STATUS, f.contract_status),
                (self.say("نوع العقد", "Contract type"), L.CONTRACT_TYPE, [f.contract_type] if f.contract_type else None),
                (self.say("الحالة", "Status"), L.SCHEDULE_STATE, [f.schedule_state] if f.schedule_state else None)):
            if values:
                out.append((title, join(self.word(table, v) for v in values)))
        if f.assigned_to_me:
            out.append((self.say("المسند إليه", "Assigned to"), self.db.get(User, scope.user_id).full_name))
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
