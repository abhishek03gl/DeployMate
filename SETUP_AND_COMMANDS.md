# DeployMate – Setup and Commands Guide

This document contains the commands and instructions required to set up, run, test and maintain DeployMate locally.

## 1. Prerequisites

Install the following software:

| Software | Purpose |
|---|---|
| Python | Backend development |
| Node.js 22 and npm | Frontend development |
| PostgreSQL | Database |
| Git | Version control |
| Windsurf / VS Code | Code editor |

Verify installations:

```powershell
py --version
node --version
npm --version
git --version
```

## 2. Clone the Repository

```powershell
git clone https://github.com/abhishek03gl/DeployMate.git
cd DeployMate
```

## 3. Private local database

SQLite supports private development without a database password. Set the
session's database URL to a private scratch file outside the checkout.

```powershell
$env:DATABASE_URL = 'sqlite:///' + ($env:LOCALAPPDATA -replace '\\','/') + '/deploymate-private.sqlite'
$env:DATABASE_SSL_VERIFY = 'false'
$env:DEPLOYMATE_DEMO_MODE = 'false'
```

For local PostgreSQL, use a separate database and a
`postgresql+pg8000` connection URL supplied through your secrets
workflow. Keep actual credentials out of files on an unprotected drive.

## 4. Backend Setup

Navigate to the backend:

```powershell
cd backend
```

Create a virtual environment:

```powershell
py -m venv venv
```

Use the virtual environment's Python directly to avoid changing PowerShell
execution policy.

Install dependencies:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the backend:

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

Backend URL:

http://127.0.0.1:8000

Swagger API documentation:

http://127.0.0.1:8000/docs

## 5. Frontend Setup

Open a second terminal.

Navigate to the frontend:

```powershell
cd frontend
```

Install dependencies:

```powershell
npm install
```

Start the development server:

```powershell
npm run dev
```

Frontend URL:

http://localhost:5173

Use the exact URL displayed in the Vite terminal if a different port is selected.

## 6. Running the Complete Application

DeployMate requires both frontend and backend servers to run simultaneously.

### Terminal 1 – Backend

```powershell
cd DeployMate\backend
.\venv\Scripts\Activate.ps1
py -m uvicorn main:app --reload --port 8000
```

### Terminal 2 – Frontend

```powershell
cd DeployMate\frontend
npm run dev
```

Open the frontend in your browser.

## 7. Backend Testing

Navigate to the backend directory:

```powershell
cd backend
```

Run all automated tests:

```powershell
py -m pip install -r requirements-test.txt
py -m pytest -v
```

Run tests with short summary output:

```powershell
py -m pytest -q
```

## 8. Frontend Production Build

Navigate to the frontend directory:

```powershell
cd frontend
```

Install dependencies:

```powershell
npm install
```

Create the production build:

```powershell
npm run build
```

The generated production files are stored in `frontend/dist/`.

## 9. Frontend Connection Recovery Tests

The frontend sends requests to the same-origin `/api` path. Vite proxies it
to `http://127.0.0.1:8000` by default. For a different local port, set
`VITE_DEV_PROXY_TARGET` before starting Vite.

This handles Render cold starts gracefully. The actual startup delay on
Render remains the same.

Run the frontend recovery tests from the repository root:

```powershell
cd frontend
npm ci
npm test
```

## 10. Git Commands

Check repository status:

```powershell
git status
```

View recent commits:

```powershell
git log --oneline
```

Stage all changes:

```powershell
git add .
```

Commit changes:

```powershell
git commit -m "Update project documentation"
```

Push changes to GitHub:

```powershell
git push origin main
```

Pull the latest changes:

```powershell
git pull origin main
```

## 11. GitHub Actions

Open the repository's Actions page:

https://github.com/abhishek03gl/DeployMate/actions

The CI pipeline automatically runs when changes are pushed to `main` or a pull request targeting `main` is created.

The workflow validates:

- Backend imports.
- Backend automated tests.
- Frontend automated recovery tests.
- Frontend production build.

## 12. Production URLs

| Component | URL |
|---|---|
| Frontend | https://deploymate-kappa.vercel.app |
| Backend | https://deploymate-api.onrender.com |
| GitHub Repository | https://github.com/abhishek03gl/DeployMate |
| GitHub Actions | https://github.com/abhishek03gl/DeployMate/actions |

## 13. Hybrid portfolio setup and release checklist

The hosted app requires hybrid mode. Private Stage 13 development remains
available with both mode flags set to false. Use `VITE_DEV_PROXY_TARGET` only
to change the loopback development or preview proxy. Production uses relative
`/api` requests and needs no `VITE_API_URL` setting.

### Approved database setup

1. In the existing Neon project, verify the **production** branch and its
   direct Singapore endpoint. Use the empty demo database `neondb` and create
   a separate empty `deploymate_owner` database. Keep the old Render database
   untouched. Run this and all following production steps only after release approval.
2. On the trusted operator workstation, from `backend`, start the two
   initializers with hidden administrator credential prompts.

```powershell
python -m demo_data --neon
python -m owner_admin initialize --neon
```

   The first initializes only the fictional demo. The second creates the private
   schema and exactly one owner. Verify the selected branch in the Console
   before entering the private prompt. No Render data is used.

3. From private `psql -X -W` sessions, use the same direct branch hostname
   with `sslmode=verify-full`, an explicit trusted CA bundle for Windows libpq,
   and `channel_binding=require`. Use native `\password` prompts to set the
   new runtime passwords. Keep operator and runtime secrets out of local files,
   command history, and transcripts.

   Run as an operator with database and role administration permissions:

```sql
CREATE ROLE deploymate_demo_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE deploymate_owner_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
REVOKE ALL ON DATABASE neondb, deploymate_owner FROM PUBLIC;
GRANT CONNECT ON DATABASE neondb TO deploymate_demo_reader;
GRANT CONNECT ON DATABASE deploymate_owner TO deploymate_owner_app;
\password deploymate_demo_reader
\password deploymate_owner_app
```

   In a new session connected to **neondb**:

```sql
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO deploymate_demo_reader;
GRANT SELECT ON public.deployments, public.deployment_analyses, public.monitors,
    public.logs, public.alerts, public.github_workflow_runs TO deploymate_demo_reader;
```

   In a new session connected to **deploymate_owner**:

```sql
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO deploymate_owner_app;
GRANT SELECT, INSERT ON public.deployments, public.deployment_analyses, public.monitors,
    public.logs, public.alerts, public.github_workflow_runs TO deploymate_owner_app;
GRANT UPDATE ON public.deployments, public.monitors, public.alerts,
    public.github_workflow_runs TO deploymate_owner_app;
GRANT SELECT, UPDATE (password_hash) ON public.users TO deploymate_owner_app;
GRANT SELECT, INSERT, DELETE, UPDATE (revoked_at) ON public.auth_sessions TO deploymate_owner_app;
GRANT SELECT, INSERT, DELETE, UPDATE (count) ON public.auth_rate_limits TO deploymate_owner_app;
```

   Verify both runtime roles can connect only to their own database, including
   through role memberships and PUBLIC. The app refuses startup if effective
   privileges permit crossing the boundary. Keep administrator passwords out of Render.

### Render and Vercel checklist

1. Keep automatic production and preview deployment on hold through review.
2. On Render set `DEPLOYMATE_HYBRID_MODE=true`, `DEPLOYMATE_DEMO_MODE=true`,
   `DATABASE_SSL_VERIFY=true`, the demo reader URL in `DATABASE_URL`, and the
   owner runtime URL in `OWNER_DATABASE_URL`. Use the same direct endpoint and
   distinct roles/database names. Use the pg8000 URL format without libpq-only
   query options or a pooler hostname.
3. Set `AUTH_APP_ORIGIN` to the exact canonical HTTPS Vercel origin,
   `AUTH_COOKIE_SECURE=true`, and a random `AUTH_RATE_LIMIT_KEY` of at least
   32 characters. Configure exact operator-approved `MONITOR_ALLOWED_HOSTS`
   and the optional read-only GitHub Actions `GITHUB_TOKEN`. Keep these only
   in backend secret settings. Use the existing Uvicorn start command with
   `--no-access-log`.
4. Verify the canonical host and destination in `frontend/vercel.json`.
   Deploy the reviewed API and then the matching Vercel build. Confirm public
   fixtures, HTTP 405 on public mutations, and 401 for anonymous owner reads.
   Verify owner sign-in, a private record, logout and session revocation through
   the Vercel origin. Check that owner responses are no-store and private data
   never appears in public reads. Verify previews cannot proxy to production.
5. Watch Neon usage and Render cold starts. Leave backups of private data for
   an approved encrypted storage workflow. If validation fails, hold the
   release or remove public traffic from the hybrid service.

### Owner recovery

From a trusted operator terminal, verify the same private database endpoint
and run the appropriate command. Resetting the password revokes existing sessions.
Never run these commands with the public demo credentials.

```powershell
python -m owner_admin reset-password --neon
python -m owner_admin revoke-sessions --neon
```

## 14. Troubleshooting

### Backend does not start

Check whether Python dependencies are installed:

```powershell
py -m pip install -r requirements.txt
```

Verify that the backend process received a valid `DATABASE_URL`.

### Frontend cannot connect to backend

If the banner says **Backend may be waking up**, let the retry cycle run.
If it ends in **Disconnected**, check the following before choosing
**Retry Connection** again:

1. Open `/api/health` on the configured backend URL and confirm it returns JSON.
2. Verify the local Vite proxy target or the canonical Vercel rewrite reaches the backend.
3. Check Render logs for startup or database errors if the hosted backend still fails.

### PostgreSQL connection error

Check:

1. Whether PostgreSQL is running.
2. Whether the database exists.
3. Whether the username and password are correct.
4. Whether the database URL uses the `postgresql+pg8000://` prefix.

### Frontend build fails

Try:

```powershell
cd frontend
npm install
npm run build
```

### Backend tests fail

Try:

```powershell
cd backend
py -m pip install -r requirements.txt
py -m pytest -v
```

## 15. Important Notes

- Keep the backend and frontend terminals running during local development.
- Do not commit `.env` files.
- Use `.env.example` as the configuration template.
- Production environment variables must be configured in the respective hosting platforms.
- The backend uses PostgreSQL for application persistence.
- Automated tests use an isolated in-memory SQLite database.
- GitHub Actions validates the backend and frontend independently.

---

**DeployMate – Setup, Development and Maintenance Reference**
