 # DeployMate – Technical Project Documentation

## 1. Project Overview

DeployMate is a full-stack deployment monitoring platform built to simplify deployment tracking, application health monitoring, log management and failure diagnosis.

The platform provides a centralized dashboard where users can manage deployments, monitor application availability, review logs, handle alerts and inspect GitHub Actions workflow runs.

It also includes a rule-based failure analysis module that identifies possible deployment issues and recommends corrective actions.

## 2. Problem Statement

Software deployments involve multiple processes, including build execution, application availability checks, log inspection and failure investigation.

Monitoring these processes separately can make it difficult to identify problems and understand deployment health.

DeployMate addresses this problem by providing a centralized platform for:

- Tracking deployment lifecycle status.
- Monitoring application availability.
- Managing logs and alerts.
- Tracking GitHub Actions workflow executions.
- Analyzing deployment failures.
- Maintaining persistent deployment records.

## 3. Project Objectives

1. Build a centralized deployment monitoring dashboard.
2. Implement REST APIs for deployment lifecycle management.
3. Integrate PostgreSQL for persistent storage.
4. Monitor application health through URL checks.
5. Implement automated alert generation.
6. Integrate GitHub Actions workflow monitoring.
7. Develop rule-based deployment failure analysis.
8. Implement automated testing and CI validation.
9. Deploy the application using cloud hosting platforms.

## 4. System Architecture

DeployMate follows a frontend-backend-database architecture.

### Frontend

The React frontend provides the user interface and communicates with the backend through HTTP REST API requests.

### Backend

The FastAPI backend handles business logic, API requests, database operations, monitoring checks, alert generation and failure analysis.

### Database

PostgreSQL stores application data. SQLAlchemy provides the ORM layer, while pg8000 is used as the PostgreSQL database driver.

### External Integration

The backend communicates with the GitHub REST API to retrieve workflow execution information.

### Architecture Diagram

```text
                 USER
                   |
                   v
            REACT FRONTEND
                VERCEL
                   |
              HTTP REST API
                   |
                   v
             FASTAPI BACKEND
                RENDER
                   |
       +-----------+-----------+
       |           |           |
       v           v           v
   PostgreSQL   GitHub API   URL Monitoring
   Database     Integration  Service
       |
       v
  Persistent Application Data
```

## 5. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React |
| Programming Language | JavaScript |
| Frontend Build Tool | Vite |
| UI Icons | Lucide React |
| Backend | Python |
| Backend Framework | FastAPI |
| API Validation | Pydantic |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| PostgreSQL Driver | pg8000 |
| Environment Configuration | python-dotenv |
| Testing | Pytest |
| API Testing | FastAPI TestClient |
| HTTP Client | HTTPX |
| CI/CD | GitHub Actions |
| Frontend Hosting | Vercel |
| Backend Hosting | Render |

## 6. Functional Modules

### 6.1 Deployment Management

This module manages deployment records and their lifecycle.

Supported lifecycle statuses:

- Queued
- Running
- Success
- Failed

Main operations:

- Create a deployment.
- Retrieve deployment records.
- Start a queued deployment.
- Complete a running deployment.
- Record success or failure.
- View deployment statistics.

### 6.2 Application Health Monitoring

This module monitors registered application URLs.

Main operations:

- Register an application URL.
- Retrieve registered monitors.
- Execute availability checks.
- Track online and offline status.
- Maintain monitoring history.

An offline transition can trigger an alert.

### 6.3 Log Management

The log management module stores and displays application logs.

Supported functionality:

- Create log records.
- Retrieve logs.
- Filter logs.
- Track log severity.

### 6.4 Alert Management

The alert module centralizes important system events.

Alerts can be generated when:

- A deployment fails.
- A monitored application transitions to an offline state.

Alert severity levels include CRITICAL and HIGH.

Users can retrieve alerts and resolve active alerts.

### 6.5 GitHub Actions Integration

DeployMate integrates with the GitHub REST API to retrieve workflow execution details.

The integration supports:

- Synchronizing workflow runs.
- Storing workflow information in PostgreSQL.
- Retrieving synchronized workflow records.
- Displaying workflow status and conclusions.

GitHub API requests use the optional `GITHUB_TOKEN` environment variable when it
is configured. A fine-grained token with read-only Actions permission is suitable
for the workflow-runs endpoint and helps avoid unauthenticated API rate limits.
When the variable is absent, requests remain unauthenticated for local or public
repository access. Rate-limit responses are returned as HTTP 429 with a safe,
actionable message; authentication and permission failures are reported without
exposing the token or upstream response details.

The integration monitors CI workflow executions. It does not itself execute application deployments to Vercel or Render.

### 6.6 Backend Connection Recovery

The React frontend starts each attempt with `GET /api/health`, then reads the
dashboard, deployments, monitors, logs and alerts in parallel. These reads
share a 15-second deadline. Up to five attempts and delays of 2, 4, 8, and 16
seconds give the cycle a 105-second budget. Network failures, timeouts and
HTTP 408, 429, 500, 502, 503 and 504 are eligible for recovery. Other HTTP
errors end the cycle immediately. Mutation requests keep their existing
single-send behavior. GitHub workflow reads have a separate timeout and
cannot block dashboard recovery.

The dashboard applies a new snapshot after all core reads succeed. During
an outage the previous snapshot remains visible with a stale-data notice.
The banner shows connection state and retry progress. Concurrent refreshes
share the active cycle, and React cleanup cancels its requests and timers,
including during Strict Mode remounts. Polling runs 15 seconds after each
successful load. Once a cycle fails, **Retry Connection** starts a fresh cycle
and a successful retry resumes polling.

This handles Render cold starts gracefully while Render takes its usual time
to start the backend. If recovery keeps failing, check the Render service
logs and verify the same-origin API proxy. `VITE_API_URL` selects only a local
loopback target.

### 6.7 Deployment Failure Analysis

This module performs rule-based analysis of deployment failure reasons.

It identifies possible categories such as:

| Failure Category | Example |
|---|---|
| Database | Database connection refused |
| Dependencies | Module not found |
| Configuration | Missing environment variable |
| Network | Request timeout |
| Build and Testing | Build or test failure |
| Unknown | Unrecognized failure reason |

The analysis provides:

- Possible root cause.
- Failure severity.
- Recommended corrective action.
- Analysis type.

The current implementation uses predefined keyword-based rules rather than a generative AI model.

### 6.7 Dashboard

The dashboard provides a centralized overview of the platform.

It presents deployment statistics, monitoring information, logs, alerts and GitHub Actions workflow information.

## 7. Database Design

DeployMate uses PostgreSQL for persistent storage.

SQLAlchemy models define the database structure.

### 7.1 Deployment

Stores deployment records and lifecycle information.

### 7.2 Monitor

Stores registered application URLs and monitoring information.

### 7.3 Log

Stores application and deployment log records.

### 7.4 Alert

Stores generated alerts, severity and resolution information.

### 7.5 GitHubWorkflowRun

Stores GitHub Actions workflow execution metadata, including:

- Workflow name.
- Run number.
- Branch.
- Commit SHA.
- Event type.
- Execution status.
- Conclusion.
- Workflow URL.
- Creation and update timestamps.

### 7.6 DeploymentAnalysis

Stores deployment failure analysis information, including:

- Related deployment ID.
- Failure reason.
- Root cause.
- Severity.
- Recommendation.
- Analysis type.
- Creation timestamp.

### 7.7 Authentication tables

| Table | Purpose |
|---|---|
| `users` | Owner identity, unique normalized email, Argon2id password hash, creation timestamp, and account status |
| `dashboard_owner` | Database-enforced singleton that links the one approved user to the dashboard |
| `auth_invitations` | One-time email-bound invitation digests, expiration, and consumption |
| `auth_sessions` | Opaque session digests, owner reference, CSRF value, creation, expiration, and revocation |
| `auth_rate_limits` | Time-bounded shared and account-level counters for login and registration |

Alembic verifies all legacy tables before adopting an existing schema. The
first revision also supports an empty database. The second revision adds only
authentication tables. Deployments, analyses, monitors, logs, alerts, and
GitHub workflow records retain their existing IDs and contents.

## 8. Backend API Design

The backend exposes REST API endpoints through FastAPI.

The API groups include:

| API Group | Purpose |
|---|---|
| `GET /api/health` | Public liveness response |
| `POST /api/auth/register` | Consume a valid invitation and create the initial owner |
| `POST /api/auth/login` | Verify credentials and issue a new session |
| `GET /api/auth/me` | Return the signed-in user's profile, session expiry, and CSRF value |
| `POST /api/auth/logout` | Revoke the session and clear its cookie |
| `/api/dashboard` | Dashboard statistics |
| `/api/deployments` | Deployment management |
| `/api/monitors` | Application health monitoring |
| `/api/logs` | Log management |
| `/api/alerts` | Alert management |
| `/api/github/sync` | Synchronize GitHub workflow runs |
| `/api/github/workflow-runs` | Retrieve workflow run records |
| `/api/deployments/{deployment_id}/analysis` | Retrieve deployment failure analysis |

All project endpoints require the active owner, including reads. State-changing
browser requests also require the expected origin and a CSRF token where a
session exists. Missing credentials return `401`; denied access or invalid
origin/CSRF returns `403`. Interactive API documentation is disabled.

## 9. Deployment Lifecycle

The deployment lifecycle follows this sequence:

```text
       Create Deployment
               |
               v
            QUEUED
               |
               v
       Start Deployment
               |
               v
            RUNNING
               |
               v
       Complete Deployment
               |
         +-----+-----+
         |           |
         v           v
       SUCCESS     FAILED
                     |
                     v
              Failure Analysis
                     |
                     v
               Alert Created
```

## 10. Failure Analysis Workflow

When a deployment is completed with a failed status:

1. The deployment status is updated.
2. The failure reason is processed.
3. The rule-based analysis function evaluates the failure reason.
4. A possible root cause is identified.
5. Severity is assigned based on the deployment environment.
6. A recommendation is generated.
7. The analysis is saved in PostgreSQL.
8. A deployment failure alert is created.

## 11. Testing Strategy

The backend contains automated tests implemented using Pytest. Frontend
connection recovery behavior is tested with Node's built-in test runner.

The test suite includes:

- Root endpoint tests.
- Dashboard API tests.
- Deployment API tests.
- Monitor API tests.
- Log API tests.
- Alert API tests.
- GitHub workflow API tests.
- Frontend timeout, retry, cancellation, and recovery tests.
- Failure analysis rule tests.
- Deployment lifecycle tests.
- Invalid operation tests.

The backend test suite uses an isolated in-memory SQLite database for unit tests
and disposable PostgreSQL databases for migration and concurrent registration tests. Run
`python -m pytest -v` from `backend/` and `npm test` from `frontend/`.
The frontend suite covers both automatic and manual recovery with mocked
requests and controlled timers.

## 12. CI/CD Pipeline

GitHub Actions automates backend and frontend validation.

### Backend CI

- Sets up Python.
- Installs backend dependencies.
- Starts a PostgreSQL service for CI.
- Executes backend, authentication, migration, and concurrency tests.

### Frontend CI

- Sets up Node.js.
- Installs dependencies using npm.
- Executes automated frontend tests.
- Builds the production frontend.
- Verifies lint and runs Playwright against a disposable backend through the same-origin preview proxy.

The workflow runs on pushes and pull requests targeting `main`.

## 13. Production Deployment Architecture

DeployMate is hosted using Vercel and Render.

| Component | Hosting Platform |
|---|---|
| React Frontend | Vercel |
| FastAPI Backend | Render |
| PostgreSQL Database | Render |

The browser uses relative `/api` paths. The Vercel rewrite forwards them to the
fixed Render backend and disables rewrite caching. Private responses also
carry `Cache-Control: no-store`. Production cookies are secure, host-only, and
HttpOnly. They use SameSite=Lax and expire eight hours after login. The server
enforces expiration and revocation even if a browser retains an old cookie.

The backend uses the `DATABASE_URL` environment variable for database connectivity.

Sensitive environment configuration is kept outside the Git repository.

## 14. Security and Configuration

The project follows basic configuration and security practices:

- Environment variables are used for database and optional GitHub API configuration.
- `.env` files are excluded from Git.
- `.env.example` provides a configuration template.
- Production environment variables are configured through hosting dashboards.
- The same-origin proxy keeps session cookies independent of third-party cookie support.
- PostgreSQL rate limits apply to the login and invitation registration routes.
- Monitor checks require approved public hosts, validate the connected address,
  keep TLS validation enabled, and never follow redirects. Existing disallowed
  destinations retain their records and history but cannot be checked.
- Password validation uses a local digest-only blocklist derived from the
  [SecLists common-password corpus](https://github.com/danielmiessler/SecLists/blob/master/Passwords/Common-Credentials/xato-net-10-million-passwords-1000000.txt).
  Session IDs and invitation codes are stored
  only as digests. Authentication inputs are excluded from validation responses.

## 15. Current Limitations

- Failure analysis is rule-based rather than powered by a machine learning or generative AI model.
- Application monitoring currently focuses on URL availability checks.
- GitHub integration retrieves workflow execution metadata rather than triggering workflows.
- The dashboard supports one owner. Additional users, roles, self-service
  account recovery, and multifactor authentication are outside this release.
- Monitoring and notification capabilities can be expanded further.

## 16. Future Scope

Potential improvements include:

1. Real-time monitoring and notifications.
2. Advanced deployment analytics and visualizations.
3. Workspace membership and role-based access control.
4. More detailed application performance monitoring.
5. Integration with additional CI/CD platforms.
6. Advanced failure classification and diagnosis.
7. Deployment automation integrations.

## 17. Conclusion

DeployMate demonstrates the development of a full-stack deployment monitoring platform using modern web technologies.

The project combines REST API development, database integration, external API integration, automated testing, CI/CD workflows and cloud deployment.

It provides practical experience in designing and deploying a multi-component software application while establishing a foundation for more advanced deployment monitoring capabilities.
