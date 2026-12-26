# Import every model so SQLAlchemy can resolve all ForeignKey/relationship targets.
from app.models.attachment import Attachment
from app.models.audit_log import AuditLog
from app.models.base import Base
from app.models.catalog import DeviceCategory, DeviceModel, Manufacturer
from app.models.company import MaintenanceCompany
from app.models.contract import ContractAmendment, ContractDevice, ContractProtocolTemplate, MaintenanceContract
from app.models.department import Department
from app.models.device import Device
from app.models.hospital import Hospital
from app.models.location import Location
from app.models.maintenance import MaintenanceRecord, MaintenanceSchedule, MaintenanceType
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.part import (
    MaintenancePart, Part, PartDeviceModel, PartInventory, PartPhoto, StockCount, StockCountLine, StockMovement,
)
from app.models.qa import QARecord
from app.models.report import IssuedReport
from app.models.risk import RiskAssessment
from app.models.role import Role
from app.models.ticket import MaintenanceTicket, TicketAssignment
from app.models.user import User

__all__ = [
    "Attachment", "AuditLog", "Base", "ContractAmendment", "ContractDevice", "ContractProtocolTemplate", "Department", "Device", "DeviceCategory", "DeviceModel", "Hospital", "IssuedReport",
    "Location", "MaintenanceCompany", "MaintenanceContract", "MaintenancePart", "MaintenanceRecord", "MaintenanceSchedule", "MaintenanceTicket", "MaintenanceType", "Manufacturer",
    "Notification", "Organization", "Part", "PartDeviceModel", "PartInventory", "PartPhoto", "QARecord", "RiskAssessment", "Role", "StockCount", "StockCountLine", "StockMovement", "TicketAssignment",
    "User",
]
