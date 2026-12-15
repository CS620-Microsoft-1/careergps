# CareerGPS

CareerGPS shows students how close their résumé is to a target role and what to do next. It compares the
résumé with skill demand from real job postings, ranks the gaps, suggests courses, certifications, projects
and clubs that close them, and turns the picks into an ordered action plan.

**Repository:** https://github.com/CS620-Microsoft-1/careergps

**Try it:** https://careergps-web.braveocean-bda6ef4f.northcentralus.azurecontainerapps.io

Sign up with an email address (you'll get a confirmation email), upload a PDF or DOCX résumé, and pick a role.
The first analysis can take a few minutes.

## What a student does

1. **Upload a résumé.** CareerGPS reads it and shows what it found: education, experience, projects, skills.
   The student corrects anything wrong and confirms.
2. **Pick a destination:** software engineer, data analyst or AI engineer, internship or full-time.
3. **See the gaps.** The résumé gets a match percentage for the role. Gaps are ranked by how often employers
   ask for the skill and how little evidence the résumé shows. Each skill links to the résumé lines it was
   judged on.
4. **Find resources.** For each gap: UW–Madison courses, online courses, certifications, projects and student
   organizations, with the best picks on top. Courses already taken can be marked and hidden.
5. **Build a plan.** Saved resources become an ordered plan, biggest gap first, or CareerGPS suggests one.
   The plan can be exported as a PDF.
6. **Ask Copilot.** A chat panel answers questions about the app, the catalog, job postings, and the student's
   own report and plan.

The app's pages: **Home** (match, top gaps, next step), **Destinations** (compare roles), **Gaps**,
**Resources**, **Action plan** and **Profile** (résumé versions, account).

## What works and what doesn't

Students can complete the steps above, from uploading a résumé to exporting a plan. A few limits remain:

- CareerGPS supports the three roles listed above.
- Campus courses and student organizations currently focus on UW–Madison.
- Copilot can explain a plan, but students have to add or remove items on the app's pages.

## What we'd work on next

We'd start by asking recruiters and engineers to review the same sample résumés and target roles.
We'd compare their top skill gaps with CareerGPS's rankings and ask which suggested projects or courses would help a student demonstrate those skills. Where reviewers disagree with CareerGPS, we'd check the résumé evidence, scoring rules and resource matches to see what needs to change.

## How it works

```text
                    ┌──────────────────────────── Azure Container Apps ─────────────────────────────┐
 Browser ──────────▶│  careergps-web (Next.js)  ──HTTP/JSON──▶  careergps-api (FastAPI)             │
    │               └──────────────────────────────────────────────┬─────────────────────────────────┘
    │                                                              ├──▶ Supabase PostgreSQL (all app data)
    └──▶ Supabase Auth (sign-up, login)                            ├──▶ Supabase Auth (verifies login tokens)
                                                                   └──▶ Microsoft Foundry Agents
 GitHub Actions, every Monday ──▶ job boards (Greenhouse, Ashby, Lever) ──▶ PostgreSQL
```

**The rule behind the design:** AI Agents read text and judge evidence; every number a student sees is
computed in code from stored data ([ADR-003](docs/decisions/ADR-003-Career-Market-Data-Sources.md)).

### 1. Job-market data (weekly)

A scheduled GitHub Actions workflow ([ingest-postings.yml](.github/workflows/ingest-postings.yml)) runs
every Monday:

1. **Ingest:** fetches every public job board listed in [companies.yaml](backend/data/companies.yaml) and
   stores new, changed and closed postings.
2. **Analyze:** the job-analysis Agent reads up to 50 new or changed postings per role and extracts their
   qualifications, responsibilities, seniority and conditions.
3. **Snapshot:** a script counts, per skill, how many postings require or prefer it. It uses the newest 400
   analyzed early-career postings per role (senior, staff and above are left out) and fixed rules, with no
   AI involved. The API serves the newest snapshot.

### 2. Résumé reading

Text is extracted from the PDF or DOCX (PyMuPDF, python-docx). Scanned pages go through OCR (OCRmyPDF and
Tesseract). The résumé classifier Agent turns the text into structured fields. Nothing counts until the
student reviews and confirms it.

### 3. Skill-gap analysis

Each role has a fixed catalog of core skills. Three evidence Agents per role (nine in total, one per skill
group) rate how strongly the confirmed résumé shows each skill, quoting the lines they used. The backend
validates every answer, then combines it with market demand:

- **Gap priority:** how often postings ask for the skill, times how much evidence is missing.
- **Match percentage:** résumé evidence weighted by demand. It summarizes the rubric; it is not a hiring
  probability.

### 4. Recommendations and the plan

The resource catalog (certifications, UW–Madison courses, online courses, projects, student organizations)
lives in the database.

- **Certifications and online courses:** picked by rules, so together they cover the most high-priority
  gaps.
- **Projects:** picked by an Agent, with a rule-based fallback.
- **Suggested plan:** built by the action-plan Agent, with a rule-based planner as fallback.

Agent answers are cached per analysis, so revisiting a page doesn't pay for another call.

### Agents at a glance

| Agent | Reads | Produces |
| --- | --- | --- |
| Résumé classifier | Résumé text | Structured résumé fields |
| Job analysis | One job posting | Qualifications, responsibilities, seniority, conditions |
| Skill-gap evidence (×9) | Confirmed résumé, one skill group | Evidence strength per skill, with quotes |
| Project picker | Gaps and candidate projects | Up to three projects |
| Action plan | Gaps and saved or candidate resources | An ordered plan |
| Copilot | The question, through read-only tools | An answer grounded in app data |

All Agents run in Microsoft Foundry. The backend signs in with Azure credentials (`az login` locally, a
managed identity in Azure), so no Agent keys are stored in the code or environment files.

## Run it locally

You need the team's `backend/.env` and `frontend/.env` values (shared privately) and an Azure account with
access to the team's Foundry project. Without Foundry access, the app runs but résumé reading and analysis
fail.

**Prerequisites:** Python 3.12+, Node.js 20.9+, Azure CLI, and for scanned résumés Tesseract OCR (with
English data) and Ghostscript.

**1. Backend** (http://localhost:8000, API docs at `/docs`)

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env               # then paste in the team values
az login                           # an account with access to the Foundry project
python -m app.db.check_connection  # should print "Connected ✅"
uvicorn app.main:app --reload
```

**2. Frontend** (http://localhost:3000), in a second terminal

```bash
cd frontend
npm ci
cp .env.example .env.local         # NEXT_PUBLIC_API_URL defaults to http://localhost:8000
npm run dev
```

Open http://localhost:3000 and sign up or log in. The status badge on the Profile page shows whether the
app can reach the API and the database.

Windows setup, OCR tools and troubleshooting are in the [backend README](backend/README.md) and the
[frontend README](frontend/README.md). If styles look out of date after pulling, stop `npm run dev`, delete
`frontend/.next` and start it again.

## Tests

```bash
cd backend && python -m unittest discover -s tests          # unit tests, no database or network needed
cd frontend && npm run lint && npm run typecheck && npm test && npm run test:components
cd frontend && npm run test:e2e                             # browser tests against a mocked API
```

CI runs these on pull requests to `dev` (the frontend checks when `frontend/` changes) and again before
every deploy.

## Deployment

Every push to `dev` that passes the tests deploys automatically ([deploy.yml](.github/workflows/deploy.yml)
runs [deploy/azure.sh](deploy/azure.sh)):

1. Builds the frontend and backend Docker images and pushes them to GitHub Container Registry.
2. Applies pending database migrations and refreshes the market snapshot.
3. Rolls out both apps on Azure Container Apps (`careergps-web` and `careergps-api`).

Backend settings come from the `BACKEND_ENV` repository secret, so a change to `backend/.env` must also go
there.

## Project layout

```text
careergps/
├── backend/            FastAPI service
│   ├── app/            routes (api/), settings (core/), models, schemas, services
│   ├── data/           job-board list, resource catalogs, UW–Madison course data
│   ├── migrations/     Alembic database migrations
│   ├── scripts/        ingest, job analysis, demand snapshot, catalog and Agent setup
│   └── tests/
├── frontend/           Next.js app
│   ├── app/            pages: auth, onboarding, dashboard, destinations, gaps, resources, plan, profile
│   ├── components/     one folder per page, plus shared layout and UI
│   ├── lib/            API client (lib/api/, one file per backend area), helpers
│   └── e2e/            Playwright browser tests
├── deploy/azure.sh     build and deploy to Azure
├── docs/               decisions, specs, contracts, test guides
└── .github/workflows/  tests, deploy, weekly data job
```

**Tech stack:** Next.js 16, React 19, TypeScript, Tailwind CSS v4 and shadcn/ui on the frontend; Python
3.12, FastAPI, Pydantic, SQLAlchemy 2 and Alembic on the backend; Supabase for PostgreSQL and Auth;
Microsoft Foundry for the Agents; Azure Container Apps for hosting.

## Contributing

- Branch off `dev` and open pull requests into `dev`. `main` is the release branch.
- Commit messages follow Conventional Commits with a scope: `feat(backend): …`, `fix(frontend): …`,
  `docs: …`.
- Database changes go only through Alembic migrations. Never edit an applied migration, and enable row-level
  security on every new table. Try migrations on a local Postgres. Never run `alembic upgrade` against the
  shared database: the deploy applies migrations.
- Screens must work from 320px to 2560px wide and with a larger browser font
  ([responsive rules](frontend/README.md#responsive-rules)).

## More documentation

- [Backend README](backend/README.md): setup, résumé pipeline, job analysis, scoring, database tables, Copilot
- [Frontend README](frontend/README.md): setup, tests, API client, sign-up and login
- [Architecture decisions](docs/decisions/)
- [Copilot product guide](docs/copilot-product-guide.md)
- [Test guides](docs/testing/)
