# DeployMate – Intelligent Deployment Monitoring Platform

DeployMate is a full-stack deployment monitoring platform designed to track deployment lifecycles, monitor application health, manage logs and alerts, and provide intelligent rule-based failure analysis.

The public portfolio demo shows fictional deployments, monitor history, logs,
alerts, failure analysis, and CI runs. It is read-only. The single owner can
sign in to a separate workspace with private records. Private local
development retains the Stage 13 workflow, including deployment management,
approved outbound monitor checks, and optional GitHub Actions sync.

## Live Demo

- **Frontend:** https://deploymate-kappa.vercel.app
- **Backend API:** https://deploymate-api.onrender.com
- **API Documentation:** https://deploymate-api.onrender.com/docs
- **GitHub Repository:** https://github.com/abhishek03gl/DeployMate

## Features

### 1. Deployment Management
- Create and manage deployments.
- Track deployment statuses: Queued, Running, Success and Failed.
- View deployment history.
- Monitor deployment statistics.

### 2. Application Health Monitoring
- Register application URLs for monitoring.
- Check application availability.
- Track online and offline status.
- Maintain monitoring history.

### 3. Log Management
- Store application and deployment logs.
- View and filter logs.
- Track log severity levels.

### 4. Alert Management
- Generate alerts for failed deployments.
- Generate alerts when monitored applications go offline.
- Support alert severity levels.
- Resolve and track active alerts.

### 5. GitHub Actions Integration
- Fetch workflow runs from the GitHub REST API.
- Synchronize workflow information.
- Track workflow status and conclusions.
- View GitHub Actions execution history.
- Use the optional `GITHUB_TOKEN` environment variable to avoid GitHub API rate limits.
- Fall back to unauthenticated GitHub requests when `GITHUB_TOKEN` is unavailable.

### 6. Backend Connection Recovery

The frontend checks `/api/health` before loading dashboard data. A recovery
cycle makes up to five attempts. Each attempt has a shared 15-second timeout
for the health check and dashboard reads, with delays of 2, 4, 8, and 16 seconds
between attempts. The full retry budget is 105 seconds. Only dashboard reads
are retried automatically.

The banner shows when the backend may be waking up and displays retry
progress. Previously loaded data stays visible and is marked as potentially
out of date. When automatic recovery stops, choose **Retry Connection** to
start a new cycle. Normal 15-second polling resumes after recovery. If the
problem persists, check the API URL, CORS, and the backend logs.

This feature handles Render cold starts gracefully. Render still takes the
same time to start the backend.

### 7. Deployment Failure Analysis
- Analyze deployment failure reasons using rule-based diagnosis.
- Identify possible root causes.
- Classify failure severity.
- Provide actionable recommendations.

### 8. Database Persistence
- PostgreSQL integration using SQLAlchemy.
- Persist deployments, monitors, logs, alerts and workflow information.
- Retain application data across backend restarts.

## Technology Stack

| Component | Technologies |
|---|---|
| Frontend | React, JavaScript, Vite |
| UI | CSS, Lucide React |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Driver | pg8000 |
| API Integration | GitHub REST API |
| Testing | Pytest, HTTPX2 |
| CI/CD | GitHub Actions |
| Frontend Hosting | Vercel |
| Backend Hosting | Render |

## Architecture

```text
             User
               |
               v
       React Frontend
           (Vercel)
               |
               | REST API
               v
        FastAPI Backend
           (Render)
               |
       +-------+-------+
       |       |       |
       v       v       v
   PostgreSQL GitHub  Monitoring
   Database   API     Services
       |
       v
 Persistent Data
```

## Project Structure

```text
DeployMate/
│
├── .github/
│   └── workflows/
│       └── ci.yml
│
├── backend/
│   ├── main.py
│   ├── database.py
│   ├── models.py
│   ├── test_main.py
│   ├── requirements.txt
│   └── .env.example
│
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   └── App.css
│   ├── package.json
│   └── index.html
│
├── .gitignore
└── README.md
```

## Getting Started

### Prerequisites

Install the following:

- Python
- Node.js 22 and npm
- PostgreSQL
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/abhishek03gl/DeployMate.git
cd DeployMate
```

### 2. Backend Setup

```bash
cd backend
py -m venv venv
```

From the backend directory, use the virtual environment's Python directly.
This private SQLite example keeps its data outside the checkout and requires
no credentials.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DATABASE_URL = 'sqlite:///' + ($env:LOCALAPPDATA -replace '\\','/') + '/deploymate-private.sqlite'
$env:DEPLOYMATE_DEMO_MODE = 'false'
$env:DATABASE_SSL_VERIFY = 'false'
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

For private PostgreSQL development, provide the pg8000 URL through your
approved secrets workflow. Keep actual credentials out of files on an
unprotected drive.

Backend: http://127.0.0.1:8000

API Documentation: http://127.0.0.1:8000/docs

### 3. Frontend Setup

Open another terminal:

```bash
cd frontend
npm install
```

Start the development server:

```bash
npm run dev
```

Frontend: http://localhost:5173

The frontend uses the Vite loopback proxy in development and the
canonical Vercel same-origin rewrite in production. Set
`VITE_DEV_PROXY_TARGET` only when your loopback backend uses a different port.

## Automated Testing

The backend tests cover API endpoints, deployment lifecycle management and
failure analysis. The frontend tests use mocked requests and timers to cover
recovery, stale data, cancellation and manual retry.

Run the tests:

```powershell
cd backend
py -m pip install -r requirements-test.txt
py -m pytest -v

cd ..\frontend
npm ci
npm test
npm run build
```

## CI/CD Pipeline

DeployMate uses GitHub Actions to automate:

- Backend dependency installation.
- Backend import verification.
- PostgreSQL-backed CI service setup.
- Automated backend tests.
- Frontend dependency installation.
- Automated frontend recovery tests.
- Frontend production build verification.

The pipeline runs on pushes and pull requests targeting the `main` branch.

## Hybrid portfolio deployment

Vercel Hobby serves the React application. One Render Free service serves the
public demo and the authenticated owner workspace. The existing Neon Free
project hosts two logical PostgreSQL 18 databases with separate runtime roles.
The public API can use only the fictional, SELECT-only demo database. Owner
sign-in, reads, and changes use the private database. Registration is unavailable.

The hosted app requires verified TLS, a canonical HTTPS origin, and effective
cross-database denial for both runtime roles. The Vercel rewrite keeps API calls
same-origin. The demo and owner dashboards refresh on demand, and monitoring
and GitHub sync run only when explicitly requested by the owner.

For private local Stage 13 development, keep both demo and hybrid mode disabled
with a separate loopback database. For local hybrid testing and the gated release
procedure, see [Setup and commands](SETUP_AND_COMMANDS.md).

## Author

**Abhishek**

GitHub: https://github.com/abhishek03gl

---

*DeployMate – Making deployment monitoring and failure diagnosis easier.*
