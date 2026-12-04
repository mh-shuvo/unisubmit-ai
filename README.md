# UniSubmit AI v6

A role-scoped, mobile-friendly academic pre-submission system with an isolated local AI service.

Known defects, fixed defects and standing limitations are recorded in the
[defect register](docs/defects/README.md).

## Core roles

Several universities share one installation. Each is a separate tenant: its
units, guidelines, accounts and files are invisible to the others.

### Platform Admin
- Create a university together with its first University Admin
- Rename a university, or deactivate it, which signs out all its users
- AI service monitoring
- Belongs to no university and sees no university's academic data

### University Admin (was Super Admin)
- Create Faculty, Department and Institute records for one university
- Create Department/Institute Admin accounts and assign each to one unit
- Does **not** manage unit programs, supervisors or student submissions

### Department / Institute Admin
Restricted to the assigned academic unit:
- Manage Programs
- Manage unit-level Supervisor Directory
- Configure Thesis / Project Report / Internship Report / Field Report / Capstone
- Upload Primary Guideline PDF (source of truth)
- Optionally upload an Additional Rules PDF
- Add explicit deterministic restrictions
- Version and activate/archive guideline configurations
- Trigger RAG indexing
- View own unit submissions, queue and validation feedback

### Student
- Register with email under a Department or Institute, not a Program
- At submission time, see only Programs under that Department/Institute
- Choose an available submission type/configuration
- Choose a Supervisor from the unit-level directory
- Upload PDF
- Track queue, feedback, versions and email delivery in a private dashboard

## Guideline design
Academic rules are not manually retyped into the application. The official guideline PDF is indexed by the AI service and used as the primary validation source. An optional Additional Rules PDF can be indexed into the same program/version RAG collection. Admins can still add special explicit restrictions such as searchable PDF, file-size limit or minimum pages.

## Queue
Background work is a job in the `jobs` table: validating an uploaded version,
parsing a guideline, indexing it, and emailing the supervisor about a passed
version. A separate worker process, `python -m unisubmit.worker`, takes one job
at a time, starting with the university that used the model least in the last
hour. It never runs inside the web server, so no page waits on the model.

A job that fails because the AI service or SMTP is unreachable is retried after
2, then 4 minutes, up to `UNISUBMIT_MAX_JOB_ATTEMPTS` (3) attempts; any other
failure, such as an unreadable PDF, fails at once. Stopping the worker puts its
job straight back in the queue; a job whose worker was killed is requeued after
`UNISUBMIT_JOB_TIMEOUT_S` (2,100 s). Unit admins see their unit's jobs and their
last errors on the queue page; the Platform Admin's AI page shows queue depth,
waiting time and durations.

Uploads are checked while they arrive (PDF signature, `UNISUBMIT_MAX_UPLOAD_MB`),
fingerprinted with SHA-256 so an identical upload queues nothing, and capped per
student and per university in any 24 hours (`UNISUBMIT_DAILY_UPLOADS_PER_*`).

## Repository layout

| Path | What |
|---|---|
| `services/core/unisubmit/` | Web app (`main.py` builds it from the routers below), queue worker (`worker.py`, `handlers.py`, `queue.py`), `unisubmit` CLI, migrations |
| `…/auth/`, `…/tenancy/`, `…/organisation/`, `…/guidelines/`, `…/submissions/`, `…/portal/`, `…/system/` | One router per area; services, dependencies and profile helpers beside them |
| `…/validation/rules/` | The deterministic guideline rules: layout, typography, structure, cover, and the engine that runs them |
| `…/core/` | Settings, database, errors, logging, security (passwords, CSRF), templates |
| `services/ai/unisubmit_ai/` | AI service (`main.py` builds it): `routers/`, retrieval in `rag/`, Ollama and prompt files in `llm/`, guideline parsing in `guideline/`, validation in `semantic.py`; every route under `/v1` |
| `packages/contracts/` | Request and response models and text helpers both services import |
| `services/*/tests/` | Test suites; the core's `integration/` tests need PostgreSQL |
| `pyproject.toml`, `uv.lock` | One uv workspace for both services, Python 3.13 |
| `compose.yaml` | PostgreSQL, Qdrant, migrations, web app, worker; AI service under profile `ai` |

## Configuration
Everything is read from one `.env` in the repository root; copy
`.env.example`. The web app, worker and CLI read `UNISUBMIT_*` variables, the
AI service reads the plain names, and docker compose reads both. Nothing has a
default secret; generate each with `openssl rand -hex 32`:

| Variable | Used by |
|---|---|
| `UNISUBMIT_SECRET_KEY` | web app: signs session cookies |
| `AI_SERVICE_TOKEN` | AI service, and compose passes it to the web app and worker |
| `UNISUBMIT_AI_SERVICE_TOKEN` | web app and worker run natively; `.env.example` sets it to `${AI_SERVICE_TOKEN}` |
| `POSTGRES_PASSWORD` | PostgreSQL in Docker (an existing volume keeps the password it was created with) |

A missing or weak secret stops the web app at startup with the variables to
set. Qdrant needs no key: the AI service connects to it by URL (`QDRANT_URL`),
and its port is bound to `127.0.0.1`.

## Security
- Passwords are hashed with Argon2id; older hashes are upgraded at the next
  login. Ten wrong passwords in a row lock an account for 15 minutes.
- Every form carries a per-session CSRF token and every POST checks it;
  signing out is a POST. Sessions last 8 hours, start afresh at each login and
  end everywhere else when the password changes (on the profile or dashboard
  page). Set `UNISUBMIT_SESSION_HTTPS_ONLY=true` behind HTTPS.
- Errors show a page with a reference, the request ID, which every log line of
  the request carries and which is passed on to the queued jobs and the AI
  service. `UNISUBMIT_LOG_JSON=true` writes one JSON object per line.
- Admin changes are recorded in the `audit_events` table.
- Text a reader cannot see (white, transparent, under 4 pt, off the page) is
  flagged in the report and left out of what the model reads, and the model's
  results can only add semantic findings, never replace deterministic ones.

## Run with Docker

```bash
docker compose up -d --build
```

This starts PostgreSQL and Qdrant, runs `unisubmit migrate` once, then starts
the web app and the queue worker. On an Apple Silicon Mac, Ollama and the AI
service run natively so they can use the GPU: see
[`docs/runbook-demo-mac.md`](docs/runbook-demo-mac.md). On a Linux host, run
the AI service in Docker too:

```bash
DOCKER_AI_SERVICE_URL=http://ai-service:8001 docker compose --profile ai up -d --build
```

- App: http://127.0.0.1:8000 (admin: http://127.0.0.1:8000/admin/login)
- Qdrant: http://127.0.0.1:6333/dashboard
- PostgreSQL: host port 5433, user `unisubmit`, password from `POSTGRES_PASSWORD`

Every port is bound to `127.0.0.1`, so nothing is reachable from another
machine. Create the first Platform Admin once, then sign in and create a
university with its University Admin under **Universities**:

```bash
docker compose exec app unisubmit create-platform-admin --email you@example.edu
```

Add `docker compose exec app unisubmit seed-demo` for a demo university with a
sample faculty, programs and supervisors. Students register at
`/u/<university>/register`; the home page lists every active university. Stop everything with `docker compose down` (add `-v`
to also delete the database, Qdrant index and model cache).

## Database schema
The schema is managed by Alembic. `unisubmit migrate` creates or upgrades it;
the web app and the worker never create tables. A database created before
v10.0 is adopted on its first `migrate`: its constraints are renamed to the
migration names and it is stamped at the baseline, or refused with a list of
differences if it does not match the models.

After changing a model, add a migration and check it:

```bash
uv run alembic -c services/core/alembic.ini revision --autogenerate --rev-id 0002 -m "what changed"
uv run alembic -c services/core/alembic.ini check
```

## Run natively (development)
Install [uv](https://docs.astral.sh/uv/), then from the repository root:

```bash
uv sync --all-packages
cp .env.example .env                       # and fill it in
uv run unisubmit migrate
uv run unisubmit create-platform-admin --email you@example.edu
uv run uvicorn unisubmit.main:create_app --factory --reload --port 8000
uv run python -m unisubmit.worker
uv run uvicorn unisubmit_ai.main:app --host 127.0.0.1 --port 8001
```

The web app, the worker and the AI service are separate processes; run each in
its own terminal. There is no built-in admin account;
`unisubmit create-platform-admin` asks for a password of at least 12 characters.

AI health: http://127.0.0.1:8001/health (open; every other route needs the
`AI_SERVICE_TOKEN` as `Authorization: Bearer <token>`). The embedding model
uses the GPU when one is visible (CUDA, or Apple MPS when run natively on a
Mac); `/health` reports the device. Set `EMBEDDING_DEVICE` to override.

## Checks
CI runs these on every pull request; run them before pushing:

```bash
uv run ruff format --check . && uv run ruff check .
uv run mypy services/core/unisubmit services/ai/unisubmit_ai
uv run lint-imports
TEST_DATABASE_URL=postgresql+psycopg://unisubmit:PASSWORD@127.0.0.1:5433/unisubmit_test uv run pytest
```

`TEST_DATABASE_URL` must name a disposable database whose name contains
`test`: the suite drops and rebuilds its schema. Without it the database tests
are skipped. `uv run pre-commit install` runs the same tools on every commit.

## v9 guideline-first rule parsing and validation

Re-index each active guideline after upgrading. The AI service now parses the approved guideline PDF itself before validation. Qwen extracts only explicit rules from the guideline text into a structured validation profile. Admin reviews and activates that profile; rules are not manually retyped.

Deterministic rules such as paper size, font, font size, margins, line spacing, page limits, required sections, word limits, page numbering and selected heading rules are checked by Python/PyMuPDF. Semantic requirements are checked by Qwen using targeted BGE-M3/Qdrant retrieval from the same guideline. A labelled front/title-page sample is also captured as a normalized cover-layout profile for first-page layout checking.

Same-type failures across multiple pages are consolidated while preserving affected page numbers, occurrence count, snippets, coordinates, expected vs detected values, correction guidance and guideline source page/section.

## v9.2 model configuration

The default local LLM is now `qwen3:32b`. Run `ollama pull qwen3:32b` before starting the AI service. The AI service reads `ai_service/.env`; copy `ai_service/.env.example` to `ai_service/.env` and edit it whenever you want to switch models without changing code. (Since v10.0 the AI service reads the root `.env`.)

If upgrading with an existing SQLite database, previously saved AI profiles can still point to `qwen3:14b`. Update the Base model field in **Admin → AI Management** to `qwen3:32b` for those profiles.

## v9.3 parser hardening
The guideline parser now uses strict structured extraction with one JSON-repair retry, a stronger standard-text fallback parser, cover-page pattern inference, coverage auditing, and a program-guideline consistency gate. Re-parse each active guideline after upgrading.


## v9.4 validation hardening

Margin checks now validate body-text boundary intrusion rather than treating unused whitespace as margin error. Required chapter matching tolerates `CHAPTER N:` prefixes and excludes TOC entries. Cover-page comparison is relative and anchor-based to avoid false failures when the sample is embedded inside the guideline page.



```bash
  
  # Fill in the secrets. In unisubmit_ai-phase1/.env, set each of these to the output of its own run of this command:
  openssl rand -hex 32
  # UNISUBMIT_SECRET_KEY
  # AI_SERVICE_TOKEN
  # POSTGRES_PASSWORD

  # Install the dependencies from the worktree folder
  cd /opt/homebrew/var/www/pvs/unisubmit_ai-phase1
  uv sync --all-packages

  # Start Docker Desktop and Ollama
  open -a Docker
  ollama serve

  # Start the AI service in its own terminal from the same folder
  uv run uvicorn unisubmit_ai.main:app --host [IP_ADDRESS] --port 8001

  # Start the stack. This runs migrations, then the web app and the worker
  docker compose up -d --build

  # Create the first account. You'ill be asked for a password of at least 12 characters
  docker compose exec app unisubmit create-platform-admin --email [EMAIL_ADDRESS]

  # To get a sample university with faculties, programs and supervisors, also run:

  docker compose exec app unisubmit seed-demo

  # Open the app and keep the Mac awake during validations:
  open http://127.0.0.1:8000
  caffeinate -dims

  # Checks that it started:
  # docker compose logs migrate ends with "The database schema is up to date."
  # docker compose logs worker shows "Queue worker … started".
  # http://127.0.0.1:8001/health shows the AI service ready.
  # /admin/ai shows the AI service online, and the queue metrics as a Platform Admin.

  

```