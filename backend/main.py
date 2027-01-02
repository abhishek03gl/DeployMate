import json
import logging
import os
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, FastAPI, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from database import Base, create_configured_engine
from demo_data import require_demo_fixture
from hybrid import SafeResponses, configure_owner_engine, create_owner_app, flag, validation_error
import models
from monitor_security import BlockedDestination, MonitorBusy, check_destination, verify_destination

GITHUB_REPO_OWNER = "abhishek03gl"
GITHUB_REPO_NAME = "DeployMate"
GITHUB_API_URL = (
    f"https://api.github.com/repos/{GITHUB_REPO_OWNER}/"
    f"{GITHUB_REPO_NAME}/actions/runs?per_page=20"
)
GITHUB_API_ORIGIN = "https://api.github.com"


def _is_trusted_github_url(url):
    parsed_url = urlparse(url)
    return (
        parsed_url.scheme == "https"
        and f"{parsed_url.scheme}://{parsed_url.netloc}" == GITHUB_API_ORIGIN
    )


class _TrustedGitHubRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self, req, fp, code, msg, headers, newurl
    ):
        if not _is_trusted_github_url(newurl):
            raise HTTPError(
                newurl,
                code,
                "Refusing redirect to an untrusted GitHub API host",
                headers,
                fp,
            )

        return super().redirect_request(req, fp, code, msg, headers, newurl)


github_opener = build_opener(_TrustedGitHubRedirectHandler())
DEMO_MODE = flag("DEPLOYMATE_DEMO_MODE")
HYBRID_MODE = flag("DEPLOYMATE_HYBRID_MODE")
if (os.getenv("RENDER") or os.getenv("RENDER_SERVICE_ID")) and not HYBRID_MODE:
    raise RuntimeError("Hosted DeployMate requires hybrid mode and isolated database credentials.")
if HYBRID_MODE and not DEMO_MODE:
    raise RuntimeError("Hybrid mode requires the fictional public demo database.")
engine = create_configured_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False)
owner_engine = configure_owner_engine(engine) if HYBRID_MODE else None
workspace = APIRouter()

app = FastAPI(
    title="DeployMate API",
    description="Intelligent Deployment Monitoring Platform",
    version="1.0.0",
    openapi_url=None if DEMO_MODE else "/openapi.json",
)

app.add_middleware(SafeResponses)
app.add_exception_handler(RequestValidationError, validation_error)
if HYBRID_MODE:
    # Access logs can contain private GET query strings.
    logging.getLogger("uvicorn.access").disabled = True

if DEMO_MODE:
    if engine.dialect.name == "postgresql" and os.getenv("DATABASE_SSL_VERIFY", "false").lower() != "true":
        raise RuntimeError("Public PostgreSQL demo mode requires verified TLS.")
    with SessionLocal() as db:
        if engine.dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))
            can_write = db.scalar(text(
                "SELECT has_schema_privilege(current_user, 'public', 'CREATE') OR EXISTS ("
                "SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND "
                "(has_table_privilege(format('%I.%I', schemaname, tablename), "
                "'INSERT,UPDATE,DELETE,TRUNCATE') OR "
                "has_any_column_privilege(format('%I.%I', schemaname, tablename), 'INSERT,UPDATE')))"
            ))
            if can_write:
                raise RuntimeError("Public PostgreSQL demo mode requires a read-only app role.")
        require_demo_fixture(db)
else:
    Base.metadata.create_all(bind=engine)


@app.middleware("http")
async def enforce_demo_reads(request, call_next):
    owner_route = HYBRID_MODE and request.url.path.startswith("/api/owner/")
    if DEMO_MODE and not owner_route and request.method not in {"GET", "HEAD", "OPTIONS"}:
        return JSONResponse(
            status_code=405,
            content={"detail": "The public demo is read-only."},
            headers={"Allow": "GET, HEAD, OPTIONS"},
        )
    return await call_next(request)


def parse_github_datetime(value):
    if not value:
        return None

    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def fetch_github_workflow_runs():
    github_token = os.getenv("GITHUB_TOKEN", "").strip()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "DeployMate",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    # Preserve unauthenticated access for local development without a token.
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    if not _is_trusted_github_url(GITHUB_API_URL):
        raise HTTPException(
            status_code=502,
            detail="GitHub API configuration is not trusted.",
        )

    request = Request(GITHUB_API_URL, headers=headers)

    try:
        with github_opener.open(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
            return data.get("workflow_runs", [])

    except HTTPError as error:
        error_headers = error.headers or {}
        rate_limit_remaining = error_headers.get("X-RateLimit-Remaining")
        response_body = ""
        try:
            response_body = error.read().decode("utf-8", errors="replace")
        except (AttributeError, OSError, TypeError):
            pass

        try:
            payload = json.loads(response_body)
        except (TypeError, ValueError):
            payload = None
        github_message = payload.get("message") if isinstance(payload, dict) else None

        is_rate_limited = (
            error.code == 429
            or (
                error.code == 403
                and (
                    rate_limit_remaining == "0"
                    or error_headers.get("Retry-After")
                    or (
                        isinstance(github_message, str)
                        and "rate limit" in github_message.lower()
                    )
                )
            )
        )
        if is_rate_limited:
            response_headers = {}
            retry_after = error.headers.get("Retry-After")
            if (
                isinstance(retry_after, str)
                and retry_after.isascii()
                and retry_after.isdecimal()
            ):
                response_headers["Retry-After"] = retry_after
            raise HTTPException(
                status_code=429,
                detail="GitHub API rate limit exceeded. Please try again later.",
                headers=response_headers or None,
            )

        if error.code == 401:
            raise HTTPException(
                status_code=502,
                detail=(
                    "GitHub authentication failed. Check that GITHUB_TOKEN "
                    "is valid and has access to the repository."
                ),
            )

        if error.code == 403:
            if isinstance(github_message, str) and any(
                phrase in github_message.lower()
                for phrase in (
                    "resource not accessible",
                    "insufficient permission",
                    "permission to access",
                )
            ):
                raise HTTPException(
                    status_code=502,
                    detail=(
                        "GitHub token does not have permission to read "
                        "workflow runs."
                    ),
                )

            raise HTTPException(
                status_code=502,
                detail=(
                    "GitHub denied access to workflow runs."
                ),
            )

        raise HTTPException(
            status_code=502,
            detail=f"GitHub API request failed (HTTP {error.code}).",
        )

    except URLError:
        raise HTTPException(
            status_code=503,
            detail="Unable to connect to GitHub. Please try again.",
        )

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://deploymate-kappa.vercel.app",
        *[
            f"http://{host}:{port}"
            for host in ("localhost", "127.0.0.1")
            for port in (4173, 5173, 5174)
        ],
    ],
    allow_credentials=not DEMO_MODE,
    allow_methods=["GET", "HEAD", "OPTIONS"] if DEMO_MODE else ["*"],
    allow_headers=["*"],
)


# ==========================================
# DATABASE SESSION
# ==========================================

def get_db():
    db = SessionLocal()
    try:
        if DEMO_MODE and db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))
        yield db
    finally:
        db.close()


# ==========================================
# PYDANTIC MODELS
# ==========================================

class DeploymentCreate(BaseModel):
    project_name: str = Field(min_length=2, max_length=100)
    environment: Literal["Development", "Staging", "Production"]
    version: str = Field(min_length=1, max_length=30)


class DeploymentResult(BaseModel):
    status: Literal["Success", "Failed"]
    failure_reason: str | None = Field(
        default=None,
        max_length=2000
    )


class MonitorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    url: str = Field(min_length=8, max_length=500)


class LogCreate(BaseModel):
    application: str = Field(min_length=2, max_length=100)
    level: Literal["INFO", "WARNING", "ERROR"]
    message: str = Field(min_length=1, max_length=2000)


# ==========================================
# SERIALIZATION HELPERS
# ==========================================

def deployment_data(deployment):
    return {
        "id": deployment.id,
        "project_name": deployment.project_name,
        "environment": deployment.environment,
        "version": deployment.version,
        "status": deployment.status,
        "created_at": deployment.created_at,
        "started_at": deployment.started_at,
        "completed_at": deployment.completed_at
    }


def monitor_data(monitor):
    return {
        "id": monitor.id,
        "name": monitor.name,
        "url": monitor.url,
        "status": monitor.status,
        "response_time_ms": monitor.response_time_ms,
        "status_code": monitor.status_code,
        "last_checked": monitor.last_checked,
        "history": monitor.history or []
    }


def log_data(log):
    return {
        "id": log.id,
        "application": log.application,
        "level": log.level,
        "message": log.message,
        "timestamp": log.timestamp
    }


def alert_data(alert):
    return {
        "id": alert.id,
        "title": alert.title,
        "message": alert.message,
        "severity": alert.severity,
        "source": alert.source,
        "source_id": alert.source_id,
        "status": alert.status,
        "created_at": alert.created_at,
        "resolved_at": alert.resolved_at
    }


# ==========================================
# STAGE 7 - ALERT MANAGEMENT
# ==========================================

def create_alert(db, title, message, severity, source, source_id):

    new_alert = models.Alert(
        id=str(uuid4()),
        title=title,
        message=message,
        severity=severity,
        source=source,
        source_id=source_id,
        status="Active",
        created_at=datetime.now(timezone.utc),
        resolved_at=None
    )

    db.add(new_alert)

    return new_alert


# ==========================================
# HOME AND HEALTH
# ==========================================

@app.get("/")
def home():
    return {
        "message": "Welcome to DeployMate API",
        "status": "running"
    }


@app.get("/api/health")
def health_check():
    return {
        "application": "DeployMate",
        "status": "healthy",
        "demo_mode": DEMO_MODE,
        "hybrid_mode": HYBRID_MODE,
        "timestamp": datetime.now(timezone.utc)
    }


# ==========================================
# DASHBOARD STATISTICS
# ==========================================

@workspace.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):

    deployments = db.query(models.Deployment).all()

    total = len(deployments)

    successful = sum(
        1 for d in deployments if d.status == "Success"
    )

    failed = sum(
        1 for d in deployments if d.status == "Failed"
    )

    running = sum(
        1 for d in deployments if d.status == "Running"
    )

    queued = sum(
        1 for d in deployments if d.status == "Queued"
    )

    completed = successful + failed

    success_rate = (
        round((successful / completed) * 100, 1)
        if completed > 0 else 0
    )

    return {
        "total_deployments": total,
        "successful_deployments": successful,
        "failed_deployments": failed,
        "running_deployments": running,
        "queued_deployments": queued,
        "success_rate": success_rate,
        "active_services": 4
    }


# ==========================================
# STAGE 2-4 - DEPLOYMENT MANAGEMENT
# ==========================================

@workspace.post("/deployments", status_code=201)
def create_deployment(
    deployment: DeploymentCreate,
    db: Session = Depends(get_db)
):

    new_deployment = models.Deployment(
        id=str(uuid4()),
        project_name=deployment.project_name,
        environment=deployment.environment,
        version=deployment.version,
        status="Queued",
        created_at=datetime.now(timezone.utc)
    )

    db.add(new_deployment)
    db.commit()
    db.refresh(new_deployment)

    return {
        "message": "Deployment created successfully",
        "deployment": deployment_data(new_deployment)
    }


@workspace.get("/deployments")
def get_deployments(db: Session = Depends(get_db)):

    deployments = (
        db.query(models.Deployment)
        .order_by(models.Deployment.created_at.desc())
        .all()
    )

    return {
        "total": len(deployments),
        "deployments": [
            deployment_data(d) for d in deployments
        ]
    }


@workspace.get("/deployments/{deployment_id}")
def get_deployment(
    deployment_id: str,
    db: Session = Depends(get_db)
):

    deployment = db.query(models.Deployment).filter(
        models.Deployment.id == deployment_id
    ).first()

    if not deployment:
        raise HTTPException(
            status_code=404,
            detail="Deployment not found"
        )

    return deployment_data(deployment)


@workspace.post("/deployments/{deployment_id}/start")
def start_deployment(
    deployment_id: str,
    db: Session = Depends(get_db)
):

    deployment = db.query(models.Deployment).filter(
        models.Deployment.id == deployment_id
    ).first()

    if not deployment:
        raise HTTPException(
            status_code=404,
            detail="Deployment not found"
        )

    if deployment.status != "Queued":
        raise HTTPException(
            status_code=409,
            detail="Only queued deployments can be started."
        )

    deployment.status = "Running"
    deployment.started_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(deployment)

    return {
        "message": "Deployment started successfully",
        "deployment": deployment_data(deployment)
    }



@workspace.post("/deployments/{deployment_id}/complete")
def complete_deployment(
    deployment_id: str,
    result: DeploymentResult,
    db: Session = Depends(get_db)
):
    deployment = db.query(models.Deployment).filter(
        models.Deployment.id == deployment_id
    ).first()

    if not deployment:
        raise HTTPException(
            status_code=404,
            detail="Deployment not found"
        )

    if deployment.status != "Running":
        raise HTTPException(
            status_code=409,
            detail="Only running deployments can be completed."
        )

    deployment.status = result.status
    deployment.completed_at = datetime.now(timezone.utc)

    if result.status == "Failed":
        failure_reason = (
            result.failure_reason
            or "No specific failure details were provided."
        )

        analysis_result = analyze_deployment_failure(
            failure_reason,
            deployment.environment
        )

        new_analysis = models.DeploymentAnalysis(
            deployment_id=deployment.id,
            failure_reason=failure_reason,
            root_cause=analysis_result["root_cause"],
            severity=analysis_result["severity"],
            recommendation=analysis_result["recommendation"],
            analysis_type=analysis_result["analysis_type"]
        )

        db.add(new_analysis)

        create_alert(
            db,
            title="Deployment Failed",
            message=(
                f"Deployment of {deployment.project_name} failed. "
                f"Likely cause: {analysis_result['root_cause']}"
            ),
            severity=analysis_result["severity"],
            source="Deployment",
            source_id=deployment.id
        )

    db.commit()
    db.refresh(deployment)

    return {
        "message": f"Deployment marked as {result.status}",
        "deployment": deployment_data(deployment)
    }


# ==========================================
# STAGE 10 - DEPLOYMENT FAILURE ANALYSIS API
# ==========================================

@workspace.get("/deployments/{deployment_id}/analysis")
def get_deployment_analysis(
    deployment_id: str,
    db: Session = Depends(get_db)
):
    deployment = db.query(models.Deployment).filter(
        models.Deployment.id == deployment_id
    ).first()

    if not deployment:
        raise HTTPException(
            status_code=404,
            detail="Deployment not found."
        )

    analysis = (
        db.query(models.DeploymentAnalysis)
        .filter(
            models.DeploymentAnalysis.deployment_id == deployment_id
        )
        .order_by(
            models.DeploymentAnalysis.created_at.desc()
        )
        .first()
    )

    if not analysis:
        raise HTTPException(
            status_code=404,
            detail="No failure analysis found for this deployment."
        )

    return {
        "deployment_id": analysis.deployment_id,
        "project_name": deployment.project_name,
        "environment": deployment.environment,
        "failure_reason": analysis.failure_reason,
        "root_cause": analysis.root_cause,
        "severity": analysis.severity,
        "recommendation": analysis.recommendation,
        "analysis_type": analysis.analysis_type,
        "created_at": analysis.created_at
    }
# ==========================================
# STAGE 5 - APPLICATION HEALTH MONITORING
# ==========================================

@workspace.post("/monitors", status_code=201)
def create_monitor(
    monitor: MonitorCreate,
    db: Session = Depends(get_db)
):

    try:
        verify_destination(monitor.url)
    except BlockedDestination:
        raise HTTPException(status_code=400, detail="Monitor URL is not approved for outbound checks.") from None
    except MonitorBusy:
        raise HTTPException(status_code=503, detail="Monitor checks are busy. Try again shortly.") from None

    new_monitor = models.Monitor(
        id=str(uuid4()),
        name=monitor.name,
        url=monitor.url,
        status="Not Checked",
        history=[]
    )

    db.add(new_monitor)
    db.commit()
    db.refresh(new_monitor)

    return {
        "message": "Application registered successfully",
        "monitor": monitor_data(new_monitor)
    }


@workspace.get("/monitors")
def get_monitors(db: Session = Depends(get_db)):

    monitors = db.query(models.Monitor).all()

    return {
        "total": len(monitors),
        "monitors": [
            monitor_data(m) for m in monitors
        ]
    }


@workspace.post("/monitors/{monitor_id}/check")
def check_monitor(
    monitor_id: str,
    db: Session = Depends(get_db)
):

    monitor = db.query(models.Monitor).filter(
        models.Monitor.id == monitor_id
    ).first()

    if not monitor:
        raise HTTPException(
            status_code=404,
            detail="Monitored application not found"
        )

    start_time = time.perf_counter()
    status_code = None
    error_message = None

    try:
        status_code = check_destination(monitor.url)
    except BlockedDestination:
        raise HTTPException(status_code=400, detail="Monitor URL is not approved for outbound checks.") from None
    except MonitorBusy:
        raise HTTPException(status_code=503, detail="Monitor checks are busy. Try again shortly.") from None

    if status_code is None:
        error_message = "No response from the monitor destination."
    elif status_code >= 400:
        error_message = f"HTTP error: {status_code}"

    response_time = round(
        (time.perf_counter() - start_time) * 1000, 2
    )

    is_online = (
        status_code is not None
        and 200 <= status_code < 400
    )

    current_status = "Online" if is_online else "Offline"
    previous_status = monitor.status

    if current_status == "Offline" and previous_status != "Offline":
        create_alert(
            db,
            title="Application Offline",
            message=f"{monitor.name} is offline. Error: {error_message or 'Application returned an unsuccessful HTTP status.'}",
            severity="CRITICAL",
            source="Monitor",
            source_id=monitor.id
        )

    checked_at = datetime.now(timezone.utc)

    check_result = {
        "status": current_status,
        "response_time_ms": response_time,
        "status_code": status_code,
        "checked_at": checked_at.isoformat(),
        "error": error_message
    }

    monitor.status = current_status
    monitor.response_time_ms = response_time
    monitor.status_code = status_code
    monitor.last_checked = checked_at

    history = list(monitor.history or [])
    history.append(check_result)
    monitor.history = history

    db.commit()

    return {
        "message": "Health check completed",
        "result": check_result
    }


@workspace.get("/monitors/{monitor_id}/history")
def get_monitor_history(
    monitor_id: str,
    db: Session = Depends(get_db)
):

    monitor = db.query(models.Monitor).filter(
        models.Monitor.id == monitor_id
    ).first()

    if not monitor:
        raise HTTPException(
            status_code=404,
            detail="Monitored application not found"
        )

    return {
        "application": monitor.name,
        "history": monitor.history or []
    }


# ==========================================
# STAGE 6 - LOG MANAGEMENT
# ==========================================

@workspace.post("/logs", status_code=201)
def create_log(
    log: LogCreate,
    db: Session = Depends(get_db)
):

    new_log = models.Log(
        id=str(uuid4()),
        application=log.application,
        level=log.level,
        message=log.message,
        timestamp=datetime.now(timezone.utc)
    )

    db.add(new_log)
    db.commit()
    db.refresh(new_log)

    return {
        "message": "Log created successfully",
        "log": log_data(new_log)
    }


@workspace.get("/logs")
def get_logs(
    level: str = None,
    application: str = None,
    search: str = None,
    db: Session = Depends(get_db)
):

    query = db.query(models.Log)

    if level:
        query = query.filter(
            models.Log.level == level.upper()
        )

    if application:
        query = query.filter(
            models.Log.application.ilike(f"%{application}%")
        )

    if search:
        query = query.filter(
            models.Log.message.ilike(f"%{search}%")
        )

    filtered_logs = (
        query.order_by(models.Log.timestamp.desc()).all()
    )

    return {
        "total": len(filtered_logs),
        "logs": [
            log_data(log) for log in filtered_logs
        ]
    }


@workspace.get("/logs/{log_id}")
def get_log(
    log_id: str,
    db: Session = Depends(get_db)
):

    log = db.query(models.Log).filter(
        models.Log.id == log_id
    ).first()

    if not log:
        raise HTTPException(
            status_code=404,
            detail="Log not found"
        )

    return log_data(log)

# ==========================================
# STAGE 10 - FAILURE DIAGNOSIS ENGINE
# ==========================================

def analyze_deployment_failure(failure_reason, environment):
    reason = failure_reason.lower()

    # Database-related failures
    if any(word in reason for word in [
        "database", "postgres", "sql",
        "connection refused", "authentication failed"
    ]):
        root_cause = (
            "The application may be unable to establish "
            "a connection with its database."
        )

        recommendation = (
            "Verify the database URL and credentials. "
            "Ensure the database server is running and "
            "accessible from the application."
        )

    # Dependency-related failures
    elif any(word in reason for word in [
        "module not found", "no module named",
        "dependency", "package not found",
        "import error"
    ]):
        root_cause = (
            "A required application dependency may be "
            "missing or incorrectly configured."
        )

        recommendation = (
            "Check the dependency configuration file, "
            "install the missing packages, and verify "
            "the application environment."
        )

    # Environment and configuration failures
    elif any(word in reason for word in [
        "environment variable", "missing secret",
        "configuration", "config error",
        "api key", "secret"
    ]):
        root_cause = (
            "A required environment variable, secret, "
            "or configuration value may be missing."
        )

        recommendation = (
            "Verify all required environment variables "
            "and secrets. Check that the deployment "
            "environment has the correct configuration."
        )

    # Network-related failures
    elif any(word in reason for word in [
        "timeout", "timed out", "network",
        "dns", "unreachable", "connection reset"
    ]):
        root_cause = (
            "The deployment may have encountered a "
            "network connectivity issue or timeout."
        )

        recommendation = (
            "Check network connectivity, DNS settings, "
            "firewall rules, and service availability. "
            "Review timeout configuration."
        )

    # Build and testing failures
    elif any(word in reason for word in [
        "build failed", "syntax error",
        "compilation", "test failed",
        "lint error"
    ]):
        root_cause = (
            "The application may contain a build, "
            "compilation, or automated testing error."
        )

        recommendation = (
            "Review the build and test logs. Fix the "
            "reported errors and rerun the CI pipeline."
        )

    # Unknown failures
    else:
        root_cause = (
            "The exact failure cause could not be "
            "identified from the supplied error details."
        )

        recommendation = (
            "Review the deployment logs, inspect the "
            "application configuration, and identify "
            "the first error reported during deployment."
        )

    severity = (
        "CRITICAL"
        if environment == "Production"
        else "HIGH"
    )

    return {
        "root_cause": root_cause,
        "recommendation": recommendation,
        "severity": severity,
        "analysis_type": "Rule-Based"
    }

# ==========================================
# STAGE 7 - ALERT MANAGEMENT
# ==========================================

@workspace.get("/alerts")
def get_alerts(db: Session = Depends(get_db)):

    alerts = (
        db.query(models.Alert)
        .order_by(models.Alert.created_at.desc())
        .all()
    )

    return {
        "total": len(alerts),
        "active": sum(
            1 for alert in alerts
            if alert.status == "Active"
        ),
        "resolved": sum(
            1 for alert in alerts
            if alert.status == "Resolved"
        ),
        "alerts": [
            alert_data(alert) for alert in alerts
        ]
    }


@workspace.get("/alerts/{alert_id}")
def get_alert(
    alert_id: str,
    db: Session = Depends(get_db)
):

    alert = db.query(models.Alert).filter(
        models.Alert.id == alert_id
    ).first()

    if not alert:
        raise HTTPException(
            status_code=404,
            detail="Alert not found"
        )

    return alert_data(alert)


@workspace.post("/alerts/{alert_id}/resolve")
def resolve_alert(
    alert_id: str,
    db: Session = Depends(get_db)
):

    alert = db.query(models.Alert).filter(
        models.Alert.id == alert_id
    ).first()

    if not alert:
        raise HTTPException(
            status_code=404,
            detail="Alert not found"
        )

    if alert.status == "Resolved":
        raise HTTPException(
            status_code=409,
            detail="Alert is already resolved."
        )

    alert.status = "Resolved"
    alert.resolved_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(alert)

    return {
        "message": "Alert resolved successfully",
        "alert": alert_data(alert)
    }

@workspace.post("/github/sync")
def sync_github_workflow_runs(db: Session = Depends(get_db)):
    workflow_runs = fetch_github_workflow_runs()

    synced_count = 0

    for run in workflow_runs:
        run_id = str(run["id"])

        workflow_run = (
            db.query(models.GitHubWorkflowRun)
            .filter(models.GitHubWorkflowRun.id == run_id)
            .first()
        )

        if not workflow_run:
            workflow_run = models.GitHubWorkflowRun(id=run_id)
            db.add(workflow_run)

        workflow_run.name = (
            run.get("name") or run.get("display_title") or "GitHub Actions"
        )
        workflow_run.run_number = run["run_number"]
        workflow_run.workflow_id = (
            str(run["workflow_id"]) if run.get("workflow_id") else None
        )
        workflow_run.head_branch = run.get("head_branch")
        workflow_run.head_sha = run.get("head_sha")
        workflow_run.event = run.get("event")
        workflow_run.status = run.get("status") or "unknown"
        workflow_run.conclusion = run.get("conclusion")
        workflow_run.html_url = run.get("html_url")
        workflow_run.created_at = parse_github_datetime(run.get("created_at"))
        workflow_run.updated_at = parse_github_datetime(run.get("updated_at"))
        workflow_run.run_started_at = parse_github_datetime(
            run.get("run_started_at")
        )
        workflow_run.fetched_at = datetime.now(timezone.utc)

        synced_count += 1

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to save GitHub workflow runs.",
        )

    return {
        "message": "GitHub workflow runs synchronized successfully",
        "synced_count": synced_count,
    }


@workspace.get("/github/workflow-runs")
def get_github_workflow_runs(db: Session = Depends(get_db)):
    workflow_runs = (
        db.query(models.GitHubWorkflowRun)
        .order_by(models.GitHubWorkflowRun.created_at.desc())
        .all()
    )

    return {
        "total": len(workflow_runs),
        "workflow_runs": [
            {
                "id": run.id,
                "name": run.name,
                "run_number": run.run_number,
                "branch": run.head_branch,
                "event": run.event,
                "status": run.status,
                "conclusion": run.conclusion,
                "url": run.html_url,
                "created_at": run.created_at,
                "updated_at": run.updated_at,
            }
            for run in workflow_runs
        ],
    }


if DEMO_MODE:
    public = APIRouter()
    public.routes.extend(route for route in workspace.routes if route.methods == {"GET"})
    app.include_router(public, prefix="/api")
else:
    app.include_router(workspace, prefix="/api")

if HYBRID_MODE:
    app.mount("/api/owner", create_owner_app(owner_engine, workspace, get_db))
