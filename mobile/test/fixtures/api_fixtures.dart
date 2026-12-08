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
