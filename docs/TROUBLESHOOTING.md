# IMedora - troubleshooting

PowerShell, in the repository root. Set `COMPOSE_FILE` with all three files first ([why](DEMO_GUIDE.md#start-and-stop)). Looking is
always safe:

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
docker compose ps
docker compose logs --tail 50 backend
Invoke-RestMethod http://127.0.0.1:13000/api/v1/health    # web app and API
Invoke-RestMethod http://127.0.0.1:18000/health/db        # database
```

| What you see | Cause and remedy |
|---|---|
| The page does not open | Docker Desktop is not running, or `frontend` is stopped. Start Docker, wait a minute, `docker compose ps` |
| "The server could not be reached" | `backend` is not healthy: read its log. After a start it needs up to 40 seconds |
| "Too many requests" at sign-in (429) | More than about 10 attempts in a minute from one address. Wait one minute |
| Sign-in refused with the right password | The five demo accounts have separate passwords since 31 December 2026, the old shared one is refused: use `deploy\secrets\demo_accounts.txt`. An administrator can set a new one under *Users* |
| Everybody was signed out | A changed password ends all sessions of that account |
| "permission denied for table ..." in the backend log | A migration added a table: run `deploy/restrict-database-role.ps1` again |
| The backend uses the superuser again (`database_url` in the check of [DEMO_GUIDE.md](DEMO_GUIDE.md#start-and-stop)) | A command ran without `docker-compose.app-role.yml`. Set the complete list, then `docker compose up -d --no-deps --no-build backend` |
| The backend does not start after a Compose command | `COMPOSE_FILE` lacks an add-on that was in use, or names one that was not prepared. Check it with `docker compose config --quiet` |
| "The assistant has no access to live hospital records" | Intended. It answers from manuals and general knowledge only |
| "The AI assistant is not available right now" | `ai` or Ollama is not running, or memory is short. It needs at least 5 GB free before the start. Everything else works without it |
| An answer was withheld | The check could not confirm it. Ask with other words, or use the manual |
| Phone: no connection over USB | Repeat `adb reverse tcp:13000 tcp:13000`: it is lost when the cable is pulled |
| The site is offline for invited people | The PC sleeps, or the tunnel is stopped: it does not start by itself |

**Do not** try to repair anything with `docker compose down -v`, `docker volume rm` or `docker system prune --volumes`: they delete
the data. If a change made things worse, go back one step: [HANDOVER.md](HANDOVER.md#rollback).
