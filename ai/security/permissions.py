"""Permission model (Phase AI-9).

Permissions are explicit codes, never inferred from role names. They are derived
from what the existing AI tools actually do - every tool is read-only, so every
permission is a read permission. No write, admin or platform operations exist in
the AI subsystem yet, so none are defined.

Levels:
  HOSPITAL      - held per hospital in AuthContext.hospitals[*].permissions
  ORGANIZATION  - held once in AuthContext.organization_permissions
  PLATFORM      - held in AuthContext.platform_permissions (none defined: no AI tool
                  operates at platform level, and a platform role grants NO hospital data)
"""
from enum import Enum


class Scope(str, Enum):
    PLATFORM = "PLATFORM"
    ORGANIZATION = "ORGANIZATION"
    HOSPITAL = "HOSPITAL"
    MULTI_HOSPITAL = "MULTI_HOSPITAL"


# Hospital-level (per hospital grant) - one per tool category
DEVICE_READ = "device:read"
MAINTENANCE_READ = "maintenance:read"
TICKET_READ = "ticket:read"
RISK_READ = "risk:read"
QA_READ = "qa:read"
INVENTORY_READ = "inventory:read"
ANALYTICS_READ = "analytics:read"

# Organization-level
KNOWLEDGE_READ = "knowledge:read"      # curated general device knowledge (not tenant data)
DOCUMENTS_READ = "documents:read"      # indexed manuals / SOPs (not tenant-scoped yet - see limitations)
CROSS_HOSPITAL_READ = "cross_hospital:read"  # explicit capability to run one query across several hospitals
INSTRUCTIONS_PROOFREAD = "instructions:proofread"  # Arabic Proofreading Agent (ARCH-1): reads only the P18 reviewer
                                                   # instructions; no tenant data. Not granted by the backend yet.

HOSPITAL_PERMISSIONS = frozenset({
    DEVICE_READ, MAINTENANCE_READ, TICKET_READ, RISK_READ, QA_READ, INVENTORY_READ, ANALYTICS_READ,
})
ORGANIZATION_PERMISSIONS = frozenset({KNOWLEDGE_READ, DOCUMENTS_READ, CROSS_HOSPITAL_READ, INSTRUCTIONS_PROOFREAD})
PLATFORM_PERMISSIONS: frozenset = frozenset()

# platform_role values: only the role the approved architecture defines.
PLATFORM_ROLES = ("none", "platform_owner")
