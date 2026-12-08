# CareerGPS Backend

Python 3.12+ · FastAPI · SQLAlchemy · Alembic · PostgreSQL (hosted on Supabase). See [ADR-002](../docs/decisions/ADR-002-CareerGPS-Backend.md).

The whole team shares **one Supabase Postgres database** for application data.
JD analysis saves validated results to `job_postings_analyses` and its five lists; its working
queue is a local SQLite file per run, as described below.

## Setup

Python 3.12 or newer is required. On macOS or Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows PowerShell:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Paste the shared `DATABASE_URL` into `.env` (ask Abanish for it privately). It must use the transaction
pooler (port 6543): the session pooler (port 5432) allows only 15 connections for the whole team, and every
running backend holds some of them even when idle. `CORS_ORIGINS` can stay
as `http://localhost:3000`. Set `SUPABASE_URL` to `https://<project-ref>.supabase.co` (the project ref
is the part after `postgres.` in `DATABASE_URL`); without it, endpoints that need login return 503.
`SUPABASE_SERVICE_ROLE_KEY` (Supabase → Project Settings → API Keys: the secret key) is only needed
to delete accounts; without it `DELETE /me` returns 503. It bypasses every security rule, so it stays
in `backend/.env`: never in a `NEXT_PUBLIC_*` variable, a log or a commit. Ask Abanish for it privately.
Then check:

```bash
python -m app.db.check_connection   # should print "Connected ✅"
alembic current                     # should print the latest revision with "(head)"
```

> `.env` holds the database password. **Never commit it** or paste it into chat, PRs or issues.
> If the password contains `@ : / # ? %`, it breaks the URL. Use letters and numbers only.

## Resume parsing environment

The résumé feature needs both Python packages and system-installed tools. Installing only
`requirements.txt` is not enough for scanned PDFs.

### Windows quick setup

Install these applications first:

- [Python 3.12 or newer](https://www.python.org/downloads/windows/) (64-bit)
- [Tesseract OCR](https://tesseract-ocr.github.io/tessdoc/Installation.html) with English data
  (64-bit, required)
- [Ghostscript](https://ghostscript.com/releases/gsdnld.html) (64-bit, recommended for the
  broadest PDF compatibility)
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli-windows)

Then open PowerShell:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

OCRmyPDF checks the Windows Registry and standard Program Files locations for Tesseract and
Ghostscript. The backend also adds Tesseract's usual `C:\Program Files\Tesseract-OCR` directory
when it exists. Open a new PowerShell window after installation, then verify the environment:

```powershell
python --version
tesseract --version
ocrmypdf --version
az version
```

If `tesseract` is not on `PATH`, verify the default installation directly:

```powershell
& "C:\Program Files\Tesseract-OCR\tesseract.exe" --version
```

When Ghostscript is on `PATH`, `gswin64c --version` verifies it. A standard Program Files
installation can still be detected by OCRmyPDF through the Windows Registry.

Then complete the `.env`, Azure RBAC, Agent prompt, and run steps below.

### macOS quick setup

Install [Homebrew](https://brew.sh/) first, then install Python, OCRmyPDF's system dependencies,
and Azure CLI. The current Homebrew Azure CLI package requires macOS 13 or newer.

```bash
brew update
brew install python@3.12
brew install --only-dependencies ocrmypdf
brew install azure-cli

cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Homebrew's OCRmyPDF dependencies include Tesseract, Ghostscript, and English OCR language data.
The Python module used by CareerGPS is still installed inside `.venv` from `requirements.txt`.
Additional OCR languages are optional and can be installed with `brew install tesseract-lang`.

Verify the macOS environment before starting the API:

```bash
python --version
tesseract --version
gs --version
ocrmypdf --version
az version
```

Then complete the `.env`, Azure RBAC, Agent prompt, and run steps below.

### What each pipeline step uses

| Pipeline step | Required tool | Purpose |
|---|---|---|
| Receive an upload | FastAPI + `python-multipart` | Accept one PDF or DOCX up to 10 MB |
| Native PDF extraction | PyMuPDF | Read selectable text and identify pages with too little text |
| DOCX extraction | python-docx | Read paragraphs and table cells |
| Scanned PDF fallback | OCRmyPDF | Run OCR only when PDF pages need it |
| OCR engine | Tesseract OCR with English language data | Recognize text in page images |
| PDF compatibility for OCR | Ghostscript (recommended) | Provide OCRmyPDF's broadest PDF support; the current PDF output can also use pypdfium2 |
| Résumé classification | Existing Microsoft Foundry Agent | Convert extracted text to the fixed résumé JSON contract |
| Local Azure authentication | Azure CLI + `azure-identity` | Let `DefaultAzureCredential` use the developer's Azure identity |
| JSON validation | Pydantic | Reject unsupported Agent output and normalize compatible legacy fields |
| Review UI | Next.js frontend | Show extracted text and editable structured results |

No OCR model weights or Foundry model are stored in this repository. `requirements.txt` records
the allowed Python package version ranges; every developer installs those packages and system
tools locally.

### 1. Install the Python packages

Activate `backend/.venv`, then run:

```bash
python -m pip install -r requirements.txt
python -c "import pymupdf, docx, ocrmypdf; print('Resume dependencies are available')"
```

### 2. Install the OCR system tools

Install:

- [Tesseract OCR](https://tesseract-ocr.github.io/tessdoc/Installation.html), including the
  English (`eng`) language data.
- [Ghostscript](https://ghostscript.com/releases/gsdnld.html), recommended for the broadest PDF
  compatibility.

Both are external applications and are not installed by `pip`. On Windows, OCRmyPDF checks the
Registry and standard Program Files locations, and the backend additionally checks Tesseract's
default `C:\Program Files\Tesseract-OCR` directory.

Verify the installations:

```powershell
tesseract --version
ocrmypdf --version
```

When Ghostscript is on `PATH`, use `gswin64c --version` on Windows or `gs --version` on macOS and
Linux.

### 3. Install Azure CLI and authenticate

Install the [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), then use your
own Azure account:

```bash
az login
az account show
```

`az login` proves the caller's identity; it does not grant access by itself. An Azure administrator
must assign the account an appropriate Microsoft Foundry RBAC role:

- `Foundry Agent Consumer`: least privilege for calling the existing Agent endpoint.
- `Foundry User`: broader access for developers who must open, test, or edit the Agent.

Prefer Agent or Project scope instead of Subscription scope. Never share Azure accounts, access
tokens, CLI credential folders, or service-principal secrets. Calls made by an authorized team
member consume the quota and billing of the Azure resource that hosts the Agent. See the
[Microsoft Foundry RBAC documentation](https://learn.microsoft.com/azure/ai-foundry/concepts/rbac-ai-foundry).

### 4. Configure `backend/.env`

Copy `.env.example` to `.env` and replace every placeholder locally:

| Variable | Used by | Required value |
|---|---|---|
| `DATABASE_URL` | Existing CareerGPS database features | Shared Supabase connection string, transaction pooler (port 6543) |
| `MIGRATION_DATABASE_URL` | Alembic, run by the deploy | Same database through the session pooler (port 5432) |
| `CORS_ORIGINS` | Browser access to FastAPI | Frontend origins, normally `http://localhost:3000` |
| `FOUNDRY_PROJECT_ENDPOINT` | Résumé classification | The existing Foundry Project endpoint |
| `FOUNDRY_AGENT_NAME` | Résumé classification | The existing résumé Agent name |

`backend/.env` is ignored by Git. Never force-add it, paste it into an issue, or include it in a
pull request. The endpoint and Agent name identify the target but do not bypass Azure RBAC.

### 5. Synchronize the Foundry Agent instructions

The Agent instructions and exact JSON contract are maintained in
`docs/resume-classifier-agent-prompt.md`. Copy the latest version into the existing Foundry Agent
before testing. Updating the Markdown file in Git does not automatically update the remote Agent.
`docs/resume-classification-example.json` is a locally validated example of the same contract.

### 6. Run and verify the pipeline

Start the backend from `backend/`:

```bash
uvicorn app.main:app --reload
```

Start the frontend separately by following `frontend/README.md`, then upload a PDF or DOCX from
the onboarding page. For a direct live smoke test using synthetic files:

```bash
python tests/manual_resume_smoke.py path/to/resume.pdf path/to/resume.docx
```

`POST /resumes/analyze` creates a controlled temporary file, extracts the text, runs OCR only when
needed, calls the existing Foundry Agent, validates the JSON, and returns the result to the browser.
The temporary file is deleted after the request. During this test phase, the original résumé,
extracted text, edited classification, and review result are not written to PostgreSQL or Supabase
Storage.

## Project layout

```text
app/
├── main.py                  # FastAPI app: CORS + routers (entry point for uvicorn)
├── core/
│   ├── config.py            # Settings read from .env (database, CORS, Supabase Auth, Foundry)
│   ├── options.py           # career goal choices (target roles, experience levels); mirrors the frontend
│   ├── request_context.py   # per-request holder for the user id on agent_calls rows
│   └── security.py          # verifies Supabase Auth access tokens (JWTs)
├── api/
│   ├── deps.py              # get_db, get_current_user (token), get_current_db_user (token + users row)
│   └── routes/
│       ├── action_plans.py  # POST /action-plans/suggestions (suggested action plan)
│       ├── health.py        # GET /health, GET /health/db
│       ├── me.py            # POST /me, GET /me, PATCH /me, DELETE /me, GET /me/resume, POST /me/resumes
│       ├── resumes.py       # POST /resumes/analyze, /analyze/stream (no persistence)
│       └── student_courses.py  # /me/courses: courses the student has taken, résumé suggestions
├── db/
│   ├── base.py              # SQLAlchemy Base; every model inherits from it
│   ├── session.py           # engine + SessionLocal, built from settings
│   └── check_connection.py  # connectivity test
├── models/
│   ├── __init__.py          # import every model here so Alembic can see it
│   ├── agent_call.py        # agent_calls (latency, tokens and cost of each Agent call)
│   ├── audit_log.py         # audit_log (one row per data write)
│   ├── catalog.py           # certifications, school_courses, student_orgs, catalog_versions
│   ├── job_posting.py       # job_postings + ingest_runs
│   ├── resume.py            # resumes + experiences, educations, projects, achievements, skills
│   ├── skill_gap.py         # skill_gap_runs, skill_gap_run_branches, skill_gap_results
│   ├── student_course.py    # student_courses (school courses a student has taken)
│   └── user.py              # users (id = the Supabase Auth account id)
├── schemas/
│   ├── me.py                # /me requests and responses
│   └── market.py            # NormalizedPosting, MarketProfile
├── prompts/action_plan/     # action-plan-agent Instructions + response format (paste into Foundry)
└── services/
    ├── accounts.py          # creates and updates users + their confirmed résumés
    ├── action_plans/        # suggested action plan: candidates, Agent call, checks, rule fallback, cache
    ├── agent_calls.py       # records every Foundry Agent call in agent_calls
    ├── audit.py             # records every data write in audit_log
    ├── model_prices.py      # token prices for the cost estimate
    ├── catalog_store.py     # reads certifications, courses and clubs (cached; falls back to data/)
    ├── catalog_writes.py    # writes them: seed script and catalog refresh
    ├── course_listing.py    # hides school courses not taught in the last four semesters
    ├── student_courses.py   # taken courses + finding course names and codes in a résumé
    ├── uw_courses.py        # UW–Madison course guide data (data/uw_courses) as catalog entries
    ├── resume_children.py   # builds the résumé child table rows from confirmed_data
    └── postings/            # job board adapters (Greenhouse, Ashby, Lever) and daily ingest
data/
├── companies.yaml           # job boards to ingest (generated by probe_boards.py, then reviewed)
├── company_candidates.yaml  # companies for probe_boards.py to look for
└── uw_courses/              # UW–Madison COMP SCI courses from the course guide + their skill tags
scripts/
├── backfill_resume_children.py  # rebuild résumé child rows for résumés already stored
├── ingest_postings.py       # daily job posting ingest
├── parse_uw_guide.py        # saved course guide page → data/uw_courses/<subject>.json
├── seed_catalog.py          # load certifications, courses and clubs from data/ into the database
├── tag_uw_courses.py        # tag those courses with skill ids (Gemini via agy; run by hand)
└── probe_boards.py          # find which companies have a public job board
migrations/
├── env.py                   # Alembic setup: reads settings, loads models
└── versions/                # migration files (committed, never edited once applied)
tests/                       # unittest; run by CI on every PR to dev, no DB or network needed
```

## Run the API

```bash
uvicorn app.main:app --reload            # http://localhost:8000
uvicorn app.main:app --reload --port 8010   # if port 8000 is already in use
```

| URL | What it shows |
|---|---|
| `/health` | `{"status": "ok"}` when the API is running (no database access) |
| `/health/db` | `{"status": "ok", "database": "connected"}`, or **503** if the database is unreachable |
| `POST /me` | Finish onboarding: creates the `users` row, the first confirmed résumé and the destination for `target_role`. **403** until the email is confirmed, **409** if it exists |
| `GET /me` | `{user}` for the logged-in account; `null` until onboarding is finished. Syncs `primary_email` with the token |
| `PATCH /me` | Change the name (`first_name`, `last_name`), `university` or goal (`target_role`, `experience_level`, `graduation_year`, `preferred_location`). **403** until onboarding is finished |
| `DELETE /me` | Permanently delete the account (hard delete, no grace period); **204**. Works before onboarding is finished too. See [Deleting an account](#deleting-an-account). **503** without `SUPABASE_SERVICE_ROLE_KEY`, **502** if Supabase refuses or can't be reached (nothing was deleted; retry) |
| `GET /me/resume` | The résumé a destination uses (`original_filename`, `file_type`, `classification`): `?job_family=`, or the target role's by default. **404** if none |
| `POST /me/resumes` | Save a confirmed résumé; the destination for `job_family` uses it from now on (added if new). Fills empty contact fields on `users`. Earlier versions are kept |
| `GET /me/resumes` | Every version, newest first; `destinations` lists the roles that use each one |
| `GET /me/destinations` | The roles the student added, with the résumé each one uses |
| `PUT /me/destinations/{job_family}` | Add a role or change its résumé (`{"resume_id": ...}`); several roles can share one. **404** if the résumé isn't theirs
| `/docs` | Interactive API docs (Swagger UI), generated from the code |
| `/openapi.json` | The API contract; the source of truth for frontend types (ADR-002) |
| `POST /resumes/analyze` | Temporary PDF/DOCX extraction, OCR fallback and Foundry classification. **401** without a token. Works before onboarding is finished (onboarding calls it) |
| `POST /resumes/analyze/stream` | Same analysis, streamed as NDJSON for the onboarding progress card: one `step` line per stage (`upload`, `extract`, `ocr` only when needed, `classify`; `started`/`done` with details), then a `result` line or an `error` line (`status`, `detail`). 413/415/422 for the upload itself are still plain HTTP errors |

### Authentication

Sign-up, login and logout happen in the frontend with Supabase Auth; the API never sees passwords.
The frontend sends the Supabase access token as `Authorization: Bearer <token>`. The API checks its
signature (Supabase's public signing keys, or `SUPABASE_JWT_SECRET` on legacy projects), expiry,
audience and issuer. Missing or invalid token → **401**.
The shared project uses JWT signing keys (ES256, checked 2026-10-14), so leave `SUPABASE_JWT_SECRET`
unset.

Supabase Auth settings (dashboard, not migrations; record any change here):

| Setting | Value (checked 2026-10-25) |
|---|---|
| Email sign-up | On, **Confirm email** on |
| Site URL | `http://localhost:3000` for now; change to the production URL when we deploy |
| Sign-ups and sign-ins | 30 requests / 5 min per IP |
| Token verifications | 30 requests / 5 min per IP |
| Token refreshes | 150 requests / 5 min per IP |
| SMTP | Resend, `smtp.resend.com:465`, user `resend`, password = Resend API key (sending access only, never committed). Sender `CareerGPS <noreply@career-gps.me>`. Domain verified in Resend (DKIM, SPF, DMARC), DNS at Namecheap |
| Emails | 100 / hour in Supabase. Resend free plan caps at 100 / day and 3,000 / month across all auth emails |
| "Confirm signup" template | Applied (`docs/supabase/confirm-signup.html`), a button page so mail scanners can't use up the link. Needs custom SMTP first |

- `Depends(get_current_user)`: the Supabase account (id, email). Use for endpoints onboarding calls before the `users` row exists (`POST /me`, `GET /me`, `POST /resumes/analyze`).
- `Depends(get_current_db_user)`: also requires the `users` row; **403** until onboarding is finished.
  Use this for everything else.
- Never log tokens.

### Deleting an account

`DELETE /me` (`services/account_deletion.py`) runs in this order, so a failure leaves something the
student can retry:

1. Read the account's skill-gap run ids (the next step removes those rows).
2. Delete the Supabase Auth user through the Admin API with `SUPABASE_SERVICE_ROLE_KEY`. If this fails,
   nothing has changed (**502**). A 404 counts as done: the user is already gone.
3. The database cascades from `auth.users`: `users`, résumés and their child rows, destinations,
   taken courses, plan items, saved plans, skill-gap runs and results, and `audit_log` rows. `agent_calls` rows stay
   with `user_id` set to null (they only count latency and cost).
4. Cancel the account's queued or running skill-gap runs in this process. Each one stops at its next
   checkpoint and writes nothing more.
5. Remove its files in `local_results/` (`services/local_user_data.py`): a plan file left from before
   `plan_items`, run folders, cached Agent responses, and project picks, certifications and action plans per run.

Steps 4 and 5 only log a warning if they fail: the account is already gone, and the files are caches.

Known limit: an Agent call already in flight when the account is deleted (for example project picks
on Resources, which take tens of seconds) still finishes and can save one cache file in
`local_results/` afterwards. It holds no account id and nothing reads it again.

New endpoints go in their own router under `app/api/routes/` and are registered in `app/main.py`.
Use `db: Session = Depends(get_db)` for database access; keep business logic out of the route
function. Only origins listed in `CORS_ORIGINS` can call the API from a browser; never use `*`.

The frontend calls each router from a file with the same name in `frontend/lib/api/`
(`routes/health.py` ↔ `lib/api/health.ts`). When you add a router, add its frontend file too.
The frontend finds the API through `NEXT_PUBLIC_API_URL` in `frontend/.env.local`; if you run
the API on another port, update it there and restart `npm run dev`.

## Run the tests

```bash
python -m unittest discover -s tests -v
```

The database tests (`tests/test_*_postgres.py`, e.g. `test_catalog_postgres.py`) run only when `CGPS_TEST_DATABASE_URL` points at a
throwaway local Postgres (they drop and recreate the `public` and `auth` schemas); CI skips them.
Never point it at the shared database.

The account and Skill Gap storage tests (`tests/test_accounts_postgres.py`,
`tests/test_skill_gap_store_postgres.py`) do the same with `TEST_DATABASE_URL`:

```bash
docker run --rm -d --name careergps-test-db -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:17
TEST_DATABASE_URL=postgresql+psycopg://postgres:test@localhost:55432/postgres \
  python -m unittest tests.test_accounts_postgres tests.test_skill_gap_store_postgres
docker stop careergps-test-db
```

To run a live smoke test against the configured Foundry Agent using synthetic files:

```bash
python tests/manual_resume_smoke.py path/to/resume.pdf path/to/resume.docx
```

## Collect job market data

The Market Intelligence feature uses postings from the public Greenhouse, Ashby and Lever job
boards of the companies in `data/companies.yaml` (see ADR-003). No credentials are needed. The
`job_postings` and `ingest_runs` tables must exist (`alembic upgrade head`).

```bash
python -m scripts.ingest_postings                      # every board, about 2 minutes
python -m scripts.ingest_postings --source ashby       # one source
python -m scripts.ingest_postings --company stripe     # one company (name or slug); repeatable
```

Each board is fetched once, one second apart, and synced in its own transaction. Postings that
are no longer listed are marked closed, not deleted, so statistics can cover a date window.
A failed board is recorded in `ingest_runs` and does not stop the run.

**Run it once a day, starting as early as possible.** The job boards only return postings that
are open today, so history begins on the first run. Locally, a cron entry works
(`crontab -e`; replace the path):

```text
0 7 * * * cd /path/to/careergps/backend && .venv/bin/python -m scripts.ingest_postings >> ingest.log 2>&1
```

To add companies, add them to `data/company_candidates.yaml` and run
`python -m scripts.probe_boards`. It prints the boards it finds; `--write` replaces
`data/companies.yaml`. Check each match before committing, since a slug can belong to a
different company with the same name.

## Sync real projects from GitHub

The Resources page and Projects Agent read the `projects` table. Its seed files are
`data/projects.json` (hand-written) and `data/github_projects.json` (imported). The import sources are listed in
`data/project_sources.yaml`: an `idea_list` repo whose README has project tables, or a GitHub
`topic` whose top repos become "contribute to <repo>" projects (supported, but no topic source
is configured).

```bash
export GITHUB_TOKEN=<fine-grained token, no scopes needed>   # optional; raises the rate limit
python -m scripts.sync_github_projects             # every source
python -m scripts.sync_github_projects --source cool_coders --dry-run
```

Skills are assigned by keyword rules in `app/services/github_projects.py`, and a project is
only offered for a role when its own name or description names a skill specific to that role.
The agent sees at most 25 candidates per request, the ones that cover the most
high-priority gaps. For skill-gap analysis recommendations, it receives project IDs,
mapped CareerGPS skill IDs, and estimated hours. The Resources page uses the catalog
for project titles, descriptions, and links.

**Re-syncing.** The script refreshes the seed file. Review changes to
`data/github_projects.json` in a PR, then seed the database to add new projects. Existing
rows stay as they are unless explicitly updated. In the diff, check:

- **Links.** They come from other people's READMEs. Only `https` links to github.com and
  youtube.com are kept (others print `skip`), but a link can still point at the wrong project.
  The script prints `shared link` when two projects link to the same place; fix those with
  `link_overrides` in `project_sources.yaml`.
- **Tags.** Spot-check `supported_skill_ids` on new entries: the card tells students the
  project "closes" those skills.
- **Removed projects.** A project's id is built from its source and title
  (`gh_<role>_<source>_<title>`). If an upstream README renames or drops a project, its id
  changes or disappears from the seed file. Deactivate the old database row if it is no
  longer offered.

Removing a source from `project_sources.yaml` removes its projects on the next sync. Copied
names and descriptions stay under each source's licence; see `data/THIRD_PARTY_NOTICES.md`,
and add a section there for any new source.

## Job posting analysis

### JD quick start on a new computer

This sets up the local backend to call the **existing** Azure Agent named
`job-analysis-agent`, fixed at **version `13`**. The extracted result keeps all **28 fields**
from `app/schemas/job_posting_analysis_v13.json`. Only `locations`, `role_overview`,
`responsibilities`, `qualifications`, `job_conditions` and `compensation` retain nested
structures and evidence. Other scalar fields are direct strings or `null`; `benefits` is a
string or `null`, and `other_relevant_information` is a string array. This repository contains
the local output contract and client code; it does not create an Azure Agent or reproduce
its full remote Instructions/model configuration in a new Azure project.

Use a Git checkout containing this feature. Live testing requires access to the existing
Foundry project and to an already-populated Supabase `job_postings` table. For JD setup,
leave the deployed Agent unchanged and use the existing tables. The résumé Instructions
synchronization, scraper and Alembic migration steps are separate workflows. JD analysis
does not require Tesseract or Ghostscript system tools.

#### 1. Install the local Python environment

Run from `backend/` in the checkout. On macOS/Linux:

```bash
cd /path/to/careergps/backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows PowerShell:

```powershell
cd C:\path\to\careergps\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Python 3.12 or newer is required. An existing activated backend environment can also be
used; its folder name does not have to be `.venv`. Keep subsequent commands in `backend/`.

#### 2. Run offline tests first

This command works in Bash/zsh and PowerShell. It supplies a dummy database URL and blank
Azure endpoints only for this Python process, so it does not require Azure login, a real
Supabase connection string, or a `.env` file. Tests use synthetic inputs, mocked Agents and
temporary local databases; they neither call the remote Agent nor write to Supabase.

```text
python -c "import os, unittest; os.environ.update(DATABASE_URL='postgresql+psycopg://tester:not-a-real-password@127.0.0.1:1/test', JOB_ANALYSIS_PROJECT_ENDPOINT='', JOB_ANALYSIS_ADMIN_TOKEN='', FOUNDRY_PROJECT_ENDPOINT='', FOUNDRY_AGENT_NAME=''); unittest.main(module=None, argv=['unittest', 'discover', '-s', 'tests', '-t', '.', '-v'])"
```

Success ends with `OK`. The full suite includes the six JD test modules plus the existing
backend tests. The reported test count can change as scenarios are added; use the command
result for the current total. Git metadata is needed for repository configuration checks.

#### 3. Configure access for a live test

Copy `.env.example` to `.env` if `.env` does not already exist. Edit these JD settings locally:

| Setting | What to provide |
|---|---|
| `DATABASE_URL` | Existing shared Supabase PostgreSQL connection string, obtained privately |
| `JOB_ANALYSIS_PROJECT_ENDPOINT` | Project endpoint supplied by the owner of the existing version 13 Agent; replace all placeholders |
| `JOB_ANALYSIS_TIMEOUT_SECONDS` | `600`, unless the owner specifies another timeout |
| `JOB_ANALYSIS_LOCAL_DIR` | Base directory, normally `local_exports/job_analyses`; the pipeline always adds `/v13` for its queue and results |
| `JOB_ANALYSIS_ADMIN_TOKEN` | The one-off acceptance command generates its own temporary token; set a private token here when serving the API separately |

The project endpoint has the form
`https://<resource-name>.services.ai.azure.com/api/projects/<project-name>`.
The Agent name/version are already fixed in the code. Résumé `FOUNDRY_*` settings are not
needed for JD analysis. Do not print or share the database URL or management token.

Install [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) if needed, then:

```text
az login
az account show --query name -o tsv
```

Use an account with permission to invoke the existing Agent. Ask the project owner for
access; login alone does not grant it. The shared [Azure authentication and RBAC notes](#3-install-azure-cli-and-authenticate)
also apply to JD calls. Keep all commands on your own computer; no new Azure deployment,
Agent update or database migration is part of this quick start.

#### 4. Choose an existing JP ID with a read-only query

The following command prints up to five current IDs and titles. It uses the protected
read-only source, makes no Agent calls and does not enqueue jobs:

```text
python -c "from itertools import islice; from app.db.session import SessionLocal; from app.services.job_posting_analysis_pipeline import ReadOnlyJobPostingSource; source=ReadOnlyJobPostingSource(SessionLocal); [print(job_id, source.get_posting(job_id)['title']) for job_id in islice(source.iter_ids(batch_size=5), 5)]"
```

Copy an ID from the output, or use another ID known to exist in this same database. If the
list is empty, ask the database owner about available postings before continuing.

#### 5. Run one live acceptance request

**This command sends one real analysis request to version 13 and consumes Azure model
usage.** Supabase access stays read-only; analysis state and files are saved locally. Each
run creates a fresh directory and therefore repeats the model request even for the same
posting. It does not change the Agent definition or schema.

Replace `PASTE_EXISTING_JOB_UUID_HERE` in the code below with the ID selected in step 4.
For macOS/Linux, paste the complete command. For PowerShell, save just the Python content between `python - <<'PY'` and the final `PY`
as `backend/local_tests/accept_jd_v13.py` (create `local_tests/` if needed), then run
`python local_tests/accept_jd_v13.py` from `backend/`. That helper remains ignored by Git.

```bash
python - <<'PY'
import json
import os
from pathlib import Path
import secrets
import sys
from uuid import UUID, uuid4

job_id = "PASTE_EXISTING_JOB_UUID_HERE"
backend = Path.cwd()
if not (backend / "app" / "main.py").is_file():
    raise SystemExit("Run this command from backend/.")
sys.path.insert(0, str(backend))

folder = (backend / "local_exports" / f"acceptance_v13_{uuid4().hex[:8]}").resolve()
folder.mkdir(parents=True)
# Set overrides before the first app import/settings read. The .env file is unchanged.
token = secrets.token_urlsafe(32)
os.environ["JOB_ANALYSIS_LOCAL_DIR"] = str(folder)
os.environ["JOB_ANALYSIS_ADMIN_TOKEN"] = token
print("Directory:", folder, flush=True)

try:
    try:
        job_id = str(UUID(job_id))
    except ValueError:
        raise SystemExit("Replace job_id with an existing UUID from step 4.")

    from app.core.config import get_settings

    endpoint = get_settings().job_analysis_project_endpoint or ""
    if not endpoint.strip() or "<" in endpoint or ">" in endpoint:
        raise SystemExit("Set JOB_ANALYSIS_PROJECT_ENDPOINT in .env first.")

    from fastapi.testclient import TestClient
    from app.api.deps import get_job_analysis_pipeline
    from app.main import app
    from app.services.job_posting_analysis_agent import AGENT_VERSION
    from app.services.job_posting_analysis_pipeline import JobPostingNotFoundError

    assert AGENT_VERSION == "13"
    pipeline = get_job_analysis_pipeline()
    try:
        posting = pipeline.get_posting(job_id)
    except JobPostingNotFoundError:
        raise SystemExit("Job ID not found. No Agent request was sent; choose another ID.")

    (folder / "input.json").write_text(
        json.dumps(posting, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Company:", posting["company_name"], flush=True)
    print("Job:", posting["title"], flush=True)
    print("Calling version 13; please wait...", flush=True)

    # TestClient runs the real FastAPI route in-process; uvicorn is not needed.
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/job-postings/{job_id}/analyze",
            headers={"X-Job-Analysis-Token": token},
            json={"force": False},
        )

    response_file = folder / "response.txt"
    response_file.write_text(response.text, encoding="utf-8")
    print("HTTP:", response.status_code)
    try:
        result = response.json()
    except ValueError:
        raise SystemExit(f"Response is not JSON. Inspect {response_file}")

    print("Status:", result.get("status"))
    print("Error:", result.get("error_message") or result.get("detail") or "")
    if response.status_code != 200 or result.get("status") != "succeeded":
        raise SystemExit("Acceptance failed. Keep this directory for diagnosis.")

    output = folder / "v13" / "results" / f"{job_id}.json"
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert len(saved) == 28, "Expected 28 output fields."
    assert saved["id"] == job_id, "Posting ID mismatch."
    assert saved["benefits"] is None or isinstance(saved["benefits"], str), (
        "Expected benefits string or null."
    )
    assert saved == result["structured_data"], "File/API result mismatch."
    print("Fields:", len(saved))
    print("Result:", output)
    print("Acceptance: PASSED")
except Exception as error:
    # Avoid exposing raw database/SDK exceptions or credentials.
    print("Stopped:", type(error).__name__)
    print("Inspect local files in:", folder)
    raise SystemExit(1)
PY
```

Expected success:

```text
HTTP: 200
Status: succeeded
Error:
Fields: 28
Result: .../v13/results/<job-id>.json
Acceptance: PASSED
```

Keep `input.json` (the preflight JP), `response.txt` (the API response), and
`v13/results/<job-id>.json` in the printed directory for content/evidence review. A local
`v13/queue.sqlite3` also records status and safe errors. `succeeded` confirms that the current
local checks passed; useful-information coverage and requirement meaning still need sample
review. This is an in-process API test; testing a separately hosted HTTP server is a
separate step.

For a persistent local HTTP server, configure `JOB_ANALYSIS_ADMIN_TOKEN` in `.env` with a
private value (generate one locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`),
then follow [Run the API](#run-the-api) and supply `X-Job-Analysis-Token` when calling the JD
endpoint. These live commands do not run automatically during installation or offline tests.

### JD implementation and behavior

The JD implementation follows the résumé feature's route/schema/Agent/pipeline layout:

| File | Responsibility |
|---|---|
| `app/api/routes/job_postings.py` | HTTP submission, authorization and error responses |
| `app/schemas/job_posting_analysis.py` | Request/response models and strict JSON/schema validation |
| `app/schemas/job_posting_analysis_v13.json` | Active 28-field version 13 output contract; the v10 schema remains as a historical reference |
| `app/services/job_posting_analysis_agent.py` | Fixed Agent invocation and local evidence/compensation checks |
| `app/services/job_posting_analysis_pipeline.py` | Read-only JP source, orchestration and the results destination hook |
| `app/services/job_analysis_results.py` | Saving results to the database, failure/duplicate exclusions, and choosing the weekly batch |
| `app/services/local_job_analysis_store.py` | Local queue/results, heartbeats and interruption recovery |
| `scripts/job_posting_analysis_worker.py` | Batch processing, queue-only submission, and the weekly `--sample` run |

HTTP requests and the worker share the same pipeline and validation. The six JD test
modules cover Agent/validation, pipeline/source, store/recovery, HTTP, worker/CLI and storage schema.

The JD pipeline reads all 25 fields from an existing `job_postings` row, calls
`job-analysis-agent` version `13`, validates the response, and saves its unchanged 28-field
JSON locally. Each posting uses an independent Azure conversation with a default 600-second
request timeout and no SDK retries. The request does not override the deployed Agent's
instructions, model, reasoning or response format.

Source reads use short PostgreSQL transactions with `SET TRANSACTION READ ONLY` and a
connection-scoped SELECT guard. Sessions close before Agent calls. This restriction applies
to JD analysis; the existing scraper still has its own source-data writes. Results are written
through a separate session (`DatabaseResults`), never through the source connection.

Configure these independent JD settings using the placeholders in `.env.example`:

| Setting | Purpose |
|---|---|
| `JOB_ANALYSIS_PROJECT_ENDPOINT` | Foundry project hosting the job analysis Agent |
| `JOB_ANALYSIS_AGENT_NAME` / `JOB_ANALYSIS_AGENT_VERSION` | Saved Agent to call, default `job-analysis-agent` / `13`; the output contract is v13 either way |
| `JOB_ANALYSIS_TIMEOUT_SECONDS` | Agent request timeout, default 600 |
| `JOB_ANALYSIS_ADMIN_TOKEN` | Private server-only HTTP management token; blank disables submission |
| `JOB_ANALYSIS_LOCAL_DIR` | Base directory; relative paths resolve from `backend/`, and the pipeline always adds `/v13` |

Azure authentication uses the caller's identity. Never put the management token or database
credentials in frontend code or `NEXT_PUBLIC_*` variables. Normal API requests and workers
make real Azure calls and consume model usage; automated tests inject a fake Agent.

### Local storage and future Supabase save interface

The default base directory is `backend/local_exports/job_analyses/`, ignored by Git.
The pipeline always adds the version subdirectory, including when `JOB_ANALYSIS_LOCAL_DIR`
points to an explicitly configured older directory:

```text
job_analyses/
  v13/
    queue.sqlite3           # v13 local queue, ownership, last result and safe errors
    results/<job-id>.json    # complete 28-field JSON; evidence in six complex fields
```

Existing v10 files and queues are retained without conversion or automatic reanalysis.
Do not add `/v13` to the configured base yourself. A new v13 queue does not reuse earlier
results or states. The worker now discovers only the three focused title families and defaults
to at most three new queue entries and three processing attempts per invocation. A new version
cache can still cause fresh model calls for eligible jobs. Stop older workers/API processes
before switching; run offline tests first and start live processing only when ready.

The queue survives restarts and permits one current attempt per posting. Failed refreshes
retain the previous successful result. JSON writes use a temporary file and replacement;
SQLite remains the committed source of truth during interruption recovery.

### Database results and the weekly run

A validated result is saved to `job_postings_analyses` and its five lists in one transaction
(`app/services/job_analysis_results.py`), before the local queue marks it done; a re-analysis
replaces the posting's rows. If that save fails, the posting stays queued. An answer that fails
validation is recorded in `job_analysis_exclusions` (reason `failed`) and is not sent again until
the posting's `content_hash` changes.

The weekly GitHub Actions workflow (`.github/workflows/ingest-postings.yml`) runs the ingest and
then `python -m scripts.job_posting_analysis_worker --sample`, which:

1. Reads focus-title postings first seen in the last 90 days (`--window-days`).
2. Skips postings already analyzed at their current text, and failures whose text is unchanged.
   Postings analyzed at an older text are re-analyzed with leftover budget (step 4).
3. Records postings with the same lowercased title and description as one already analyzed (or
   chosen) as `duplicate` instead of analyzing them.
4. Gives each role a budget of 50 analyses per run (`--per-role`): new postings first, one company
   at a time, newest first; leftover budget re-analyzes postings whose text changed. Agent cost is at most 150 calls a week however large
   the ingest grows, and every run adds the newest postings; demand statistics should use the
   most recent analyses per role (about 400 per role keeps a percentage within ±5 points).
5. Analyzes the chosen postings `--concurrency` at a time (default 6), at most `--max-jobs` per run,
   and records one `job_analysis.ran` audit row with the counts.

A last workflow job, `python -m scripts.build_demand_snapshot`, recounts skill demand from up to 400
analyzed postings per role (companies taking turns, newest first) with the frozen rules in
`scripts/demand_rules`, and saves it to `market_demand_snapshots` when the sample changed. Every
deploy also builds one, so a snapshot always exists. The API serves the newest snapshot within five
minutes (`app/services/skill_gaps/market.py`) and keeps serving the last one it read if the database
is briefly unreachable. Each skill-gap run records the snapshot it was scored with
(`demand_snapshot_fingerprint`); a new snapshot does not invalidate saved runs. `--dry-run` prints
the sample and the biggest changes without saving.

The workflow signs in to Azure as `id-careergps-api` (the identity with Foundry User), and needs
`JOB_ANALYSIS_PROJECT_ENDPOINT` in the `BACKEND_ENV` secret.

The repository now includes schema-only PostgreSQL models and migration `7d2c91a4e8b6`
(after the résumé migration `02a858fed0df`): one `job_postings_analyses` parent and five
ordered detail tables. The parent has exactly **10 columns**, including required backend-supplied
`agent_version` and `analyzed_at`. Copied source metadata and `is_open` are removed; reads join
`job_postings` and use its `closed_at IS NULL`. `source_content_hash` retains the analyzed input
version. Company/title/department use source values, while per-item compensation stores extracted
currency and period; the five corresponding Agent scalar fields are omitted from the relational
projection. Agent-only enrichment and exact salary summaries remain in the complete local JSON.
The Agent still returns exactly 28 fields. See [JPA storage schema](../docs/decisions/JPA-STORAGE-SCHEMA.md)
for field mapping, constraints, query examples and offline verification. The pipeline saves validated
results to these tables (see "Database results and the weekly run" below).

### Analyze one posting through HTTP

`POST /job-postings/{id}/analyze` requires `X-Job-Analysis-Token` matching the server token.
It waits for analysis and returns `job_posting_id`, `status`, `structured_data`, `error_message`.
The inner `structured_data` is the frozen contract in `app/schemas/job_posting_analysis_v13.json`.
Use a client timeout that accommodates the Agent timeout.

- No body or `{}` reuses existing local results. `{"force": true}` explicitly retries finished work.
- Success or a saved analysis failure returns HTTP `200`; inspect `status`, not HTTP code alone.
- A job already running returns `202` without another Agent call; force does not take it over.
- Unknown source IDs return `404`, invalid requests `422`, lost ownership `409`, and source/local
  storage failures safe `503` messages. A blank server token disables the endpoint.

### Bounded discovery and worker processing

From `backend/`, enqueue eligible source IDs without making Agent calls:

```bash
python -m scripts.job_posting_analysis_worker --enqueue-only
python -m scripts.job_posting_analysis_worker --enqueue-only --limit 10
```

`--enqueue-only` defaults to at most **3 new queue entries**, does not require an Azure
endpoint and never processes jobs. `--batch-size` (default 500) and `--limit` apply only
to this mode; it cannot be combined with `--once`. The limit counts newly inserted entries,
not source rows read. Repeated explicit invocations can add more entries.

Automatic discovery and worker consumption are limited to titles containing a whole-word,
case-insensitive **Software Engineer**, **Data Analyst** or **AI Engineer** phrase.
Whitespace/hyphens between the words and surrounding qualifiers (e.g. Senior or Intern)
are accepted. This is a pre-Agent title heuristic, not the Agent's `job_family` classifier;
related titles such as Machine Learning Engineer or SDE may be excluded. It does not impose
an internship-only or open-posting-only filter. A single posting outside this scope can
still be analyzed through the explicit, token-protected HTTP endpoint.

Discovery uses ID keyset pages, closes source sessions between pages, and preserves every
existing local state, including failed entries. It does not rely on ingestion timestamps.
Existing IDs whose contents change are not automatically reanalyzed.

Run the worker with a finite per-invocation budget:

```bash
python -m scripts.job_posting_analysis_worker --once
python -m scripts.job_posting_analysis_worker
python -m scripts.job_posting_analysis_worker --max-jobs 10 --scan-seconds 60
```

`--once` permits at most one processing attempt and one new queue entry. Otherwise the
default is **3 processing attempts and 3 new queue entries over the entire invocation**;
`--max-jobs N` explicitly changes that budget. These are separate budgets: a large existing
queue cannot bypass the processing cap, and periodic scans cannot reset either cap.
Failures, lease losses and raced attempts conservatively consume processing budget even
when no Azure request ultimately occurs. Increasing the cap or restarting the worker can
consume additional quota; it is not a daily or team-wide spending limit.

Startup recovers expired work and scans eligible IDs. The worker rechecks title eligibility
before the Agent call, including for previously queued jobs. Out-of-scope entries remain
queued and are skipped without an Agent call. Between jobs, periodic mode rescans every
60 seconds by default, so long model calls can delay scans. Legacy queued titles are checked
in batches, and excluded IDs are cached until the next scan so idle polls do not repeatedly
read every unrelated posting. The next scan reevaluates changed titles. It exits when its processing
budget is exhausted; when no eligible work is available it waits and polls (use `--once`
for a non-waiting check). Ordinary failed analyses do not automatically retry or block
other jobs. No scheduler or service is installed.

The worker exits with status 1 if its completed budget included a failed analysis or a lost
lease; otherwise budget completion returns 0. `--once` with no eligible work also returns 0.

### Interrupted task recovery

Each running attempt has a unique token and a 120-second lease, renewed by a background
heartbeat every 40 seconds. Ctrl+C/`SystemExit` requeues its owned attempt when cleanup can run.
After an abrupt exit, the next worker startup/scan or POST for the same ID recovers an expired
attempt. Valid live leases are preserved, and expired or superseded attempts cannot renew or
save late results.

Recovery restores the export from the last committed SQLite result, or removes an uncommitted
first export, before requeuing. Filesystem errors leave recovery pending. A worker
that loses ownership consumes one attempt from its budget and, if budget remains, waits
and rescans; `--once` returns failure. Other storage errors stop it.
A model response cannot be resumed midway: recovery repeats the whole JD analysis and may
incur another Azure charge if the earlier request completed remotely.

Use local storage on one machine with a correct clock. Stop older local workers/API processes
before switching versions. Normal v13 configuration opens its own queue under `/v13`; it does
not open or migrate the old v10 queue. SQLite queue initialization is local and is not a
Supabase migration.

### Output validation and evaluation limits

Before a new result is saved, local checks enforce:

- Strict JSON, the v13 schema, direct posting identity, nonblank values and correct null
  handling. Only the six complex fields require evidence; `benefits` must be a string or `null`.
- Exact contiguous evidence excerpts from actual decoded source fields; numeric/boolean
  evidence must match its complete JSON scalar representation. No quote rewriting occurs.
- Exact direct copies for the 13 copied metadata fields, without evidence wrappers; qualification
  categories must be nonempty and unique.
- Nonnegative monetary bounds in the correct order, nonblank optional compensation strings,
  and consistency between populated salary summaries and reported base-pay arrangements.
  Unknown summaries remain allowed; currency/period/amounts are not guessed or repaired.

A rejected response becomes a local failed record with bounded rule codes and field paths.
It is not exported as new structured data and cannot replace a previous successful result.
Cached results and older exports are not retroactively revalidated. The Agent adapter receives
a separate copy of the original source snapshot, so input mutation cannot bypass quote checks.

These rules verify structure and provenance. They cannot prove that a paraphrase, requirement
level, AND/OR logic, workplace classification, salary amount/period or completeness is correct.
Direct fields without evidence are still required to be input-supported by the Agent contract;
local validation does not prove their semantic support.
Separate sample review remains necessary. Earlier v10 live acceptance results do not validate
the new v13 format. The offline suite uses simulated Agent responses; any real v13 acceptance
request is a separate, explicit step. Real input/output files stay in ignored local exports.

Formal tests under `tests/` use synthetic inputs, fake Agents and temporary local databases.
Project-wide ignore rules cover `local_tests/`, `local_exports/` and `.venv*/`. Personal
helpers `backend/fetch_jds_local.py` and `backend/view_jds_local.py` belong in your own
`.git/info/exclude` (or the path returned by `git rev-parse --git-path info/exclude`), not
the shared `.gitignore`. Add these local rules if you keep those helpers:

```text
/backend/fetch_jds_local.py
/backend/view_jds_local.py
```

This exclude file is local Git configuration and is not committed or distributed.
The unrelated existing résumé tests are unchanged.

## Users and résumé tables

- `users.id` is the student's Supabase Auth id (`auth.users.id`). Supabase keeps the password; the
  `users` row holds the onboarding answers and is created when onboarding is confirmed.
- Only résumés the student confirmed ("Looks right") are stored. Unverified Agent output and the
  extracted text are never saved.
- `resumes.confirmed_data` keeps all 13 sections as confirmed and is the source of truth. The child
  tables (`resume_experiences`, `resume_educations`, `resume_projects`, `resume_achievements`,
  `resume_skills`) hold the parts the agents query. `app/services/resume_children.py` builds them from
  `confirmed_data` in the same transaction that saves the résumé. Languages, publications, research
  interests and "other" stay only in `confirmed_data`.
- `resume_skills` has one row per place a skill was found. For now that's the Technical Skills list
  (`listed`) and each project's technologies (`project`); skills mentioned in experience, education or
  certifications aren't extracted yet. `normalized_name` is the trimmed, lowercased name, without aliases.
- Résumés stored before the child tables were filled, or after the rules in `resume_children.py`
  change, are rebuilt by the database owner with:
  ```bash
  python -m scripts.backfill_resume_children --dry-run   # checks every row in the database, then rolls back
  python -m scripts.backfill_resume_children             # one transaction per résumé; safe to re-run
  ```
  It prints only résumé ids and row counts.
- A student keeps every résumé version. `destinations` has one row per (user, role) with the
  `resume_id` that role is matched against; several roles can use the same résumé, and a résumé in
  use can't be deleted. `users.target_role` selects the destination the app shows.
- `GET /me/resume?job_family=ai_engineer` is the existing read-only endpoint for the confirmed
  résumé used by that direction. The bearer token identifies the account; the backend resolves
  `destinations(user_id, job_family)` and checks ownership of the referenced résumé. The response's
  `classification` is validated from `resumes.confirmed_data`, not from browser data, derived
  child tables or a local skill-gap report. It needs no analysis report and calls no Agent.
  A missing/invalid token returns 401, an account without onboarding returns 403, and a missing
  or inaccessible résumé returns 404. An omitted `job_family` uses the account's target role;
  callers testing another selected direction must pass it explicitly.
  Run `python -m unittest tests.test_me -v` for authentication, direction and ownership coverage.
  Those tests use synthetic data; checking a real Supabase record is a separate read-only
  comparison. Never run `test_accounts_postgres` against Supabase: it requires a disposable DB.
- The `users.id → auth.users` foreign key exists only in the migration; `migrations/env.py` stops
  autogenerate from proposing to drop it. It also never proposes dropping a table that has no model:
  write table drops by hand.
- `POST /me` reads `auth.users` (`email_confirmed_at` and `created_at`, the terms consent time)
  directly. That works with the `postgres` role used now; a limited database role for the backend
  will need `SELECT` on `auth.users`, or those two columns.

## Skill Gap result tables

The API keeps every Skill Gap run in three tables (migration `df5726089a8e`, contract
`docs/contracts/skill-gap-run-storage.schema.json` v3). `app/services/skill_gaps/run_store.py` writes
them: `DbRunStore` for the API, `JsonRunStore` (the original local files) for tests and tools that
build a `SkillGapRunManager` with a folder.

| Table | One row per | Holds |
| --- | --- | --- |
| `skill_gap_runs` | analysis of one résumé for one role | status, versions, the résumé snapshot, the full v12 `report` the API returns, the merged Agent answer, `match_score` |
| `skill_gap_run_branches` | skill-group Agent of a run (foundation, lifecycle, systems) | Agent and model, tokens, timings, the group's raw answer and its checks |
| `skill_gap_results` | core skill of a completed run | evidence kind, strength, gap, grade, demand, priority and rank, plus the details and quoted `evidence` as JSONB |

- Every run is kept (history). Deleting a résumé deletes its runs, branches and results.
- `skill_gap_results` copies `user_id` and `job_family` from its run (checked by a foreign key), so
  queries such as "this user's weakest skills" or "testing across all Software Engineer students"
  need no join. `report` and the result rows are written together and never change afterwards.
- A scored skill always has strength, gap, grade and priority; a skill that needs confirmation has
  none of them and no rank (`ck_skill_gap_results_scored_values`).
- Agent answers and quotes come from students' résumés: personal data, never log them.

How a run is written (each step is one short transaction; none is open while an Agent runs):

1. Queued: the run row, with the résumé snapshot and the versions it depends on. The database
   allows one queued or running run per résumé, role and configuration, so a duplicate request
   reuses the active run instead of paying for another.
2. Running: status, phase, model calls and the three branch rows are updated as the Agents work.
3. Completed: one transaction saves the report, the merged answer, the merge audit and
   `match_score`, each branch's raw answer, checks and tokens, and one `skill_gap_results` row per
   skill (`app/services/skill_gaps/persistence.py` builds the rows). A failure here leaves the run
   as it was and marks it failed.
4. Restart: runs still queued or running are marked failed ("start a new analysis"); nothing is
   retried automatically.

Still local, in `local_results/web_skill_gaps/<run>/`: each branch's input, raw response and checks,
and the shared `_branch_cache/` that reuses a group's answer. Runs saved only as local JSON before
this change are not shown by the app.

## Catalog tables

Certifications, school courses, student organizations and projects live in the
`certifications`, `school_courses`, `student_orgs` and `projects` tables. Online courses are
read from `data/resources.yaml`.

The project table stores stable IDs, display order, active status and project metadata
(including CareerGPS skill IDs). Until the project table exists and has rows, the app
reads the project seed files. A catalog with all project rows deactivated stays empty.

- Ids are the slugs from the data files (`aws-cloud-practitioner`, `uw-cs-320`) and never change.
  School courses come from `data/resources.yaml` and the course guide data in `data/uw_courses`
  (see "UW–Madison courses" below).
  Rows are never deleted: a resource that is no longer offered gets `active = false`, and the API
  stops listing it. To rename one, add a new row and deactivate the old one.
- `skills` is JSONB: per job family for certifications, a plain list for courses and clubs. Skill ids
  are checked against the core skill catalog when a row is written, not by the database. A course
  may have no skills (seminars, research); it is stored but never shown as a way to close a gap.
- `school_courses` also has `course_code` (`COMP SCI 400`, or `COMP SCI/E C E 552` when
  cross-listed), `credits` (`3`, `1-3`) and `last_taught` (`Fall 2025`), copied from the course
  guide; empty for courses added by hand. Prerequisites are not stored. A course whose
  `last_taught` is older than the last four fall/spring semesters is not listed
  (`app/services/course_listing.py`). The four semesters are counted back from the day the guide
  data was retrieved (`"retrieved"` in `data/uw_courses/comp_sci.json`), not from today: see
  "UW–Madison courses" below.
- `catalog_versions` holds the certification catalog version, which `GET /certifications/catalog/{family}`
  returns. It changes only when a field the recommendations use (name, provider, url, cost, level,
  skills, active) changes.
- Certification recommendations (`POST /certifications/recommendations`) use no Agent and no cache:
  `app/services/certifications/ranking.py` matches each certification's skills to the run's scored
  gaps and picks up to three, each adding the most gap priority not covered by an earlier pick. A
  gap here is the same as on the Gaps page: a scored skill with a positive gap and evidence below
  0.7 (`STRONG_STRENGTH` in `frontend/lib/career.ts`); stronger skills are strengths and never drive
  a pick. If the catalog cannot be read (for example a local data file), the endpoint answers 503.
  The Resources page shows those three first and the rest of the catalog under "More certifications".
- Online course recommendations (`POST /resources/online-courses/from-skill-gap` with a `run_id`)
  use the same rule (`cover` in `ranking.py`) over the role's online courses, so the three picks
  cover different high-priority gaps instead of all teaching one skill. The run checks are the same
  as for project picks (owner, current résumé, completed). The page shows them first and the rest
  under "More online courses".
- The API caches what it reads for 5 minutes (`app/services/catalog_store.py`). While the tables are
  missing or all three are empty, it reads `data/certifications.json` and `data/resources.yaml`
  instead and logs a warning. On other database errors it keeps the last catalog it read, or answers
  503 if it has none.
- Write rows through `app/services/catalog_writes.py`: it validates skills, keeps `sort_order`,
  changes the version, and clears the cache after the caller commits.

Load the data files into the tables (one transaction; safe to re-run):

```bash
python -m scripts.seed_catalog --dry-run   # report what would change, then roll back
python -m scripts.seed_catalog             # add missing rows; existing rows are left alone
python -m scripts.seed_catalog --update    # also overwrite existing rows with the files' values
```

It prints only table names and counts. On the shared database, the database owner (currently
Abanish) runs `alembic upgrade head` and then `python -m scripts.seed_catalog`, after the PR is
merged into `dev`. Until then the app keeps reading the files.

### UW–Madison courses

Every COMP SCI course in the UW–Madison course guide (https://guide.wisc.edu/courses/comp_sci/) is
in `data/uw_courses/comp_sci.json`: code, title, credits, description and Last Taught. The current
file was parsed from a Wayback Machine copy of that page captured on 2026-10-13 (the guide itself
did not load); links point back to guide.wisc.edu. Skill tags are in
`data/uw_courses/comp_sci_skills.json`, one entry per course number, with the phrase from the
description that supports them. `seed_catalog` writes these courses to `school_courses` as
`uw-cs-<number>`.

**Refresh the data once a semester**, after the guide shows the new term in Last Taught. Last
Taught is only as new as the file, so the list of courses is decided as of the file's `retrieved`
date: a course taught in one of the four fall/spring semesters up to that date is listed. Without a
refresh the list stays as it was on that date. It does not shrink as time passes, but it also
doesn't pick up new courses or drop ones the department stopped teaching. With more than one
subject file, the oldest `retrieved` date is used for all of them.

To refresh them:

```bash
# 1. Save https://guide.wisc.edu/courses/comp_sci/ from a browser ("Webpage, HTML Only"); don't commit it.
python -m scripts.parse_uw_guide "<saved page>.html" data/uw_courses/comp_sci.json
# 2. Tag new courses (needs the agy CLI; uses its Gemini subscription, so ask first; never in CI).
python -m scripts.tag_uw_courses --dry-run     # print the prompt, call nothing
python -m scripts.tag_uw_courses               # tag courses that have no entry yet
# 3. Review the tags file, then load the changes.
python -m scripts.seed_catalog --update
```

Commit both JSON files in the same PR: the API reads `retrieved` from the deployed file, and the
database owner runs `seed_catalog --update` on the shared database after the merge.

The tagger only accepts skill ids from the core catalog and checks that each quote appears in the
description. Tags follow the description only, so a course gets no skill that its description
doesn't name. Exception: COMP SCI 412, 513, 514, 525 and 526 (numerical methods and optimization)
were tagged `math_statistics` by hand; `tag_uw_courses --all` would overwrite that.

## Taken courses

`student_courses` records the school courses a student has taken: one row per student and course,
for every role. `source` says how it was added: the Taken button on a course card (`manual`), a
confirmed résumé match (`resume`), or a plan item marked done (`plan`; one way: un-marking it keeps
the row). The course stays in `/resources` and `/plan`; the browser hides taken courses from the
Resources lists and the gap cards, and the gap card says "You took X, which covers this". Skill-gap
scores don't change.

- `GET /me/courses`, `PUT /me/courses/{course_id}` (`{"source": "manual" | "resume"}`, optional),
  `DELETE /me/courses/{course_id}`. `PUT` answers 404 for a course that isn't in `school_courses`
  or that belongs to another school than the student's university.
- `GET /me/courses/resume-matches?job_family=…`: listed courses whose name or code appears where
  that role's résumé lists courses, not taken yet. A regex, no model call; nothing is saved until
  the student confirms. "Not now" is remembered in the browser only (`localStorage`, one list
  per account), so the question comes back on another device.
  - Where: the text under an education entry, and any other text from a line that starts with
    "Coursework", "Courses" or "Relevant coursework / courses" on. Many names are everyday
    phrases ("Machine Learning"), so the skills, project and experience sections are not searched
    ("Built a site that ranks UW courses using machine learning" finds nothing).
  - Codes: "CS 400", "COMP SCI 400", "Comp. Sci. 400, 540 and 577", in the same text.
  - How names compare: case and punctuation don't matter, a leading "Introduction to" / "Intro
    to" may be left out, and the part before a colon is enough ("Database Management Systems").
    A one-word name ("Algorithms") must be a whole list item; items end at `, ; : | / ( )`, a
    bullet, a new line, a sentence-ending `.`, a dash with spaces around it (` - `, ` – `, ` — `)
    and, for one-word names, "and" / "&" ("Algorithms and Operating Systems"). A name inside a
    longer matched name doesn't count ("Matrix Methods in Machine Learning" is not also "Machine
    Learning"). A name two courses share ("Computer Vision": 566 and 766) gives the
    lowest-numbered one.
  - Not found: shortened names ("Databases", "Data Structures"). A sentence under an education
    entry that uses a course name ("built a machine learning model") is found by mistake; the
    student answers "Not now".

## Action plan Agent

`POST /action-plans/suggestions` builds one suggested action plan for the latest completed Skill Gap run
of a direction. The `/plan` page shows it on request; nothing is saved until the student adds it.

**What goes in.** The run's top gaps, by name and in priority order (no scores or grades), and
*candidates*: the specialists' own shortlists, never the whole catalog.

| Type | Shortlist | Cap |
| --- | --- | --- |
| project | the project Agent's shortlist (`resources_agent._candidates`), its picks first | 20 |
| certification | the role's certification catalog (`certifications.catalog.for_family`), the skill-match picks (`certifications.ranking.rank`) first | 12 |
| school course, online course, student org | the Resources list (`resources.resources_for`) | 8 each |

Project Agent picks come from its per-run cache (`local_results/project_recommendations/`); without
one, the free rule ranking stands in. No specialist Agent is called. The top gaps follow the Gaps page
(`certifications.ranking.top_gaps`: a positive gap and evidence below 0.7). Taken school courses and plan items marked done are removed; saved-but-not-done items stay.
When the project Agent's shortlist gets shorter, revisit `PROJECT_CAP` in `services/action_plans/candidates.py`.

**What comes out.** One `balanced` plan: an ordered main path (`steps`, the first is "now") and
`alongside` (clubs). Composition: 2–3 projects, 1–2 classes, 1–2 online courses, 1–2 certifications and
1–2 clubs, each only when a candidate exists and never padded. Order: learn, then prove, then certify.
Each item has a mentor-voice `reason`, or `""` when there is none (rule plan, filled-in step); the card
then shows only the skills it closes. `covered_skill_ids`, `project_hours` and `uncovered_skill_ids`
are computed in Python, never by the Agent.

**Saving it.** Two separate buttons. "Add all to my plan" calls `PUT /plan/suggested` (`job_family`, `steps`,
`alongside`) once: in one transaction, every saved item of the role loses its `plan_items.position`
(migration `87997d3ab0f7`), new ids are saved, and `steps` get positions 1..N. Done items stay done. Any id not
in the student's resources → 404 and nothing is saved. It creates no saved plan. "Save plan" calls
`POST /plan/saved` and only keeps the snapshot (see [Saved action plans](#saved-action-plans)); the student's
plan is unchanged. `PUT /plan/items/{id}` (one card) never sets a position, so a single step slots in by gap.

**Flow** (`services/action_plans/`):

```text
gaps → candidates.py (shortlists) → agent.py (action-plan-agent) → validation.py → planner.py (cards, totals, cache)
                                                └─ error, bad answer or not configured → rules.py (free rule plan)
```

- `validation.py` keeps only candidate ids and skills each candidate really closes, puts clubs in
  `alongside`, drops items over a type's maximum and fills a missed minimum with the best-ranked unused
  candidate (with an empty `reason`). A filler goes before the first step that
  should come after it (biggest gap, then learn → prove → certify); the Agent's own steps keep their order.
- Only Agent plans are cached, at `local_results/action_plans/{run_id}/{key}.json`. The key hashes the
  Agent input, `Instructions.md`, `response-format.json` and the Agent version, so a taken course, new
  specialist picks, a prompt edit or a new version gets a fresh plan. Rule plans are never cached. The cache
  is best-effort: if it can't be read or written, the student still gets the plan (the Agent is just
  asked again next time).
  One lock per run: two requests at once make one Agent call.
- Errors: 404 no run for the direction, 409 run running or failed, 503 storage unavailable. An Agent
  failure is not an error: the answer is the rule plan with `"source": "rules"`.
- `POST /action-plans/suggestions/stream` returns the same plan as NDJSON for the live view: one
  `{"type": "stage"}` line per build stage (`gaps` with the gap names, `candidates` with counts per type
  and up to 12 catalog titles, then `cached`, or `agent` → `checking`, or `rules`), then a `result` line
  (`{"suggestions": …}`) or an `error` line (`{"status", "detail"}`). Run and storage problems are still
  plain 404/409/503 before streaming starts. The stages come from `planner.suggest(..., on_event=...)`.

**Configuration** (`backend/.env`, see `.env.example`): `ACTION_PLAN_FOUNDRY_PROJECT_ENDPOINT`,
`ACTION_PLAN_FOUNDRY_AGENT_NAME` (default `action-plan-agent`) and `ACTION_PLAN_FOUNDRY_AGENT_VERSION`
(`latest`, or a number to pin one). Without an endpoint, every request gets the rule plan.

**Changing the prompt.**

1. Edit `app/prompts/action_plan/Instructions.md` (and `response-format.json` if the shape changes;
   `tests/test_action_plan_schemas.py` keeps it in sync with `app/schemas/action_plans.py`).
2. In the Foundry portal, paste both into `action-plan-agent` (model gpt-6-luna, reasoning medium,
   no tools, response format JSON schema) and save.
3. Run the live check with fake data (needs `az login`; not part of CI):
   ```bash
   python -m tests.manual_action_plan_smoke   # input: docs/contracts/action-plan-input.example.json
   ```
   It prints the plan, counts per type, what the checks dropped or filled, and text-rule warnings.
   Fills or warnings mean the prompt needs work.

### Saved action plans

A student can save a suggested plan as a named snapshot and keep several per role, in `saved_plans`
(migration `7d3e9a1c5b28`, `app/services/saved_plans.py`, routes in `app/api/routes/saved_plans.py`).
A row keeps what the suggestion had: title, summary, `mode` (`full`/`selected`), the gaps it was built
for (`skill_ids`), `source` (`agent`/`rules`), the Skill Gap run id, and `steps`/`alongside` as JSONB
lists of `{resource_id, skill_ids, reason}` in order. A snapshot never changes after it is saved.

| Endpoint | Does |
| --- | --- |
| `POST /plan/saved` | Save a plan as a snapshot only; `plan_items` is unchanged. 201 with the card; 404 for a resource not in the student's catalog; 422 if an item closes a gap the plan wasn't built for |
| `GET /plan/saved?job_family=` | The role's plans, newest first, archived ones included |
| `GET /plan/saved/{id}` | One plan with each step's resource card (`null` if it left the catalog) and done state |
| `PATCH /plan/saved/{id}` | `{"archived": true/false}`; archiving again keeps the first `archived_at` |
| `POST /plan/saved/{id}/follow` | "Add to my plan": add this plan's steps to `plan_items` in its order, like "Add all" (`plans.apply_order`); 409 if none of its steps is left |
| `DELETE /plan/saved/{id}` | Delete the snapshot only; its resources and their done state stay |

- **Status and progress are computed, never stored.** Done state belongs to the resource
  (`plan_items.status`), so finishing a course counts in every plan that has it. `total` counts the plan's
  steps and alongside items still in the student's catalog; `done` those marked done; `percent` is rounded.
  Status: `not_started` (0 done), `in_progress`, `completed` (all done). Archiving is separate (`archived_at`).
  A plan that is only saved stays at 0% until its steps are on the plan and marked done (a step already done
  counts at once).
- Another student's plan id is a 404. `skill_gap_run_id` is provenance only, not a foreign key: runs go
  with their résumé, and a saved plan outlives a new upload. Deleting the account deletes its saved plans.
- The browser sends the suggestion it shows (`savedPlanBody` in `frontend/lib/api/saved-plans.ts`); it is
  the student's own copy, so it is checked for shape and the catalog, not built again.

## Agent call metrics

Every Foundry Agent request (`responses.create`) writes one row to `agent_calls` (migration
`9ea89c504d80`): the Agent name and version, the model, the student (`user_id`), the Skill Gap run
(`run_id`), `status`, `error_type`, `latency_ms`, the four token counts and `cost_usd`. Prompts and
answers are never stored; an error keeps only its class name.

- **Which calls:** résumé classification, job posting analysis, the resources (projects) Agent, the
  three Skill Gap groups (through `skill_gaps/transport.create_response`) and the action plan Agent
  (with the Skill Gap run it plans from as `run_id`). A new call site must
  wrap its request: `agent_calls.call(name, version, client.responses.create, **kwargs)`.
  `tests/test_agent_calls.py` fails if any `responses.create(` in `app/` is called directly.
- **Latency** is `responses.create` alone, not creating or deleting the conversation.
- **Cost** is an estimate from `app/services/model_prices.py` (USD per 1M tokens, Azure Global
  Standard list prices, checked 2026-11-25). A model with no listed price gets tokens but no cost,
  and a warning in the log. Cache writes and the long-context tier are not counted.
- **Who:** `RequestContextMiddleware` starts a holder per request and `get_current_user` fills in the
  user. Work moved to another thread must use `agent_calls.in_context(fn)` as its target, or its
  calls have no user. Job posting analysis runs without a signed-in user, so `user_id` is empty.
- **Account deletion:** `user_id` references `auth.users` with `ON DELETE SET NULL`, so `DELETE /me`
  (which removes the Supabase Auth user) unlinks that student's rows but keeps them in the latency and
  cost totals. The rows hold no prompts or answers.
- **Never in the way:** the row is written in its own short session after the call. If that write
  fails, the call's result or error is returned unchanged and a warning is logged. The engine's
  5-second `connect_timeout` (`app/db/session.py`) keeps an unreachable database from holding the
  response for long.

```sql
-- Calls, p50/p95 latency and cost per Agent over the last 7 days
SELECT agent, count(*) AS calls,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms,
       sum(cost_usd) AS cost_usd,
       count(*) FILTER (WHERE status <> 'completed') AS not_completed
FROM agent_calls
WHERE created_at > now() - interval '7 days'
GROUP BY agent ORDER BY cost_usd DESC NULLS LAST;
```

## Audit log

`audit_log` (migration `3cbf0057f8a3`) has one row per data write: `action`, `target_type` /
`target_id`, the student whose data changed (`user_id`), `source` (`api` for a signed-in request or
work it started, `script` for a command an operator runs) and `details`. `details` holds ids,
statuses, counts and changed field names, **never résumé content or field values**.

- **Same transaction:** a database write adds its row with `audit.record(session, ...)` before it
  commits, so the change and its record commit or roll back together.
- **Plan files:** the plan is local JSON, not a table, so `audit.record_detached(...)` writes its
  row in a separate transaction after the file is saved; a failure there is logged, not raised. The
  engine's 5-second `connect_timeout` keeps an unreachable database from holding Save, Done or Remove.
- **Account deletion:** `user_id` references `auth.users` with `ON DELETE CASCADE`, so `DELETE /me`
  removes the student's records too. This is on purpose: the rows say what the student did and when,
  and deleting an account means deleting that history. (`agent_calls` uses `SET NULL` instead: its
  rows only count latency and cost.) Shared data (catalog, ingest) has no user.
- **`audit_events` view:** `audit_log` and `agent_calls` as one timeline (`occurred_at`, `user_id`,
  `kind` = `data_write` / `agent_call`, `source`, `action`, `target_type`, `target_id`, `status`,
  `details`).

What is recorded:

| Action | Written by |
| --- | --- |
| `account.created`, `account.updated` (field names), `account.email_synced` | `AccountService` |
| `resume.added`, `destination.resume_selected` | `AccountService.add_resume` / `use_resume` |
| `course.marked_taken` (only when new), `course.unmarked_taken` | `student_courses` |
| `plan.item_saved`, `plan.item_removed` (only when a row was removed), `plan.suggested_saved` (counts) | `services/plans.py` |
| `plan.saved` (mode, source, counts), `plan.archived` / `plan.unarchived` (only on a change), `plan.followed`, `plan.deleted` (only when a row was removed) | `services/saved_plans.py` |
| `skill_gap.run_created`, `skill_gap.run_completed` | `DbRunStore` |
| `catalog.seeded` (counts per table) | `scripts/seed_catalog.py` |
| `resume.children_rebuilt` (row counts) | `scripts/backfill_resume_children.py` |
| `postings.ingested` (one summary per run; `ingest_runs` has each board) | `services/postings/ingest.py` |

A new write method must call `audit.record` and be added to `RECORDING` in `tests/test_audit.py`,
or be listed in `NOT_RECORDING` with the reason. That test fails for any unlisted method that
commits.

```sql
-- One student's timeline, newest first
SELECT occurred_at, kind, source, action, target_type, target_id, status, details
FROM audit_events WHERE user_id = '<user id>' ORDER BY occurred_at DESC LIMIT 50;
```

## Changing the schema

1. Edit or add a model in `app/models/` (and import new models in `app/models/__init__.py`).
2. Generate a migration:
   ```bash
   alembic revision --autogenerate -m "describe the change"
   ```
3. **Review the generated file.** Autogenerate treats a rename as drop + add (data loss) and ignores RLS, triggers and functions; add those by hand.
4. Preview the SQL without touching the database: `alembic upgrade head --sql`
5. Open a PR. The migration is reviewed like any other code.
6. **After the PR is merged into `dev`**, the database owner (currently Abanish) runs `alembic upgrade head` from an up-to-date `dev`, then `alembic current` to confirm. Nobody else applies migrations to the shared database. Alembic connects with `MIGRATION_DATABASE_URL` (session pooler, port 5432) and falls back to `DATABASE_URL` when it is unset; DDL should not go through the transaction pooler.

## Shared database rules

1. **Schema changes only go through Alembic.** Never create or alter tables in the Supabase dashboard. Viewing and editing rows there is fine.
2. **Never edit a migration that has been applied.** Write a new one.
3. **Only the database owner (currently Abanish) applies migrations**, from `dev`, after the PR is merged. Never run `alembic upgrade head` on the shared database yourself, not even from a feature branch to test; ask the database owner instead. The owner announces it in the team chat when it's done.
4. **No `alembic downgrade` on the shared database** except by the database owner, after telling the team. It can drop tables and their data.
5. **No real personal data** until authentication is in place. Use fake test users.
6. **Enable RLS on every new table** in its migration (`ALTER TABLE <name> ENABLE ROW LEVEL SECURITY`). The Supabase Data API is disabled; RLS is a second layer of protection.
7. **If `.env` leaks**, reset the database password in Supabase (Project Settings → Database) and share the new URL privately.

## Skill Gaps with authenticated resumes

Review confirmation saves the resume through the account API, opens Dashboard
and starts Skill Gap analysis. The authenticated backend reads the user's active
`resumes.confirmed_data`; the normal API stores runs and reports in PostgreSQL,
with branch artifacts and caches in local run folders. The normal
`app.main` entry point serves these endpoints. See the
[setup, usage and offline tests](../docs/testing/SKILL_GAP_WEB_LOCAL.md).

### Choose a scoring workflow

Set `SKILL_GAP_WORKFLOW` in `backend/.env`, then restart the API. The example
configuration explicitly selects `entry_level` and leaves the legacy bindings
commented out. Environment variables take precedence over `.env`.

| Mode | Selected workflow |
| --- | --- |
| `entry_level` | Use the pinned entry-level Agents for the selected occupation. Every required remote definition must pass preflight before inference. |
| `legacy` | Use the existing Foundation/Lifecycle/Systems bindings configured in the legacy group environment variables. |
| `auto` | Use entry-level only when the endpoint matches the previously approved project's normalized endpoint hash and no legacy group name **or version** is configured. Otherwise use legacy. |

The settings default to `auto` when the variable is absent. Even a version-only
legacy setting such as `SKILL_GAP_FOUNDATION_AGENT_VERSION=latest` makes `auto`
choose legacy. Empty or whitespace-only group settings do not. The approved
endpoint check performs no network request; it selects the workflow, while
preflight verifies the actual saved Agent definitions before a model call.

For a project provisioned with the entry-level Agents, select it explicitly:

```dotenv
SKILL_GAP_WORKFLOW=entry_level
SKILL_GAP_FOUNDRY_PROJECT_ENDPOINT=https://<resource-name>.services.ai.azure.com/api/projects/<project-name>
```

Explicit `entry_level` works with a newly provisioned project and does not depend
on the `auto` endpoint hash. It uses its manifest's family/group bindings rather
than the legacy group variables. Missing or mismatched remote definitions fail
the request; they do not silently fall back to a different scoring method.

When the API first constructs the run manager, the `app.services.skill_gaps.runs`
logger emits an INFO record with `requested`, `effective`, and `reason`. Each
new run also writes these three fields to
`local_results/web_skill_gaps/<run-id>/workflow_selection.json`, including when
the run itself is stored in PostgreSQL. Reasons distinguish explicit selection,
legacy bindings in `auto`, an approved project, and an unapproved/missing project.
Directly constructed test or script managers record `manager_override` because
their constructor explicitly chooses a workflow. Reusing a saved run retains
the original run's artifacts.

### Recreate the nine entry-level Agents

The checked-in definitions live in `app/prompts/skill_gaps/entry_level/`: exact
instructions, JSON response formats, complete Agent definitions, and a manifest
recording the model, reasoning effort, saved bindings, and configuration hashes.
The response formats must match `entry_level.build_format()` in production. A hash detects drift;
the accompanying instructions and definitions make recreation possible.

There are three groups per occupation. A fresh analysis calls only the three
groups assigned to the selected occupation, in parallel.

| Occupation | Foundation | Lifecycle | Systems |
| --- | --- | --- | --- |
| AI Engineer | `careergps-entry-level-ai-foundation` | `careergps-entry-level-ai-lifecycle` | `careergps-entry-level-ai-systems` |
| Software Engineer | `careergps-entry-level-se-foundation` | `careergps-entry-level-se-lifecycle` | `careergps-entry-level-se-systems` |
| Data Analyst | `careergps-entry-level-da-foundation` | `careergps-entry-level-da-lifecycle` | `careergps-entry-level-da-systems` |

All nine formal names are pinned to saved version `1`. They were created with
the same reviewed definitions as the corresponding experiment-named Agents;
the old Agents remain available for historical runs. This migration creates
new named Agents rather than renaming or deleting the old ones.

From `backend/`, first check the packaged definitions offline:

```bash
python scripts/manage_entry_level_agents.py check
```

After authenticating with `az login`, provision and verify the target project:

```bash
python scripts/manage_entry_level_agents.py create --endpoint https://<resource-name>.services.ai.azure.com/api/projects/<project-name>
python scripts/manage_entry_level_agents.py verify --endpoint https://<resource-name>.services.ai.azure.com/api/projects/<project-name>
```

The endpoint defaults to `SKILL_GAP_FOUNDRY_PROJECT_ENDPOINT` from the environment
or `backend/.env` when omitted. `create` checks existing names and reuses an exact
matching pinned saved version. A configuration mismatch stops creation rather
than overwriting an Agent.
`verify` checks the pinned saved versions. These commands manage definitions;
normal analysis does not recreate Agents. The target project must have the
configured model deployment available. After provisioning, select
`SKILL_GAP_WORKFLOW=entry_level` and restart the API.

### Evidence scores and demand weights

The Agent selects exact resume quotations and judges their meaning, including
whether evidence supports each criterion. Python validates source IDs, exact
quotation text, criterion permissions and rule constraints, then computes the
numeric score. Citation integrity does not independently establish semantic
correctness. Fully supported criteria contribute 50, 30 and 20 points; partial
credit follows the specific skill rule. Citation failures that can be localized
leave the affected skill pending rather than silently assigning zero.

Individual evidence criteria are entry-level. Overall match and gap priority
use demand from **all seniority levels** of the occupation. In the recorded
job-scope comparison, the samples were:

| Occupation | All levels | Entry-level/new-grad only |
| --- | ---: | ---: |
| Software Engineer | 2,858 | 71 |
| AI Engineer | 566 | 8 |
| Data Analyst | 174 | 2 |

We retain all levels because entry-only demand estimates would rely on very
small samples, especially for AI Engineer and Data Analyst. Demand therefore
describes broader occupational skill prevalence, not an estimate of entry-level
hiring demand or hiring probability. Seniority labels were reused without
independent semantic revalidation. The detailed
[job-scope comparison](https://github.com/CS620-Microsoft-1/careergps/blob/test/entry_level_experiments/backend/experiments/entry_level_skill_gaps/job_scope/README.md)
is maintained on the separate experimental branch for review.

Limitations:

- The approved definitions pin `gpt-6-luna` with `medium` reasoning. Changing the
  model, deployment identifier, instructions or format requires a deliberately
  updated and validated definition; arbitrary model substitutions are not covered
  by the existing evaluation.
- The revised selector comparison used 10 synthetic resumes. It is a small
  regression study, not broad validation on independently annotated student
  resumes, a fairness study, or proof of model stability.
- Evidence meaning still depends on Agent judgments. Exact citations and
  deterministic arithmetic make a decision inspectable, not necessarily correct.
- A previous legacy report remains readable until the student reruns analysis.
  A score change across `policy_version` values can reflect a method change and
  should not be interpreted as a change in the student's ability.

### Offline checks

The production rule, selector, transport and run tests live under `tests/` and
are discovered by the backend CI command:

```bash
python -m unittest discover -s tests -v
```

On Windows with a non-UTF-8 default encoding, use
`python -X utf8 -m unittest discover -s tests -v`; some existing fixtures contain
UTF-8 text. PostgreSQL-dependent tests are skipped when their test database is
not configured.

The entry-level experiment scripts, historical results and experimental tests
are reviewed separately on
[`test/entry_level_experiments`](https://github.com/CS620-Microsoft-1/careergps/tree/test/entry_level_experiments/backend/experiments/entry_level_skill_gaps).
They are not required to run the app or recreate its nine Agents. The production
regression tests inject fixed Agent responses and do not require Azure. Record the tested
commit, command, total tests, failures and skips when updating PR validation;
the total reported by `unittest` includes skipped tests.

## Troubleshooting

| Error                                                | Likely cause                                                            |
| ---------------------------------------------------- | ----------------------------------------------------------------------- |
| `validation error for Settings` … `database_url`     | `.env` missing or has no `DATABASE_URL`                                 |
| `failed to resolve host`                             | Placeholder left in `.env`, or `@` in the password                      |
| `No module named 'app'`                              | Run commands from `backend/`, not the repo root                         |
| Connection refused / timeout after a quiet week      | Free Supabase project paused; resume it from the dashboard              |
| `Multiple head revisions`                            | Two migrations branched from the same parent; run `alembic merge heads` |
| VS Code: `Import "sqlalchemy" could not be resolved` | Select `backend/.venv/bin/python` as the interpreter                    |
| `address already in use` when starting uvicorn       | Another app uses that port; add `--port 8010`                           |
| Browser: `blocked by CORS policy`                    | Add the frontend's origin to `CORS_ORIGINS` in `.env` and restart       |
| `tesseract` or `gswin64c` is not recognized          | Install the OCR system tool and add its executable directory to `PATH`  |
| Azure authentication failed                          | Run `az login`, select the correct account and restart the backend       |
| Foundry request returns 403                          | Ask an administrator to assign Foundry Agent Consumer or Foundry User   |
| Foundry Agent returned an invalid result             | Synchronize the checked-in Agent prompt and retry with the same résumé   |


## Copilot

One pinned `orchestrator-chatbot` answers questions about CareerGPS, job searches and learning.
It uses the bundled product guide for UI steps and the user's supplied context for general advice.
It can search the public resource catalog, count and group matches, and compare named entries.
It can also query collected job postings, inspect saved job analyses and compare skill demand
across the three career directions in the saved market snapshot.
When a question needs personal saved facts, it can read the confirmed resume, the selected
skill-gap report or the saved Action plan for the active role. Replies can cite those facts
and then suggest a next step. Users run analyses and save items through the corresponding
product pages.

### Configuration

Set `ORCHESTRATOR_FOUNDRY_PROJECT_ENDPOINT`, `ORCHESTRATOR_FOUNDRY_AGENT_NAME`, a concrete
`ORCHESTRATOR_FOUNDRY_AGENT_VERSION`, and `COPILOT_READONLY_ENABLED=true` in private `.env`.
The enable flag defaults to false. The versioned Agent instructions combine
[answering rules](app/prompts/copilot/Instructions.md) and the
[product guide](app/prompts/copilot/ProductGuide.md). Both ship with the backend image.

Preview the definition without cloud access:

```sh
.venv/bin/python -B -m scripts.setup_copilot_agent --model gpt-6-luna --dry-run
```

To roll out new rules or guide content, synchronize the definition of the same Agent using
the setup command without `--dry-run`. Set `ORCHESTRATOR_FOUNDRY_AGENT_VERSION` to the version
the script reports and restart the backend with the matching code. Every chat turn checks the
pinned instructions, tools and output schema before inference. A definition mismatch returns HTTP 503.

### Authentication and data access

Copilot uses the signed-in user's verified bearer token during setup and in the workspace.
`POST /copilot/chat` accepts the question, bounded recent text history and an optional `jobFamily`.
With no direction, product, career and learning questions work before onboarding creates a profile.
Personal tools are disabled for the turn and the reply has a null `jobFamily`. A request with a
direction requires the CareerGPS profile and may include a `reportId`. The report ID is only an untrusted selector; the backend independently
checks its owner, direction, current resume ID and canonical content hash. No browser-supplied
identity or saved-data payload is accepted. `GET /copilot/capabilities` exposes local enablement
and binding readiness without a model call. The intermediate `GET /copilot/resume` debugging
endpoint has been removed; product testing takes place in chat.

Resume and report queries each use a private PostgreSQL transaction set to `READ ONLY`.
Fixed SELECTs check user, direction and resume ownership. The reader blocks raw SQL, writes,
locking queries, commit and flush. It rolls back and closes the transaction before model work
continues.

Catalog tools work during signed-in setup and in the workspace. A public question uses only
the requested catalog data, including when the user already has a selected destination.

- `query_public_catalog` lists, counts, groups or compares school courses, online courses,
  certifications, projects and student organizations.
  It uses the active catalog for school courses, certifications and student organizations,
  the maintained online course entries, and the project's combined project lists. Filters include
  type, school, provider, skill, role, search text, level, cost category, maximum hours and credits.
  The credits filter includes a course with a verified fixed value or range containing
  the requested value. Free access, free auditing and paid entries have distinct cost categories.
  Counts cover unique matching entries before pagination. Grouping gives a breakdown by
  type, school, provider or level. Comparison accepts explicit titles, identifiers, course
  codes or provider-qualified titles and reports ambiguous matches. A university catalog
  count describes CareerGPS coverage. The Resources page also applies role relevance,
  recent teaching terms and the user's display choices.
- `get_school_course` accepts `school` and `course_code`. It uses the active catalog entry's
  credits when present. If those are missing, it can return credits from the bundled UW
  course guide when the stable ID, school and course code match. `credits_source` identifies
  the guide for attribution. Answers preserve credit ranges and report when neither
  source supplies a verifiable value.
- `get_online_course` accepts a course title or a provider followed by the title in `query`.
  It uses the online course entries from [the Resources catalog](data/resources.yaml).
  Listed duration, cost and description come from the entry. A shared title can be qualified by provider.
- `get_certification` accepts a credential name or catalog ID in `query`. Price, fee note
  and verification date come from the catalog. Role skill tags are CareerGPS mappings.
  The provider URL points to the credential's own information.

Two additional public tools work without a selected role:

- `query_job_postings` counts, groups and pages stored public postings, inspects one or
  compares two. A query uses a read-only transaction with a consistent view of the posting
  rows and their existing analyses. Company, location, working arrangement, recorded status
  and first-seen time are posting filters. Role, seniority and qualifications come from saved
  analyses. Detail and comparison reads include up to 8,000 characters of the uniquely
  matched posting's recorded description, with a truncation flag. Chat can cite duties and
  requirements stated there even when a saved analysis is missing or outdated. Posting
  counts include open and closed records unless a status is requested.
- `query_market_snapshot` ranks and compares tracked skills using the same fixed role samples
  as Destinations. Each percentage uses its own role's sample size. The result carries
  snapshot provenance and coverage limits. The snapshot has no verified posting date window.

The resume tool projects only requested technical skills, education, work/research experience
and projects. Gaps supplies the selected report ID. Copilot reads the same `skill_gap_runs.report`
after checking the authenticated owner, direction, current resume ID and confirmed content.
When Gaps has no selected report, or the selected run is stale, unfinished or failed, the tool
returns an explicit status. Summaries retain the saved scores, completion time, version and
uncertainty. The report read includes the same overall `match.score` used by Gaps when available.
The guide explains its demand-weighted average and how unscored skills are excluded.

`get_saved_action_plan` takes no arguments. The authenticated account and selected role determine
which saved resources are visible. Copilot can explain their order on Action plan, completion
status, the next main step and ongoing activities. An empty plan for the role is a successful
read with zero visible items. Users can add, complete or remove items on the plan and resource pages.

Each public query, resolved course, certification, selected report or saved plan has one citation. A résumé read can
cite up to five sections. With two reads per turn, the maximum is six distinct source IDs.
Full report data is preserved; only the displayed
excerpt is bounded. Unknown, duplicate and missing citations are rejected. The frontend
accepts at most eight sources and retains its Evidence view. The previous per-skill citation
design caused a confirmed HTTP 502 when more than eight IDs were returned; the 23-skill and
six-citation regressions prevent recurrence.

### Conversation and identity isolation

The browser subscribes to login changes and separates localStorage by account. Owner changes
invalidate old profile loads and cancel the prior conversation's pending request. A same-user
token refresh preserves the conversation and draft. Copilot requests also check the actual
session user before sending and before accepting a reply; a stale tab cannot send old-owner
history under a new token or store new-owner data in old-owner history. Backend 401s return
the existing frontend sign-in error and do not automatically sign out the shared session;
explicit Sign out remains available. This prevents a late old-token error from clearing a
new login while the SDK is asynchronously signing out.

Existing version-1 chat history and old sample/report/resume messages remain readable under
their original keys. New messages are authenticated `foundry_chat` only. Legacy messages and
failed/cancelled questions are excluded from completed model history. Stop, retry and confirmed
clear behavior remain; clear affects only this account's local chat. No browser history is
migrated or deleted during cleanup.

### Limits and verification

Main chooses whether to read. Greetings and supplied-text rewriting normally need one model
request and no tool. A data answer normally needs two requests to the same Agent. A turn
allows two reads and three responses; the last disables tools. Identical reads reuse their
result. Within that same budget the model can correct a rejected posting query before any
database read takes place. SDK retries are disabled. There is no parallel tool execution,
specialist delegation or write tool.
The 60-second default shared deadline, 30-second per-response cap and 2,500-token output cap
are retained. Answers are not artificially shortened. Stateless requests use `store=False`
and replay encrypted reasoning/tool items; this is not a cloud-retention policy guarantee.
Sanitized diagnostics record only stage/status and masked validation categories.

Run offline checks with fake settings and network blocked:

```sh
.venv/bin/python -B -m unittest tests.test_copilot tests.test_copilot_readonly tests.test_copilot_sources tests.test_copilot_tools tests.test_me tests.test_skill_gap_run_ownership -v
```

Run the frontend unit suite, TypeScript and relevant ESLint after changes to shared auth/API
code. Tests use synthetic rows, temp reports and mocked sessions/SDK calls; they do not replace
browser acceptance or prove a latency target. See the [current test record](../docs/testing/COPILOT_READONLY_CHAT.md)
for observed manual behavior and remaining checks. The earlier two-Agent experiment was
retired because of observed latency; its full notes are archived locally outside this repo.

Commits and pushes are performed manually by the user after review. Readiness approval alone
does not authorize the assistant to stage, commit, push or create a PR.
