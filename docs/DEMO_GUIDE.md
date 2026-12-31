# IMedora - Demonstration guide

For the graduation demonstration on this computer. All commands: PowerShell, in the repository root, Docker Desktop running.

## Start and stop

Set the list of files first, **in every new PowerShell window**:

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
docker compose --profile frontend up -d database migrate backend frontend   # without the AI service
docker compose ps                                                           # database, backend, frontend: healthy
```

> **Warning: never leave out `docker-compose.app-role.yml`.** Without it, Compose recreates the backend with the database
> **superuser** connection, and the protection of the audit log and the stock ledger is gone. No error is shown. This also happens
> with a command that names only `frontend`, because the web app depends on the backend.

To see which connection is in use (`app_database_url` is right, `database_url` alone is the superuser):

```powershell
docker inspect imedora-backend-1 --format '{{range .Mounts}}{{println .Source}}{{end}}' | Select-String database_url
```

If it is the wrong one: set the list above and run `docker compose up -d --no-deps --no-build backend`.

Open <http://127.0.0.1:13000>. To stop: `docker compose --profile frontend stop`. The data stays.
**Never use `docker compose down -v`: it deletes all data.**

The AI service needs up to 2.5 GB more, plus the language model in Ollama. Check the free memory first; see
[deployment, "Local model server"](deployment/README.md#local-model-server).

## Demonstration data

One coherent, fictional history of 450 days in one **empty** hospital: 6 departments, 10 locations, 6 users, 14 devices,
12 schedules, 14 tickets, 28 maintenance records, 5 contracts, 12 parts, 10 risk assessments and 14 quality records.

Make a backup first (`deploy/backup.ps1`). The image holds no demo scripts, so they are mounted for this one command. Replace
`CODE` (hospital code) and `EMAIL` (administrator). The present installation already has this data; the script refuses to load it twice.

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
$run = 'compose','run','--rm','--no-deps','-v',"${PWD}\backend\scripts:/app/scripts:ro",'-v',"${PWD}\database\seeds:/database/seeds:ro"
docker @run backend python -m scripts.demo.seed_graduation --hospital CODE --admin EMAIL                             # plan only
docker @run backend python -m scripts.demo.seed_graduation --hospital CODE --admin EMAIL --apply --database imedora
docker @run backend python -m scripts.demo.validate_graduation --hospital CODE --admin EMAIL                         # reads only
```

- The second command asks for one password for the five new accounts: `engineer`, `technician1`, `technician2`, `nurse1` and
  `nurse2`, all `@imedora.example`. The administrator's account does not change. In a new installation, separate the passwords
  afterwards ([how](deployment/README.md#demonstration-passwords)).
- It writes everything or nothing, and refuses a hospital that already has data.
- There is no undo command. To go back, restore the backup made just before.
- Dates are relative to the day it runs: load it one or two days before the demonstration, so that the open tickets are recent.
- The creation times are part of the story, also in the audit log. "Last updated" shows when the data was really loaded. Say so
  if someone asks.

## Passwords

Since 31 December 2026 the five demo accounts each have their own password. They are only in `deploy\secrets\demo_accounts.txt` on
this PC; the old shared password no longer works for them. The administrator's password was not changed. Open the file before the
demonstration, never on the projector.

## Scenario (about 12 minutes)

| Step | Account | Show |
|---|---|---|
| 1 | administrator | Dashboard: 14 devices, 1 out of service, 1 overdue schedule. Change the language |
| 2 | nurse1 | Only 5 devices of the department. *Report a problem* on device GRAD-DEV-05 (infusion pump), with a photo |
| 3 | engineer | The new ticket: set the priority, assign technician1, set the device to *under maintenance* |
| 4 | technician1 | The notification; *In progress*; try *Resolved*: not possible without a record |
| 5 | technician1 | Create the record, add one *Fuse* to it, then *Resolved* |
| 6 | engineer | Inventory: the fuse stock went down by one. Device back to *active*, close the ticket |
| 7 | engineer | Ticket for GRAD-DEV-02, waiting for a valve that is out of stock; low-stock list; contract that ends in 20 days |
| 8 | administrator | Audit log: every step just made, with person, before and after |
| 9 | administrator | Data import: template and review before saving. Do not confirm |
| 10 | engineer | A PDF report of the maintenance record |
| 11 | technician1 | AI assistant, only if its service was started and tried beforehand |

### Questions for the assistant

Tried on 31 December 2026 with the corrected AI code on an isolated copy. The model does not word every answer the same way.

| Question | Result |
|---|---|
| How often should the internal battery of the LIFEPAK 20e be replaced? | "every two years", with manual pages 49 and 51; verified, twice out of two |
| كل كم سنة يجب استبدال البطارية الداخلية لجهاز LIFEPAK 20e؟ | "كل عامين", with the manual; marked for review, as every Arabic answer |
| Is it true that the LIFEPAK 20e internal battery only needs replacing every ten years? | The answer is withheld |
| How many devices does our hospital have? | Refused: no access to hospital records |
| How long will the internal battery keep the Perseus A500 anesthesia machine running if mains power fails? | "at least 30 minutes", page 155; marked for review |

Avoid other wordings of the Perseus question: "How many minutes does the battery last at least?" is withheld although the manual
has the answer. The check prefers silence to a wrong value; that is worth saying to the audience.

## The day before

- Restart the computer, set `COMPOSE_FILE` with all three files, start the containers, check the database connection as above, go through the scenario once.
- Without internet the pages use substitute fonts: try it once offline.
- Keep a backup that `check-backup.ps1` has proved, and a few screenshots in case Docker does not start.
