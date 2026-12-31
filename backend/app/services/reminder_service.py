"""Maintenance and QA reminders (B13; Master Prompt §24: maintenance due, QA / calibration due).

Run by `python -m scripts.run_reminders` (once, or in a loop by the compose `reminders` service). One
run looks at every organization and sends, through Notifier.reminder:

- maintenance_due: every ACTIVE maintenance schedule whose next_due_date is at most REMINDER_DAYS_AHEAD
  days away ("due on ...") or already past ("overdue since ...");
- qa_due: per device and QA record type, the LATEST record (as the QA due list, D15) whose next_due_date
  is within the same window or past;
- contract_expiring / contract_expired: every contract that entered its own renewal notice period, and every
  contract that ended in the last CONTRACT_ENDED_DAYS days - to administrators and the hospital's engineers.

Archived devices and inactive hospitals are skipped (Decision 6). Recipients: the engineers and
technicians of the device's hospital. Dates are the database's dates (current_date).

Idempotent: a reminder's text names the device, the work and the due date, and each user receives a
given text once. Running the job again - or twice at the same time (a transaction-level advisory lock
makes the second run wait and then find everything sent) - sends nothing new. Everything a run sends is
committed together, with an audit row per notification (no acting user: the system).
"""
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.contract_status import ContractStatus, status_sql
from app.models.contract import MaintenanceContract
from app.models.device import Device
from app.models.hospital import Hospital
from app.models.maintenance import MaintenanceSchedule
from app.models.qa import QARecord
from app.services.audit_service import AuditService
from app.services.notification_service import CONTRACT_EXPIRED, CONTRACT_EXPIRING, MAINTENANCE_DUE, QA_DUE, Notifier, _device_label

logger = logging.getLogger(__name__)

CONTRACT_ENDED_DAYS = 30  # older endings are not announced when the job runs for the first time
LOCK_KEY = 0x494D_4544_5245_4D44  # "IMEDREMD" (fits PostgreSQL's bigint): one reminders run at a time


@dataclass
class ReminderResult:
    today: date
    maintenance_items: int = 0
    qa_items: int = 0
    contract_items: int = 0
    notifications: int = 0


def _when(due: date, today: date) -> tuple:
    """(stage for the title, phrase for the text)."""
    if due < today:
        return "overdue", f"was due on {due.isoformat()} and is overdue"
    return "due", f"is due on {due.isoformat()}"


class ReminderService:
    def __init__(self, db: Session):
        self.db = db
        self.notify = Notifier(db, AuditService(db))

    def _live(self):
        return (Device.deleted_at.is_(None), Hospital.is_active.is_(True))

    def run(self, days_ahead: int, today: Optional[date] = None, dry_run: bool = False) -> ReminderResult:
        self.db.execute(select(func.pg_advisory_xact_lock(LOCK_KEY)))
        today = today or self.db.scalar(select(func.current_date()))
        until = today + timedelta(days=days_ahead)
        result = ReminderResult(today=today)

        schedules = self.db.scalars(
            select(MaintenanceSchedule).join(Device, Device.id == MaintenanceSchedule.device_id)
            .join(Hospital, Hospital.id == Device.hospital_id)
            .where(MaintenanceSchedule.is_active.is_(True), MaintenanceSchedule.next_due_date <= until, *self._live())
            .order_by(MaintenanceSchedule.next_due_date, MaintenanceSchedule.id)).all()
        for s in schedules:
            stage, phrase = _when(s.next_due_date, today)
            result.maintenance_items += 1
            if not dry_run:
                result.notifications += self.notify.reminder(
                    s.device, MAINTENANCE_DUE, f"Maintenance {stage}",
                    f"{s.maintenance_type.name} of {_device_label(s.device)} {phrase}.")

        latest = (select(QARecord.id).ext(distinct_on(QARecord.device_id, QARecord.record_type))
                  .order_by(QARecord.device_id, QARecord.record_type, QARecord.performed_at.desc(),
                            QARecord.created_at.desc(), QARecord.id.desc()))
        records = self.db.scalars(
            select(QARecord).join(Device, Device.id == QARecord.device_id).join(Hospital, Hospital.id == Device.hospital_id)
            .where(QARecord.id.in_(latest), QARecord.next_due_date.is_not(None), QARecord.next_due_date <= until,
                   *self._live())
            .order_by(QARecord.next_due_date, QARecord.id)).all()
        for r in records:
            stage, phrase = _when(r.next_due_date, today)
            kind = r.record_type.value
            result.qa_items += 1
            if not dry_run:
                result.notifications += self.notify.reminder(
                    r.device, QA_DUE, f"{kind.capitalize()} {stage}",
                    f"The {kind} of {_device_label(r.device)} {phrase}.")

        status = status_sql(today)
        contracts = self.db.execute(
            select(MaintenanceContract, status).join(Hospital, Hospital.id == MaintenanceContract.hospital_id)
            .where(Hospital.is_active.is_(True), or_(
                status == ContractStatus.EXPIRING_SOON.value,
                (status == ContractStatus.EXPIRED.value) & (MaintenanceContract.end_date >= today - timedelta(days=CONTRACT_ENDED_DAYS))))
            .order_by(MaintenanceContract.end_date, MaintenanceContract.id)).all()
        for c, state in contracts:
            result.contract_items += 1
            if not dry_run:
                ended = state == ContractStatus.EXPIRED.value
                result.notifications += self.notify.contract_reminder(
                    c, CONTRACT_EXPIRED if ended else CONTRACT_EXPIRING,
                    "Maintenance contract ended" if ended else "Maintenance contract ends soon",
                    f"Contract {c.contract_number} ({c.title}) with {c.company.name_en or c.company.name_ar} at "
                    f"{c.hospital.name} {'ended' if ended else 'ends'} on {c.end_date.isoformat()}.")

        if dry_run:
            self.db.rollback()
        else:
            self.db.commit()
        logger.info("Reminders today=%s maintenance=%s qa=%s contracts=%s notifications=%s%s", today, result.maintenance_items,
                    result.qa_items, result.contract_items, result.notifications, " (dry run)" if dry_run else "")
        return result
