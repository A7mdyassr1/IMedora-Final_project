"""Data import (B12, Master Prompt §36): Upload -> Validate -> Show errors -> Preview -> Confirm ->
Transactional import. See app/services/imports/service.py for the workflow and the import types'
modules for their rules."""
from enum import StrEnum
from typing import Dict

from app.services.imports.base import Importer
from app.services.imports.catalog import CatalogImporter
from app.services.imports.devices import DeviceImporter
from app.services.imports.maintenance import MaintenanceHistoryImporter
from app.services.imports.structure import StructureImporter


class ImportKind(StrEnum):
    DEVICES = "devices"
    CATALOG = "catalog"
    STRUCTURE = "structure"
    MAINTENANCE_RECORDS = "maintenance_records"


IMPORTERS: Dict[ImportKind, Importer] = {
    ImportKind.DEVICES: DeviceImporter(),
    ImportKind.CATALOG: CatalogImporter(),
    ImportKind.STRUCTURE: StructureImporter(),
    ImportKind.MAINTENANCE_RECORDS: MaintenanceHistoryImporter(),
}

assert all(IMPORTERS[k].kind == k.value for k in ImportKind)
