/// JSON bodies shaped exactly like the backend's responses at
/// feature/backend-final-jana @ 8193616 (schemas/auth.py,
/// core/exceptions.py). Replace with captured responses when a backend
/// runs (Checkpoint 1 manual verification).
library;

const engineerUserJson = '''
{
  "id": "6f1c2a1e-1111-4a3b-9c1d-000000000001",
  "organization_id": "6f1c2a1e-0000-4a3b-9c1d-000000000001",
  "email": "mona.adel@cmc.example",
  "full_name": "Mona Adel",
  "role": "biomedical_engineer",
  "hospital_id": "6f1c2a1e-2222-4a3b-9c1d-000000000001",
  "hospital_name": "Cairo Medical Center - Main Campus",
  "department_id": null,
  "department_name": null,
  "is_active": true,
  "created_at": "2026-11-20T09:15:00+02:00",
  "avatar_url": "/api/v1/auth/me/avatar?v=3"
}
''';

const loginResponseJson = '''
{
  "access_token": "header.payload.signature",
  "token": "header.payload.signature",
  "token_type": "bearer",
  "expires_in": 28800,
  "user": $engineerUserJson
}
''';

String errorJson(String code, String message, [String? details]) =>
    '{"error": {"code": "$code", "message": "$message"'
    '${details == null ? '' : ', "details": $details'}}}';

// ---- Devices (schemas/device.py) ----

const deviceFullJson = '''
{
  "id": "d-1",
  "organization_id": "o-1",
  "hospital_id": "h-1",
  "hospital_name": "Cairo Medical Center - Main Campus",
  "department_id": "dep-1",
  "department_name": "ICU",
  "category_name": "Ventilators",
  "manufacturer_name": "Draeger",
  "model_name": "Evita V500",
  "device_code": "ICU-VENT-001",
  "name": "ICU Ventilator 1",
  "serial_number": "SN-123",
  "qr_identifier": "QR-ICU-VENT-001",
  "location": "Bed 4",
  "status": "under_maintenance",
  "criticality": "critical",
  "current_risk_level": "high",
  "installation_date": "2024-01-10",
  "warranty_expiry": "2027-01-10",
  "next_maintenance_due_date": "2026-12-20",
  "is_archived": false
}
''';

/// What a department user gets for another department's device.
const deviceLimitedJson = '''
{
  "id": "d-2",
  "device_code": "LAB-CENT-002",
  "name": "Lab Centrifuge",
  "qr_identifier": "QR LAB/2",
  "department_name": "Laboratory",
  "status": "active",
  "is_archived": false,
  "access": "limited"
}
''';

String devicePageJson({int total = 1, int page = 1, int pageSize = 20}) =>
    '{"items": [$deviceFullJson], "total": $total, "page": $page, '
    '"page_size": $pageSize}';

// ---- Tickets (schemas/ticket.py) ----

const ticketDetailJson = '''
{
  "id": "t-1",
  "number": "TCK-2026-0042",
  "hospital_id": "h-1",
  "device": {"id": "d-1", "name": "ICU Ventilator 1", "device_code": "ICU-VENT-001", "department_name": "ICU"},
  "category": "Power issue",
  "description": "Does not turn on.",
  "priority": "high",
  "status": "open",
  "reported_by": {"id": "u-1", "name": "Sara Nabil", "role": "department_user"},
  "assignees": [],
  "created_at": "2026-12-01T10:00:00Z",
  "updated_at": "2026-12-01T10:00:00Z",
  "resolved_at": null,
  "is_deleted": false,
  "timeline": [
    {"kind": "status_change", "status": "open", "message": "Ticket reported", "actor": "Sara Nabil", "at": "2026-12-01T10:00:00Z"}
  ],
  "attachments": [
    {"id": "a-1", "file_name": "photo.jpg", "file_url": "/api/v1/attachments/a-1/file", "mime_type": "image/jpeg", "file_size_bytes": 2048, "uploaded_by": {"id": "u-1", "name": "Sara Nabil", "role": "department_user"}, "created_at": "2026-12-01T10:01:00Z"}
  ]
}
''';

const attachmentJson = '''
{"id": "a-2", "file_name": "p.jpg", "file_url": "/api/v1/attachments/a-2/file", "mime_type": "image/jpeg", "file_size_bytes": 10, "uploaded_by": {"id": "u-1", "name": "Sara Nabil", "role": "department_user"}, "created_at": "2026-12-01T10:02:00Z"}
''';
