# B13 — Staff lookup, documents, reminders, audit review

Closes the gaps of the comprehensive audit against the Master Prompt (§18–§19, §23, §24, §25). No database
schema change: everything uses the existing tables and columns.

## Assignable staff — `GET /api/v1/staff` (§18–§19)

The people a ticket can be assigned to, with their workload, so engineers no longer need the admin-only
user list to dispatch work.

| | |
|---|---|
| Who may ask | administrators (organization), biomedical engineers (own hospital); others 403 |
| Who is listed | active technicians and biomedical engineers — exactly whom `POST /tickets/{id}/assignments` accepts |
| Filters | `hospital_id` (pass the ticket's hospital; narrows, never widens), `role` (`technician`, `biomedical_engineer`), `q` (name or e-mail), `sort=name` (default) or `workload` (least busy first), `page`, `page_size` |
| Item | `id`, `full_name`, `email`, `role`, `hospital_id`, `hospital_name`, `department_id`, `department_name`, `open_assignments` |

`open_assignments`: active assignments on tickets that are not deleted, resolved, closed or cancelled.

## Device and maintenance-record documents (§23)

| Method and path | Who | |
|---|---|---|
| `POST /devices/{id}/attachments` | administrators, engineers of the device's hospital | manuals, certificates, labels |
| `GET /devices/{id}/attachments` | everyone who sees the device (incl. its department's users) | oldest first |
| `POST /maintenance-records/{id}/attachments` | administrators, the hospital's engineers, the person who did the work | service reports |
| `GET /maintenance-records/{id}/attachments` | staff who see the record | oldest first |
| `GET /attachments/{id}` | as the parent | images inline; documents as downloads |
| `DELETE /attachments/{id}` | administrators; engineers of the hospital; the performer, for record documents they added | 204 |

- `multipart/form-data`, field `file`: **PDF** or **JPEG / PNG**, recognised from the content. Images are
  cleaned as ticket photos (metadata removed). PDFs must be complete (`%PDF-` … `%%EOF`), unencrypted and
  without active content: JavaScript, launch actions, embedded files, rich media, XFA, submit/import
  actions, jumps to other files — also when hidden with `#xx` escapes or inside compressed streams.
  Otherwise 415 `unsupported_file`.
- At most `MAX_UPLOAD_MB` (413), at most 20 documents per device and per record (409
  `attachment_limit_reached`, counted under the parent's row lock). Not on archived devices or in inactive
  hospitals (400); administrators may still delete.
- The response is the ticket-photo shape (`AttachmentResponse`): `id`, `file_name`, `mime_type`,
  `file_size_bytes`, `file_url` (the API download path), `uploaded_by`, `created_at`. Every upload and
  deletion is audited.

## Notifications (§24)

| Type | When | Recipients |
|---|---|---|
| `risk_level_changed` | a risk assessment (new or corrected) changes the device's current risk level; sent in the same transaction | engineers and technicians of the device's hospital, not the assessor |
| `maintenance_due` | an active schedule is due within `REMINDER_DAYS_AHEAD` days (default 7), and again once overdue | engineers and technicians of the device's hospital |
| `qa_due` | the latest QA record of a device and type (inspection, calibration, compliance) is due within the window, and again once overdue | same |

Reminders come from `python -m scripts.run_reminders` (`--dry-run`, `--days-ahead N`), which the compose
`reminders` service runs every `REMINDER_INTERVAL_MINUTES`. Each reminder text (device, work, due date,
due/overdue) reaches each user once, read or not; a run and a parallel run cannot double-send (advisory
lock). Archived devices and inactive hospitals are skipped. Notifications are in-app only.

## Audit review — `GET /api/v1/audit-logs`, `GET /api/v1/audit-logs/{id}` (§25)

Administrators only (others 403), own organization only (another organization's entry is 404). Read-only:
there is no endpoint that changes the log, and the database role cannot (B11).

Filters: `table_name`, `record_id` (one record's history), `user_id` (one person's actions), `action`
(`insert`, `update`, `delete`), `created_from` (inclusive) and `created_to` (exclusive), paginated, newest
first. Item: `id`, `table_name`, `record_id`, `action`, `user_id`, `user_name`, `user_email`, `old_values`,
`new_values`, `created_at`. Audit rows never contain passwords, tokens or secrets.

## API documentation switch

`API_DOCS_ENABLED=false` removes `/docs`, `/redoc` and `/openapi.json`. Default `true` (unchanged).
