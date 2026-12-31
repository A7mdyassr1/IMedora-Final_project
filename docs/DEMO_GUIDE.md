# IMedora - Demonstration guide

For the graduation demonstration on this computer. All commands: PowerShell, in the repository root, Docker Desktop running.

## Start and stop

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml'
docker compose --profile frontend up -d database migrate backend frontend   # without the AI service
docker compose ps                                                           # database, backend, frontend: healthy
```

Open <http://127.0.0.1:13000>. To stop: `docker compose --profile frontend stop`. The data stays.
**Never use `docker compose down -v`: it deletes all data.**

The AI service needs up to 2.5 GB more, plus the language model in Ollama. Check the free memory first; see
[deployment, "Local model server"](deployment/README.md#local-model-server).

## Demonstration data

One coherent, fictional history of 450 days in one **empty** hospital: 6 departments, 10 locations, 6 users, 14 devices,
12 schedules, 14 tickets, 28 maintenance records, 5 contracts, 12 parts, 10 risk assessments and 14 quality records.

Make a backup first (`deploy/backup.ps1`). The image holds no demo scripts, so they are mounted for this one command. Replace
`CODE` (hospital code) and `EMAIL` (administrator):

```powershell
$run = 'compose','run','--rm','--no-deps','-v',"${PWD}\backend\scripts:/app/scripts:ro",'-v',"${PWD}\database\seeds:/database/seeds:ro"
docker @run backend python -m scripts.demo.seed_graduation --hospital CODE --admin EMAIL                             # plan only
docker @run backend python -m scripts.demo.seed_graduation --hospital CODE --admin EMAIL --apply --database imedora
docker @run backend python -m scripts.demo.validate_graduation --hospital CODE --admin EMAIL                         # reads only
```

- The second command asks for one password for the five new accounts: `engineer`, `technician1`, `technician2`, `nurse1` and
  `nurse2`, all `@imedora.example`. The administrator's account does not change.
- It writes everything or nothing, and refuses a hospital that already has data.
- There is no undo command. To go back, restore the backup.
- Dates are relative to the day it runs: load it one or two days before the demonstration, so that the open tickets are recent.
- The creation times are part of the story, also in the audit log. "Last updated" shows when the data was really loaded. Say so
  if someone asks.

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

## The day before

- Restart the computer, start the containers, go through the scenario once.
- Without internet the pages use substitute fonts: try it once offline.
- Keep a backup that `check-backup.ps1` has proved, and a few screenshots in case Docker does not start.
