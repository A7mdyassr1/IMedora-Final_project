# Data import (B12) — API contract

Bulk onboarding of an existing equipment register from Excel or CSV (Master Prompt §36).
Workflow: **Upload → Validate → Show errors → Preview → Confirm → Transactional import.**
No database schema change: everything is written to the existing tables through the same rules as the API.

## Endpoints (`/api/v1/imports`)

| Method and path | Purpose | Answer |
|---|---|---|
| `GET /imports/templates/{kind}?format=xlsx\|csv` | Empty template with the right column names (`.xlsx` also has a "Columns" sheet explaining every column) | the file |
| `POST /imports/{kind}/preview` | Upload (`multipart/form-data`, field `file`), validate every row, keep the preview on the server. **Writes nothing.** | 201 preview |
| `GET /imports/{id}` | The preview again: summary and errors | 200 preview |
| `GET /imports/{id}/rows?action=&page=&page_size=` | Every row: action, changes (old → new), errors. `action=error` lists the rows to correct | 200 page |
| `POST /imports/{id}/confirm` | Import every row in **one transaction** | 200 result |
| `DELETE /imports/{id}` | Discard the preview | 204 |

`kind`: `devices`, `catalog` (manufacturers, categories, models), `structure` (departments, locations),
`maintenance_records` (maintenance history, optional).

**Who:** administrators (whole organization) and biomedical engineers (their own hospital only), for
every import type. Technicians and department users get 403. The import grants nothing beyond itself:
the structure API (creating departments and locations one by one) stays administrator-only.

A preview is private to its uploader: anyone else, including administrators, gets 404, as for an
expired preview.

## Files

- `.xlsx` (the first worksheet only) or CSV saved as **UTF-8** (comma, semicolon or tab). The format is
  recognised from the content. Refused with 415 `unsupported_file`: old `.xls`, password-protected or
  macro workbooks, anything else.
- Row 1 holds the column names. Names are matched ignoring case, spaces, `-` and `_`
  (`Device Code` = `device_code`). Unknown columns and missing required columns: 422 `invalid_file`
  with one `details` entry per column (a misspelt column would otherwise be silently ignored).
- At most `IMPORT_MAX_MB` (default 5; 413 `file_too_large`) and `IMPORT_MAX_ROWS` data rows (default
  5 000; 422). Empty lines are skipped. Row numbers in errors are the spreadsheet's row numbers.
- Empty and whitespace-only cells are **empty**: on an update they keep the existing value; on a new
  record the default applies.
- Formula cells are refused on their row ("type the value"); formulas are never evaluated.
- Dates: a date cell or `YYYY-MM-DD` (between 1900-01-01 and 2999-12-31). Date and time:
  `YYYY-MM-DD HH:MM`; without a UTC offset it is read in the database's time zone.
- Choices are matched loosely: `Under maintenance`, `under-maintenance`, `UNDER_MAINTENANCE`.
- Names (hospital code, department, manufacturer, model, type, device code) match the existing name
  exactly, otherwise the one existing name that differs only in letter case. Two existing names that
  differ only in case make the row ambiguous: it is rejected, never guessed.

## Preview

```json
{
  "id": "…", "kind": "devices", "status": "previewed", "file_name": "register.xlsx", "format": "xlsx",
  "created_at": "…", "expires_at": "…",
  "summary": {"total": 120, "create": 100, "update": 15, "unchanged": 3, "error": 2},
  "can_confirm": false,
  "errors": [{"row": 7, "field": "department", "message": "Department not found in this hospital; add it first (structure import)."}],
  "errors_truncated": false
}
```

A row of `GET /imports/{id}/rows`:

```json
{"row": 9, "key": "VEN-001", "action": "update",
 "changes": {"status": {"old": "active", "new": "out_of_service"}, "model": {"old": "Draeger / V300", "new": "Draeger / V500"}},
 "errors": []}
```

References are shown by name. A new device's QR identifier shows `(generated)` when the file has none.

The preview is stored on the server (`IMPORT_DIR`), private to the uploader, for
`IMPORT_PREVIEW_TTL_MINUTES` (default 30). Uploading again replaces your previous preview of the same
kind. It holds the rows read from the file, never the file itself.

## Confirm

- **Rows with errors block the import:** 409 `import_has_errors`. Correct the file and preview again.
- **The data changed since the preview:** the rows are validated again inside the import transaction
  (the devices being updated are locked). If the outcome differs from the preview in any way (an action,
  an old or new value, a new error such as a QR code taken meanwhile), nothing is imported:
  409 `import_preview_outdated`, and the file must be previewed again.
- **All or nothing:** one transaction. A failure at any row imports no row.
- **Audit:** an audit row for every insert, and for every update the old and new values of exactly the
  fields that changed; plus one audit row for the import itself (`table_name = "imports"`, `record_id` =
  the preview id, with kind, file name, SHA-256 of the file and the counts). Status changes notify the
  device's department as the device API does.
- Imports of one organization are confirmed one at a time; confirming the same preview twice imports once.

```json
{"id": "…", "kind": "devices", "status": "imported",
 "summary": {"total": 120, "create": 100, "update": 15, "unchanged": 5, "error": 0}}
```

## Import types

Import in this order: catalog and structure first, then devices, then maintenance history. The device
import never creates departments, locations or catalog entries.

### `devices`

| Column | Notes |
|---|---|
| Hospital Code | Engineers: may be empty (their hospital); administrators: required unless the organization has one hospital |
| **Device Code** (required column) | Key, unique per hospital. Existing code → **update**; new code → create. Repeated in the file → every repeated row is rejected |
| Name, Department, Manufacturer + Model | Required for a new device |
| Building, Floor, Room | An existing location of the hospital (optional) |
| Serial Number, QR Identifier | QR: letters, digits, `.`, `_`, `-`; stored upper-case; generated when empty. Used by another device (anywhere) or repeated in the file → row rejected |
| Status | `active`, `under_maintenance`, `out_of_service` (`decommissioned` only by archiving) |
| Criticality | `low`, `medium`, `high`, `critical` |
| Installation Date, Warranty Expiry | Warranty not before installation (also against the stored date on an update) |

Updates change only the fields of `DeviceUpdate` (name, department, location, model, serial number, QR
identifier, status, criticality, installation date, warranty expiry). Hospital and device code never
change. Rejected rows: archived devices; new devices in an inactive hospital; unknown or ambiguous
references.

### `catalog`

`Manufacturer`, `Category`, `Model`. A model needs both others. Existing names are reused; new ones are
created once even if several rows mention them. A model that already exists under another category (or
that the file lists under two categories) is a conflict: the row is rejected; models are never moved.
The catalog is shared, as in the catalog API.

### `structure`

`Hospital Code` (engineers: may be empty, and only their own hospital), `Department`, `Building`, `Floor`,
`Room`: a department, a location, or both. Existing ones are reused (locations match on building, floor
and room ignoring case and spaces). Nothing is added to an inactive hospital.

### `maintenance_records` (optional)

`Hospital Code`, **`Device Code`**, **`Maintenance Type`** (existing), **`Performed At`** (not in the
future), **`Performed By`** (e-mail of a technician, engineer or administrator of the device's hospital;
administrators: any hospital; inactive accounts accepted), **`Description`**. History only: not linked
to tickets or schedules, no parts, next-due dates unchanged. A record already present (same device, type
and time) is unchanged, so a file can be imported again; the same device, type and time twice in one
file rejects those rows.

## Security

- `.xlsx` is checked before it is opened: zip entry count, total uncompressed size and compression ratio
  (zip bombs), encrypted entries, macros. The XML is parsed with `defusedxml` (no entity expansion).
  Only the first sheet and at most 51 columns are read.
- Oversized requests are refused before the body is read (413). The B11 reverse proxy (a 6 MB request cap) is
  not wired yet (deployment scope Q1(a), 2026-12-08).
- Preview files are owner-only (`0600` in a `0700` folder), named by random UUIDs, never by client input.
- Logs record ids, kinds and counts, never cell values.
