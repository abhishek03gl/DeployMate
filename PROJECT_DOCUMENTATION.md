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
   Database     Private Only Private Only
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
logs and verify that the same-origin Vite proxy or Vercel rewrite reaches the backend.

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

## 8. Backend API Design

The backend exposes REST API endpoints through FastAPI.

The API groups include:

| API Group | Purpose |
|---|---|
| `/` | Backend health and root endpoint |
| `/api/dashboard` | Dashboard statistics |
| `/api/deployments` | Deployment management |
| `/api/monitors` | Application health monitoring |
| `/api/logs` | Log management |
| `/api/alerts` | Alert management |
| `/api/github/sync` | Synchronize GitHub workflow runs |
| `/api/github/workflow-runs` | Retrieve workflow run records |
| `/api/deployments/{deployment_id}/analysis` | Retrieve deployment failure analysis |

In private development, interactive API documentation is available through Swagger UI at `/docs`.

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

The backend test suite uses an isolated in-memory SQLite database. Run
`python -m pytest -v` from `backend/` and `npm test` from `frontend/`.
The frontend suite covers both automatic and manual recovery with mocked
requests and controlled timers.

## 12. CI/CD Pipeline

GitHub Actions automates backend and frontend validation.

### Backend CI

- Sets up Python.
- Installs backend dependencies.
- Starts a PostgreSQL service for CI.
- Verifies backend imports.
- Executes automated tests.

### Frontend CI

- Sets up Node.js.
- Installs dependencies using npm.
- Executes automated frontend tests.
- Builds the production frontend.

The workflow runs on pushes and pull requests targeting `main`.

## 13. Production Deployment Architecture

The portfolio uses Vercel Hobby, one Render Free API, and two PostgreSQL 18
databases in the existing Neon Free project. Vercel rewrites same-origin
`/api` requests to Render at the canonical HTTPS hostname.

## 14. Public and private boundaries

| Entry point | Data and authorization |
|---|---|
| Public `/api/*` | Fictional fixtures only. The runtime login has SELECT privileges and uses read-only transactions. Writes and outbound operations are unavailable. |
| `/api/owner/auth/*` | Login, session lookup, and logout for the singleton owner. Credentials and rate-limit records use the private database. |
| `/api/owner/*` | Separate mounted router and database session. Every management route requires the owner session. Mutations also require the expected Origin, request marker, and CSRF token. |

The two runtime roles have no shared role memberships, database ownership, or
peer database CONNECT access, including through PUBLIC and inherited grants.
Startup verifies the boundary and the fictional fixture. The deploy-time
operator bootstraps and recovers the one account through a private prompt.
Authentication uses Argon2id, expiring revocable server-side sessions, and a
Secure, HttpOnly, SameSite cookie on the canonical origin. No registration
endpoint or invitation is shipped.

Public and private API responses use no-store. Private React views are
unmounted on sign-out or session loss and cleared on page navigation. The
backend suppresses access logs in hybrid mode and strips raw validation and
unexpected error details. Owner monitor checks verify DNS results, pin the
public address, verify the original HTTPS hostname, and follow no redirects.
GitHub synchronization is explicit and uses an optional scoped token.

## 15. Operational limits

Render and Neon cold starts apply to both workspaces. Usage on the two Neon
databases shares one Free project allowance. The hosted dashboards use manual
refresh. A backend compromise could expose both runtime credentials, and a
private database configuration failure can block startup for both workspaces.
Use the deployment and recovery checklist before publishing the hybrid service.

## 17. Conclusion

DeployMate demonstrates the development of a full-stack deployment monitoring platform using modern web technologies.

The project combines REST API development, database integration, external API integration, automated testing, CI/CD workflows and cloud deployment.

It provides practical experience in designing and deploying a multi-component software application while establishing a foundation for more advanced deployment monitoring capabilities.
