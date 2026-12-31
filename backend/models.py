
from sqlalchemy import (
    Column,
    String,
    Integer,
    Float,
    Text,
    DateTime,
    JSON,
    ForeignKey,
    Boolean,
    CheckConstraint,
    LargeBinary,
)
from datetime import datetime, timezone
from uuid import uuid4

from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(100), nullable=False)
    email = Column(String(320), nullable=False, unique=True)
    password_hash = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    active = Column(Boolean, nullable=False)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    digest = Column(LargeBinary(32), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    csrf_token = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True))


class AuthInvitation(Base):
    __tablename__ = "auth_invitations"

    digest = Column(LargeBinary(32), primary_key=True)
    email = Column(String(320), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    consumed_at = Column(DateTime(timezone=True))


class DashboardOwner(Base):
    __tablename__ = "dashboard_owner"
    __table_args__ = (CheckConstraint("slot = 1", name="ck_dashboard_owner_single_slot"),)

    slot = Column(Integer, primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, unique=True)


class AuthRateLimit(Base):
    __tablename__ = "auth_rate_limits"

    key = Column(String(100), primary_key=True)
    count = Column(Integer, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


class Deployment(Base):
    __tablename__ = "deployments"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    project_name = Column(String(150), nullable=False)
    environment = Column(String(50), nullable=False)
    version = Column(String(30), nullable=False)
    status = Column(String(30), nullable=False, default="Queued")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class Monitor(Base):
    __tablename__ = "monitors"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    name = Column(String(150), nullable=False)
    url = Column(String(1000), nullable=False)
    status = Column(String(30), nullable=False, default="Not Checked")
    response_time_ms = Column(Float, nullable=True)
    status_code = Column(Integer, nullable=True)
    last_checked = Column(DateTime(timezone=True), nullable=True)
    history = Column(JSON, nullable=False, default=list)


class Log(Base):
    __tablename__ = "logs"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    application = Column(String(100), nullable=False)
    level = Column(String(20), nullable=False)
    message = Column(Text, nullable=False)
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    severity = Column(String(30), nullable=False)
    source = Column(String(50), nullable=False)
    source_id = Column(String, nullable=True)
    status = Column(String(30), nullable=False, default="Active")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class GitHubWorkflowRun(Base):
    __tablename__ = "github_workflow_runs"

    id = Column(String, primary_key=True)
    name = Column(String(200), nullable=False)
    run_number = Column(Integer, nullable=False)
    workflow_id = Column(String, nullable=True)
    head_branch = Column(String(200), nullable=True)
    head_sha = Column(String(100), nullable=True)
    event = Column(String(100), nullable=True)
    status = Column(String(50), nullable=False)
    conclusion = Column(String(50), nullable=True)
    html_url = Column(String(1000), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=True)
    run_started_at = Column(DateTime(timezone=True), nullable=True)
    fetched_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )


# ==========================================
# STAGE 10 - DEPLOYMENT FAILURE ANALYSIS
# ==========================================

class DeploymentAnalysis(Base):
    __tablename__ = "deployment_analyses"

    id = Column(String, primary_key=True, default=lambda: str(uuid4()))

    deployment_id = Column(
        String,
        ForeignKey("deployments.id"),
        nullable=False,
        index=True
    )

    failure_reason = Column(Text, nullable=False)
    root_cause = Column(Text, nullable=False)
    severity = Column(String(30), nullable=False)
    recommendation = Column(Text, nullable=False)
    analysis_type = Column(String(50), nullable=False, default="Rule-Based")

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
