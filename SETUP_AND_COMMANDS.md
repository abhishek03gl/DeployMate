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

## 3. PostgreSQL Setup

Create a PostgreSQL database named:

```text
deploymate_db
```

Configure the database connection in `backend/.env`:

```env
DATABASE_URL=postgresql+pg8000://username:password@localhost:5432/deploymate_db
```

Replace the username and password with your PostgreSQL credentials.

Never commit the actual `.env` file to GitHub.

## 4. Backend Setup

Navigate to the backend:

```powershell
cd backend
```

Create a virtual environment:

```powershell
py -m venv venv
```

Activate the virtual environment:

```powershell
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then activate the environment again:

```powershell
.\venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
py -m pip install -r requirements.txt
```

Set `AUTH_APP_ORIGIN` to the exact local frontend origin, set
`AUTH_COOKIE_SECURE` to false for local loopback HTTP, and configure a random
`AUTH_RATE_LIMIT_KEY` of at least 32 characters. Keep settings in the local
`.env` file. Apply migrations and start the backend:

```powershell
py -m alembic upgrade head
py -m uvicorn main:app --reload --port 8000
```

Backend URL:

http://127.0.0.1:8000

Only `/api/health` provides public application information. API documentation,
the OpenAPI schema, and anonymous access to project records are disabled.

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

Use the exact URL displayed in the Vite terminal for `AUTH_APP_ORIGIN`.
Vite proxies `/api` requests to the local backend. Set `VITE_API_URL` only
when the loopback backend uses a different address or port.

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

### Create the initial owner

Run the following once in an interactive private terminal from `backend/`.

```powershell
py -m auth_admin issue-invitation
```

Enter the owner's email. Use a trusted password manager to generate a random
URL-safe invitation code with 43 to 64 characters and paste it at the hidden
prompt. Deliver it privately to the intended owner. The command does not print
the code, and the database stores only its digest. The owner has 30 minutes to
choose **I have an invitation**, enter the same email, and create their account.
Issuing a replacement invalidates previous unused invitations. After the first
owner is registered, further bootstrap issuance is blocked.

For operator-assisted recovery, use `py -m auth_admin reset-owner-password`
or `py -m auth_admin revoke-owner-sessions`. Reset prompts for the new password
without echo. Both commands revoke every owner session. The operator can run
`py -m auth_admin prune-expired` to remove expired auth records.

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

To include PostgreSQL migration and concurrency tests, configure
`DEPLOYMATE_TEST_POSTGRES_URL` for a disposable loopback PostgreSQL instance.
The test role is `stage14_test` and requires permission to create databases
from that instance's `postgres` maintenance database. Tests create and drop
randomly named test databases. Never supply a hosted or production connection
string. Without this setting the PostgreSQL integration tests are skipped.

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

The frontend calls relative `/api` URLs. Each dashboard attempt checks
`/api/health` and loads the
dashboard within a shared 15-second deadline. Temporary read failures
retry after 2, 4, 8, and 16 seconds. The maximum is five attempts per cycle,
with a 105-second total retry budget. Existing data stays visible during
recovery for the same authorized session. Polling pauses when the cycle fails
and resumes after **Retry Connection**. An expired or revoked session clears
private data and returns to sign-in. Auth requests and mutations are sent once.

This handles Render cold starts gracefully. The actual startup delay on
Render remains the same.

Run the frontend recovery tests from the repository root:

```powershell
cd frontend
npm ci
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

For browser tests, also install `backend/requirements.txt` in the active Python
environment. Playwright starts a disposable SQLite backend and Vite preview
proxy. It checks session cookies, reload, anonymous cache isolation, and
cross-tab logout. This verifies the local proxy only.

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

- Backend unit tests plus PostgreSQL migrations and concurrent registration.
- Frontend automated recovery tests.
- Frontend production build, lint, and browser authentication tests.

## 12. Production URLs

| Component | URL |
|---|---|
| Frontend | https://deploymate-kappa.vercel.app |
| Backend | https://deploymate-api.onrender.com |
| Public API health | https://deploymate-api.onrender.com/api/health |
| GitHub Repository | https://github.com/abhishek03gl/DeployMate |
| GitHub Actions | https://github.com/abhishek03gl/DeployMate/actions |

## 13. Production Environment Variables

| Name | Purpose |
|---|---|
| `DATABASE_URL` | Existing private PostgreSQL connection. Use the `postgresql+pg8000` driver. |
| `AUTH_APP_ORIGIN` | Exact public Vercel frontend origin, without a trailing slash. |
| `AUTH_COOKIE_SECURE` | Keep true in production. False is limited to loopback development. |
| `AUTH_RATE_LIMIT_KEY` | Random server-side key for rate-limit identifiers. Store it with backend secrets. |
| `MONITOR_ALLOWED_HOSTS` | Comma-separated list of exact authorized public hostnames. Empty blocks all outbound monitor checks. |
| `GITHUB_TOKEN` | Existing optional, server-only GitHub token with read-only Actions permission. |

Production Vercel uses the repository's `frontend/vercel.json` same-origin
rewrite and does not use a browser API environment variable. Keep auth secrets
out of Vercel build variables and source control.

Review existing monitors before rollout. Approve exact hostnames rather than
wildcards, use standard HTTP or HTTPS ports, and avoid embedded credentials.
Checks to unapproved or non-public destinations are blocked. Records and
history remain available. Redirect responses are recorded without following
the redirect.

## 14. Production rollout and rollback

Follow the [Stage 14 production cutover](STAGE_14_DEPLOYMENT.md) for the
verified hosting constraints, deployment holds, backup and migration commands,
and rollback. Keep the Vercel Git deployment hold in place until the operator
approves a release.

## 15. Troubleshooting

### Backend does not start

Check whether Python dependencies are installed:

```powershell
py -m pip install -r requirements.txt
```

Verify that `backend/.env` exists and contains a valid database URL.

### Frontend cannot connect to backend

If the banner says **Backend may be waking up**, let the retry cycle run.
If it ends in **Disconnected**, check the following before choosing
**Retry Connection** again:

1. Open `/api/health` on the configured backend URL and confirm it returns JSON.
2. Verify the same-origin `/api` proxy and exact `AUTH_APP_ORIGIN`. Use `VITE_API_URL` only for the loopback proxy.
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

## 16. Important Notes

- Keep the backend and frontend terminals running during local development.
- Do not commit `.env` files.
- Use `.env.example` as the configuration template.
- Production environment variables must be configured in the respective hosting platforms.
- The backend uses PostgreSQL for application persistence.
- Automated tests use an isolated in-memory SQLite database.
- GitHub Actions validates the backend and frontend independently.

---

**DeployMate – Setup, Development and Maintenance Reference**
