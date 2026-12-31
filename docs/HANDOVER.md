# IMedora - handover

State of 31 December 2026. Module by module: [GRADUATION_STATUS.md](release/GRADUATION_STATUS.md).

## Architecture

```mermaid
flowchart LR
  B["Browser on this PC"] -->|"127.0.0.1:13000"| W["frontend: nginx, web app, request limits"]
  P["Phone, debug APK over USB"] --> W
  W -->|"/api"| A["backend: FastAPI, all access checks"]
  A --> D[("database: PostgreSQL 17")]
  A --> F[("attachments, avatars")]
  A -->|"signed single-use request"| I["ai: agents, document search, answer checks"]
  I --> X[("document index")]
  I --> O["Ollama on Windows, 127.0.0.1:11434"]
  U["Invited user"] -.->|"HTTPS, planned"| C["Cloudflare Access and Tunnel"] -.-> W
```

The assistant has no access to hospital records. The database and the AI service have no port on the PC.

## Where to find what

| Task | Instructions |
|---|---|
| Start and stop on this PC | [DEMO_GUIDE.md](DEMO_GUIDE.md) |
| Demonstration accounts | `engineer`, `nurse1`, `nurse2`, `technician1`, `technician2` `@imedora.example`. Each has its own password, only in `deploy\secrets\demo_accounts.txt` on the PC. The old shared one no longer works for them; the administrator's was not changed |
| Other devices, domain | [deployment](deployment/README.md#domain-cloudflare-tunnel) |
| Backup and restore | [deployment](deployment/README.md#backup-and-restore) |
| Restricted database role | [deployment](deployment/README.md#restricted-database-role) |
| Changing the demo passwords, undo | [deployment](deployment/README.md#demonstration-passwords) |
| Mobile application | [mobile/README.md](../mobile/README.md) |
| Problems | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Using the system | [USER_GUIDE.md](USER_GUIDE.md) |

**In every new PowerShell window, before any `docker compose` command:**

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
```

Without `docker-compose.app-role.yml` the backend returns to the database **superuser** connection, without any error.

**Never run `docker compose down -v`: it deletes all data.**

## Rollback

- **Web or AI container:** older images are kept as tags (`docker image ls`, tags `before-...`). Tag the older one as
  `imedora-frontend:latest` or `imedora-ai:local`, set `COMPOSE_FILE` as above, then `docker compose up -d --no-deps --no-build frontend` (or `ai`).
- **Restricted role, demo passwords, domain:** each section of the deployment guide ends with its way back.
- **Data:** restore a backup into an empty installation only. Current and proven: `D:\imedora\backups\docker\20261231-173350`
  ([steps](deployment/README.md#backup-and-restore)).

## What is what

| Implemented | In integration | Planned |
|---|---|---|
| Request limits, About picture, restricted database role, separate demo passwords | | |
| Devices, tickets, maintenance, parts, contracts, risk, quality, dashboards, import, audit log, QR, web in English and Arabic | Corrected AI answers (tested on an isolated copy; the running container has the old code) | Domain with Cloudflare; release APK (needs a signing key and the HTTPS address) |
| Mobile application, debug APK (not tried on a phone) | | AI access to hospital records, reminders in Docker, a pilot in a hospital |
