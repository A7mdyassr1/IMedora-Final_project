# API Documentation

This folder will contain API contract documentation for IMedora's backend, including:

- Endpoint listings per domain (auth, users, hospitals, departments, devices, maintenance, tickets, parts, reports, risk management, quality assurance, AI assistant)
- Request/response schemas
- Authentication and authorization requirements
- Versioning strategy

Written so far:

- [`mobile-contract.md`](mobile-contract.md): what the Flutter app calls and how each response field maps to its Dart models (B8; `/ai/chat` added in B9).
- [`mobile-integration-status.md`](mobile-integration-status.md): the Flutter integration plan and the AI backend
  handoff of 2026-12-10, covering auth, chat request/response, UI states, Arabic/RTL, and what is not validated yet.
- [`ai-service-contract.md`](ai-service-contract.md): the backend ↔ AI service interface behind `/ai/chat` (B9; implemented on both sides). §7 is the AI service's own HTTP reference: endpoints, statuses and error codes, ids, timeouts, synthetic examples.
- [`analytics.md`](analytics.md): the dashboard & analytics endpoints `/analytics/*`: access, filters, metric rules, trends (B10).
- [`staff-documents-reminders-audit.md`](staff-documents-reminders-audit.md): assignable staff `/staff`, device and maintenance-record documents, risk-change and due reminders, audit review `/audit-logs` (B13).
- [`imports.md`](imports.md): Excel / CSV data import `/imports/*`: files, preview, confirmation, the four import types (B12).
- [`avatars.md`](avatars.md): your own profile picture `/auth/me/avatar` and `avatar_url` on `/auth/me` (B14).

The full, always-current endpoint reference is the backend's OpenAPI page, `/docs`, on a running server.
