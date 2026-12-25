"""Python mirrors of the existing PostgreSQL enum types (values match exactly)."""
from enum import StrEnum


class DeviceStatus(StrEnum):
    ACTIVE = "active"
    UNDER_MAINTENANCE = "under_maintenance"
    OUT_OF_SERVICE = "out_of_service"
    DECOMMISSIONED = "decommissioned"


class Criticality(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class QARecordType(StrEnum):
    """Mirror of the PostgreSQL `qa_record_type` enum (migration 0004), in database order (B6)."""
    INSPECTION = "inspection"
    CALIBRATION = "calibration"
    COMPLIANCE = "compliance"


class QAStatus(StrEnum):
    """Mirror of the PostgreSQL `qa_status` enum (migration 0004), in database order (B6)."""
    PASS = "pass"
    FAIL = "fail"
    PENDING = "pending"


class ContractType(StrEnum):
    """Mirror of the PostgreSQL `contract_type` enum (migration 0009), in database order."""
    FULL_SERVICE = "full_service"
    PREVENTIVE_ONLY = "preventive_only"
    LABOUR_ONLY = "labour_only"
    WARRANTY = "warranty"


class AuditAction(StrEnum):
    """Mirror of the PostgreSQL `audit_action` enum (migration 0005)."""
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"


class TicketStatus(StrEnum):
    """Mirror of the PostgreSQL `ticket_status` enum (migration 0002), in database order."""
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    WAITING_FOR_PARTS = "waiting_for_parts"
    RESOLVED = "resolved"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class TicketPriority(StrEnum):
    """Mirror of the PostgreSQL `ticket_priority` enum (migration 0002). Database order is
    low < medium < high < critical, so ORDER BY priority sorts by urgency."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class StockStatus(StrEnum):
    """State of a stock row, calculated from its quantity and minimum (not a database type). The web app's names are in
    frontend/src/types/inventory.types.ts."""
    AVAILABLE = "available"
    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"
