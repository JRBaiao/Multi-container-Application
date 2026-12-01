# TaskFlow: Multi-Container Task Management Dashboard

TaskFlow is a full-stack task manager built to show how **multiple Docker containers work together under Docker Compose**. A Python **Flask** REST API and a **MySQL** database run in separate containers. They talk over a private Docker network, and a single command starts both.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask)
![MySQL](https://img.shields.io/badge/MySQL-8.4-4479A1?logo=mysql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker%20Compose-v2-2496ED?logo=docker&logoColor=white)
![Chart.js](https://img.shields.io/badge/Chart.js-4.4-FF6384?logo=chartdotjs&logoColor=white)

![TaskFlow dashboard in light mode](docs/screenshots/dashboard-light.png)

> **Scope:** this project is for local development and learning. It follows basic security practices but is **not** hardened for public production deployment.

---

## Table of contents

1. [Project objectives](#project-objectives)
2. [Features](#features)
3. [Architecture](#architecture)
4. [Technology stack](#technology-stack)
5. [Project structure](#project-structure)
6. [Installation (step by step)](#installation-step-by-step)
7. [Managing the containers](#managing-the-containers)
8. [REST API reference](#rest-api-reference)
9. [Testing](#testing)
10. [Verifying database persistence](#verifying-database-persistence)
11. [Troubleshooting](#troubleshooting)
12. [Security considerations](#security-considerations)
13. [Lessons learned](#lessons-learned)
14. [Possible improvements](#possible-improvements)

---

## Project objectives

- Run an application as **two independent containers**: one for the app and one for the database.
- Connect them through a **dedicated internal Docker network**, using service names as hostnames.
- Keep data safe across restarts with a **named Docker volume**.
- Start the app only after the database is ready, using **health checks** and `depends_on: condition: service_healthy`.
- Build a clean **REST API** with validation, proper status codes and parameterized SQL.
- Provide a modern, responsive **dashboard** using only HTML, CSS and vanilla JavaScript.

## Features

**Task management**
- Create, edit and delete tasks with a title, description, status, priority and due date.
- Status: **Pending**, **In progress** or **Completed**. You can change it inline from the table.
- Priority: **Low**, **Medium** or **High**.
- Search by title or description, filter by status, priority or "overdue only", and sort by six criteria.

**Dashboard**
- KPI cards for total, completed (with completion rate), pending and overdue tasks. Click a card to filter the table.
- A doughnut chart of tasks by status and a bar chart of tasks by priority (Chart.js).
- A recent activity feed, stored in its own `activity_log` table.
- Statistics refresh right after every change, and the whole dashboard refreshes every 30 seconds.
- Success and error toast notifications, and inline form validation messages.
- A collapsible sidebar, a top navigation bar, light and dark mode (saved per browser) and a live MySQL connection indicator.
- Responsive layout: on phones the table turns into a stack of cards and the sidebar becomes an off-canvas menu.
- Keyboard shortcuts: <kbd>/</kbd> focuses search and <kbd>N</kbd> opens a new task.

| Dark mode | Create / edit modal |
|-----------|---------------------|
| ![Dark mode](docs/screenshots/dashboard-dark.png) | ![Task modal with validation](docs/screenshots/task-modal.png) |

---

## Architecture

```mermaid
flowchart LR
    user["👤 Browser<br/>(HTML · CSS · JS · Chart.js)"]

    subgraph host["Your computer"]
        port["127.0.0.1:5050"]

        subgraph compose["Docker Compose project: taskflow"]
            subgraph frontend_net["frontend network (bridge)"]
                web["🐍 taskflow-web<br/>Flask + Gunicorn<br/>port 5000 · non-root user"]
            end

            subgraph backend_net["backend network (internal: no internet)"]
                db[("🐬 taskflow-db<br/>MySQL 8.4<br/>port 3306 (not published)")]
            end

            vol[("💾 Volume<br/>taskflow_db_data")]
            init["📄 database/init.sql<br/>(first start only)"]
        end
    end

    user -- "HTTP" --> port --> web
    web -- "SQL over TCP<br/>host: db:3306" --> db
    db --- vol
    init -. "mounted read-only into<br/>/docker-entrypoint-initdb.d" .-> db
```

`web` is attached to **both** networks. `db` is attached **only** to the internal `backend` network, so nothing outside Docker can reach MySQL, and MySQL itself cannot reach the internet.

### Request flow

```mermaid
sequenceDiagram
    participant B as Browser (app.js)
    participant F as Flask API (web)
    participant V as validators.py
    participant R as repository.py
    participant M as MySQL (db)

    B->>F: PUT /api/tasks/7 {"status": "completed"}
    F->>V: validate_task_payload(partial=True)
    V-->>F: cleaned data (or 400 + field errors)
    F->>R: update_task(7, changes)
    R->>M: SELECT … FOR UPDATE / UPDATE … SET status = %s
    R->>M: INSERT INTO activity_log …
    R->>M: COMMIT
    M-->>R: updated row
    R-->>F: task dict
    F-->>B: 200 {"message": …, "task": {…}}
    B->>F: GET /api/tasks · /api/statistics · /api/activity
    F-->>B: fresh table, KPIs, charts and activity
```

### Startup order

1. Compose creates the `frontend` and `backend` networks and the `taskflow_db_data` volume.
2. **db** starts. On the first run (empty volume), MySQL creates the database and user from `.env`, then runs `database/init.sql` to create the tables and insert sample data.
3. Every 5 seconds, the db health check logs in **over TCP with the application user**. During initialisation MySQL runs with networking disabled, so the check only passes once the real server is ready.
4. **web** starts only after db reports `healthy`. Gunicorn serves the Flask app on port 5000, and its own `HEALTHCHECK` calls `/health`.

---

## Technology stack

| Layer | Technology | Why |
|-------|------------|-----|
| Frontend | HTML5, CSS3 (custom properties), vanilla JavaScript | No build step, easy to read, no framework required |
| Charts | Chart.js 4.4.7 (jsDelivr CDN, pinned with SRI hash) | Lightweight, accessible canvas charts |
| Backend | Python 3.12, Flask 3.1, Gunicorn 23 | Simple REST API served by a production-grade WSGI server |
| DB driver | PyMySQL 1.1 (+ `cryptography`) | Pure Python, works on ARM64 and AMD64; supports MySQL 8 auth |
| Database | MySQL 8.4 LTS (official image) | Multi-architecture image with automatic init scripts |
| Containers | Docker, Docker Compose v2 | Networks, volumes, health checks and restart policies |
| Tests | pytest | Unit, SQL-construction and live integration tests |

**ARM64 / AMD64:** `python:3.12-slim` and `mysql:8.4` are official multi-architecture images, and every Python dependency ships wheels for both platforms. No `platform:` override is needed: Docker picks the native image for your machine.

---

## Project structure

```
.
├── app/                         # Flask application (backend)
│   ├── __init__.py              # Application factory: create_app()
│   ├── config.py                # Settings read from environment variables
│   ├── constants.py             # Allowed statuses, priorities, sort keys, limits
│   ├── db.py                    # Per-request MySQL connection
│   ├── repository.py            # ALL SQL lives here (parameterized queries)
│   ├── validators.py            # Input validation and sanitisation
│   ├── errors.py                # JSON error handlers (400/404/405/415/500/503)
│   ├── security.py              # Security headers (CSP, nosniff, frame-deny…)
│   ├── routes/
│   │   ├── api.py               # /api/tasks, /api/statistics, /api/activity
│   │   └── main.py              # / (dashboard) and /health
│   ├── templates/
│   │   └── index.html           # Dashboard markup
│   └── static/
│       ├── css/styles.css       # Design tokens, layout, light/dark themes
│       ├── js/app.js            # Dashboard logic (API calls, charts, modals)
│       ├── js/theme-init.js     # Applies saved theme before first paint
│       └── img/favicon.svg
├── database/
│   └── init.sql                 # Tables, indexes and sample data (first run)
├── tests/
│   ├── conftest.py              # Fixtures + in-memory fake repository
│   ├── test_api.py              # Endpoint behaviour and status codes
│   ├── test_validators.py       # Validation rules
│   ├── test_repository.py       # SQL is parameterized, transactions roll back
│   └── integration/
│       └── test_live_api.py     # Runs against the real containers (opt-in)
├── docs/screenshots/            # Images used in this README
├── Dockerfile                   # Flask image (python:3.12-slim, non-root)
├── docker-compose.yml           # db + web, networks, volume, health checks
├── requirements.txt             # Runtime dependencies (pinned)
├── requirements-dev.txt         # + pytest
├── pytest.ini
├── wsgi.py                      # Entry point: gunicorn wsgi:app
├── .env.example                 # Template for your local .env
├── .gitignore
└── .dockerignore
```

---

## Installation (step by step)

### Prerequisites

- **Docker Desktop** (macOS or Windows) or **Docker Engine + Compose v2** (Linux).
  Check with `docker --version` and `docker compose version`.
- Git (optional, for cloning).
- Python 3.10+ (optional, only for running tests on your machine).

### 1. Get the code

```bash
git clone <your-repo-url> taskflow
cd taskflow
```

### 2. Create your environment file

```bash
cp .env.example .env
```

Open `.env` and **change both passwords**. To keep things simple, use letters and numbers only. You can generate one with:

```bash
openssl rand -base64 18 | tr -dc 'A-Za-z0-9'
```

| Variable | Purpose | Default |
|----------|---------|---------|
| `APP_PORT` | Port on your computer for the dashboard | `5050` |
| `MYSQL_DATABASE` | Database name | `taskflow` |
| `MYSQL_USER` / `MYSQL_PASSWORD` | Account the Flask app uses | – / *change me* |
| `MYSQL_ROOT_PASSWORD` | MySQL root password (never used by the app) | *change me* |
| `FLASK_DEBUG` | Flask debug mode. Leave this `false` | `false` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`… | `INFO` |

> If `.env` is missing, Compose stops with an error such as `Set MYSQL_PASSWORD in .env`. This is deliberate: there are no hardcoded fallback credentials.

### 3. Build and start everything

```bash
docker compose up --build -d
```

The first run downloads the images and initialises MySQL, which takes about 30 to 60 seconds.

### 4. Open the dashboard

Go to **http://localhost:5050**.

> **Why 5050 and not 5000?** On macOS, port 5000 is taken by *AirPlay Receiver*. The Flask container still listens on 5000 internally (`EXPOSE 5000`); Compose maps host port 5050 to it. To use another host port, change `APP_PORT` in `.env`.

---

## Managing the containers

In **Docker Desktop**, the Compose project shows up as one group, `taskflow`, with its two containers inside:

![TaskFlow running in Docker Desktop](docs/screenshots/docker-desktop.png)

- **web** (`taskflow-web:latest`) publishes `5050:5000`: port 5050 on your computer forwards to Flask on port 5000 inside the container.
- **db** (`mysql:8.4`) has **no** published port, so MySQL is reachable only from the `web` container on the internal network.
- You can start, stop, restart and read the logs of each container from the **Actions** column. The terminal commands below do the same thing.

| Task | Command |
|------|---------|
| Start (build if needed) | `docker compose up --build -d` |
| Status and health | `docker compose ps` |
| Stop and remove containers (**data kept**) | `docker compose down` |
| Pause without removing | `docker compose stop` / `docker compose start` |
| Restart one service | `docker compose restart web` |
| Rebuild after code changes | `docker compose up --build -d web` |
| Rebuild from scratch (no cache) | `docker compose build --no-cache && docker compose up -d` |
| **Reset everything (deletes data)** | `docker compose down -v` |

### Inspecting logs

```bash
docker compose logs                 # all services
docker compose logs -f web          # follow Flask/Gunicorn logs (Ctrl+C to exit)
docker compose logs --tail=50 db    # last 50 MySQL lines
docker compose logs --since=10m web # last 10 minutes
```

### Looking inside the containers

```bash
docker compose exec web sh                     # shell in the Flask container
docker compose exec web id                     # → uid=999(app): not root
docker compose exec db sh -c 'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"'
#   mysql> SELECT id, title, status FROM tasks;
docker inspect --format '{{json .State.Health}}' taskflow-db   # health check history
docker network inspect taskflow_backend                         # who is on the internal network
docker volume inspect taskflow_db_data                          # where data is stored
docker stats taskflow-web taskflow-db                           # live CPU and memory
```

---

## REST API reference

Base URL: `http://localhost:5050`. All endpoints return JSON. Request bodies must use `Content-Type: application/json`.

| Method | Endpoint | Success | Errors | Description |
|--------|----------|---------|--------|-------------|
| GET | `/api/tasks` | 200 | 400 | List tasks. Query: `search`, `status`, `priority`, `overdue`, `sort` |
| GET | `/api/tasks/<id>` | 200 | 404 | Get one task |
| POST | `/api/tasks` | 201 | 400, 415 | Create a task (`Location` header points to it) |
| PUT | `/api/tasks/<id>` | 200 | 400, 404, 415 | Update a task. Send any subset of fields |
| DELETE | `/api/tasks/<id>` | 200 | 404 | Delete a task |
| GET | `/api/statistics` | 200 | – | KPI counts, completion rate, by status, by priority |
| GET | `/api/activity` | 200 | 400 | Recent activity (`limit` 1–50, default 10). *Extra endpoint for the dashboard* |
| GET | `/health` | 200 | 503 | App and database health |

All endpoints can also return **503** if the database is unreachable, and **500** for unexpected errors (details are logged, never returned).

**Task fields**

| Field | Type | Rules |
|-------|------|-------|
| `title` | string | Required on create, 1–150 chars, whitespace collapsed |
| `description` | string or null | Optional, max 2000 chars |
| `status` | string | `pending` (default), `in_progress`, `completed`. `"In Progress"` is accepted too |
| `priority` | string | `low`, `medium` (default), `high` |
| `due_date` | string or null | `YYYY-MM-DD`, must be a real calendar date |
| `is_overdue`, `id`, `created_at`, `updated_at` | read-only | Set by the server |

**Error format**

```json
{
  "error": "Validation failed.",
  "details": { "title": "Title is required.", "due_date": "Due date is not a valid calendar date." }
}
```

### Testing the API with curl

```bash
B=http://localhost:5050

# Health check
curl -s $B/health

# List all tasks, then filter, search and sort
curl -s $B/api/tasks
curl -s "$B/api/tasks?status=pending&priority=high&sort=due_date"
curl -s "$B/api/tasks?search=docker"
curl -s "$B/api/tasks?overdue=true"

# Create a task (-i shows the 201 status and Location header)
curl -si -X POST $B/api/tasks \
  -H "Content-Type: application/json" \
  -d '{"title":"Learn Docker volumes","description":"Read the docs","priority":"high","due_date":"2030-06-30"}'

# Get one task (replace 11 with a real id)
curl -s $B/api/tasks/11

# Update only the status
curl -s -X PUT $B/api/tasks/11 -H "Content-Type: application/json" -d '{"status":"completed"}'

# Update several fields
curl -s -X PUT $B/api/tasks/11 -H "Content-Type: application/json" \
  -d '{"title":"Master Docker volumes","priority":"medium","due_date":null}'

# Delete
curl -s -X DELETE $B/api/tasks/11

# Statistics and activity
curl -s $B/api/statistics
curl -s "$B/api/activity?limit=5"

# Error cases
curl -s -X POST $B/api/tasks -H "Content-Type: application/json" -d '{"title":""}'          # 400
curl -s -X POST $B/api/tasks -H "Content-Type: application/json" -d '{"title":"x","priority":"urgent"}'  # 400
curl -s -X POST $B/api/tasks -d 'title=x'                                                      # 415
curl -s -w '\n%{http_code}\n' $B/api/tasks/999999                                              # 404
```

Tip: pipe the output through `| python3 -m json.tool` for pretty-printed JSON.

---

## Testing

There are three layers of tests:

| Suite | What it checks | Needs Docker? |
|-------|----------------|---------------|
| `tests/test_api.py` | Every endpoint: status codes, validation errors, 404/405/413/415/503/500 handling, security headers | No (uses an in-memory fake repository) |
| `tests/test_validators.py` | Validation and sanitisation rules, boundaries, date parsing | No |
| `tests/test_repository.py` | User input is sent as SQL **parameters**, ORDER BY is whitelisted, failed transactions roll back | No (uses a fake DB connection) |
| `tests/integration/test_live_api.py` | Full create → read → update → delete against the real containers, SQL injection attempt, Unicode round-trip | **Yes** |

### Run the unit tests (no Docker needed)

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -v
```

Integration tests show as **skipped** unless you opt in.

### Run the integration tests (against the running stack)

```bash
docker compose up --build -d
TASKFLOW_URL=http://localhost:5050 pytest tests/integration -v
```

Integration tests give every task they create a `pytest-integration` title prefix. When they finish, they delete those tasks **and their Recent activity entries** directly in MySQL (via `docker compose exec`), so your dashboard looks the same as before. Run them from the project folder so Docker Compose can find the stack.

---

## Verifying database persistence

The data lives in the named volume `taskflow_db_data`, not inside the container, so removing containers does not remove the data.

```bash
B=http://localhost:5050

# 1. Create a marker task
curl -s -X POST $B/api/tasks -H "Content-Type: application/json" -d '{"title":"Persistence marker"}'

# 2. Remove BOTH containers (no -v flag, so the volume is kept)
docker compose down
docker compose ps -a          # nothing running
docker volume ls | grep taskflow_db_data   # volume still exists

# 3. Start again (init.sql does NOT run again, because the volume is not empty)
docker compose up -d

# 4. The marker task is still there
curl -s "$B/api/tasks?search=Persistence%20marker"
```

To prove the opposite, `docker compose down -v` deletes the volume. The next `up` starts from the sample data again.

**Backup and restore** (optional):

```bash
docker compose exec db sh -c 'mysqldump -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" --no-tablespaces "$MYSQL_DATABASE"' > backup.sql
docker compose exec -T db sh -c 'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"' < backup.sql
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `required variable MYSQL_PASSWORD is missing` | No `.env` file | `cp .env.example .env` and edit it |
| `bind: address already in use` | Host port taken | Change `APP_PORT` in `.env`, then `docker compose up -d` |
| Browser shows a 403 or empty page on port 5000 | macOS AirPlay Receiver owns port 5000 | Use the default 5050, or turn off AirPlay Receiver in System Settings |
| `dependency failed to start: container taskflow-db is unhealthy` | MySQL still initialising on a slow machine, or bad credentials | `docker compose logs db`, then run `docker compose up -d` again |
| `Access denied for user` after editing `.env` | MySQL only applies user/password on **first** init | `docker compose down -v && docker compose up --build -d` (**deletes data**) |
| Code changes don't appear | Old image still running | `docker compose up --build -d web` |
| Dashboard says "Database: Unreachable" | db container stopped or restarting | `docker compose ps`, `docker compose logs db`, `docker compose restart db` |
| Charts are missing, the rest works | Chart.js CDN unreachable (offline) | Reconnect to the internet; the app shows a notice instead of failing |
| Sample data not loaded | Volume already existed from an earlier run | `docker compose down -v` and start again |

Useful diagnostic commands:

```bash
docker compose ps                                   # state + health of each container
docker compose logs --tail=100 web db               # recent logs from both
docker inspect --format '{{json .State.Health}}' taskflow-web | python3 -m json.tool
docker compose exec web python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:5000/health').read())"
docker compose exec web getent hosts db             # service-name DNS resolution
docker compose config                               # the final, merged Compose config
docker system df                                    # disk used by images/volumes
```

---

## Security considerations

| Practice | How it is implemented |
|----------|-----------------------|
| No hardcoded credentials | All secrets come from `.env`; Compose uses `${VAR:?error}`, so it refuses to start without them |
| Secrets stay out of Git and images | `.env` is in `.gitignore` **and** `.dockerignore`; only `.env.example` is committed |
| SQL injection prevention | All values use `%s` placeholders (`repository.py`); sort columns come from a fixed whitelist; LIKE wildcards are escaped |
| Input validation and sanitisation | `validators.py`: types, allowed values, lengths, real calendar dates; control characters stripped; 64 KB request limit |
| XSS prevention | The frontend renders user text only with `textContent`; a strict **Content Security Policy** blocks inline scripts |
| Non-root container | The Flask image creates and runs as user `app` (uid 999) |
| Debug mode off | `FLASK_DEBUG=false` by default, and Gunicorn (not the dev server) runs the app |
| Minimal port exposure | MySQL publishes **no** ports; the web port is bound to `127.0.0.1` only |
| Network isolation | The `backend` network is `internal: true`, so the database has no route to the internet |
| Least privilege in MySQL | The app uses a regular user limited to its own database; root is never used by the app |
| Safe errors | Clients get generic messages; details go to the server logs |
| Security headers | `Content-Security-Policy`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` |
| Supply chain | Python dependencies pinned to exact versions; Chart.js pinned and verified with a Subresource Integrity hash |

**Not included (needed before going to production):** HTTPS/TLS, authentication and authorization, CSRF protection for cookie-based sessions, rate limiting, Docker secrets or a vault instead of environment variables, image vulnerability scanning, and database backups.

---

## Lessons learned

- **Service names are hostnames.** Inside Compose, Flask reaches MySQL at `db:3306`. No IP addresses are needed.
- **"Started" is not "ready".** MySQL takes several seconds to initialise. A health check plus `depends_on: condition: service_healthy` removes race conditions at startup.
- **Health checks must test the real thing.** `mysqladmin ping` can pass during MySQL's temporary init server. Logging in over TCP as the app user only passes once the database is truly usable.
- **Init scripts only run once.** `/docker-entrypoint-initdb.d` scripts run only for an empty data directory, so changing `.env` passwords later needs a volume reset.
- **Volumes separate data from containers.** Containers are disposable; the named volume is the source of truth.
- **Layer order matters in Dockerfiles.** Copying `requirements.txt` before the code means dependency installs are cached between code edits.
- **Multi-architecture is mostly about choices.** Official images and pure-Python or wheel-based dependencies make ARM64 and AMD64 "just work".
- **Separate concerns.** Keeping validation, SQL and HTTP handling in different modules made the code easy to test without a database.
- **Port conflicts are real.** macOS uses port 5000 for AirPlay, a good reminder to make host ports configurable.

## Possible improvements

- Database migrations with Alembic instead of a single init script.
- Connection pooling (for example, SQLAlchemy) for higher traffic.
- User accounts with authentication.
- Pagination for large task lists.
- A reverse proxy (Nginx or Caddy) container with HTTPS.
- A GitHub Actions workflow that runs pytest and builds multi-arch images with `docker buildx`.
