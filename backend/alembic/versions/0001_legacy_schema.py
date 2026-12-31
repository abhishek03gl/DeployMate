"""Frozen DeployMate schema revision."""

from alembic import op
import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

revision = '0001_legacy_schema'
down_revision = None
branch_labels = None
depends_on = None

metadata = sa.MetaData()
sa.Table(
    'alerts', metadata,
    sa.Column('id', sa.String(), nullable=False, primary_key=True),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('severity', sa.String(length=30), nullable=False),
    sa.Column('source', sa.String(length=50), nullable=False),
    sa.Column('source_id', sa.String(), nullable=True),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
)

sa.Table(
    'deployments', metadata,
    sa.Column('id', sa.String(), nullable=False, primary_key=True),
    sa.Column('project_name', sa.String(length=150), nullable=False),
    sa.Column('environment', sa.String(length=50), nullable=False),
    sa.Column('version', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
)

sa.Table(
    'github_workflow_runs', metadata,
    sa.Column('id', sa.String(), nullable=False, primary_key=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('run_number', sa.Integer(), nullable=False),
    sa.Column('workflow_id', sa.String(), nullable=True),
    sa.Column('head_branch', sa.String(length=200), nullable=True),
    sa.Column('head_sha', sa.String(length=100), nullable=True),
    sa.Column('event', sa.String(length=100), nullable=True),
    sa.Column('status', sa.String(length=50), nullable=False),
    sa.Column('conclusion', sa.String(length=50), nullable=True),
    sa.Column('html_url', sa.String(length=1000), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('run_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=True),
)

sa.Table(
    'logs', metadata,
    sa.Column('id', sa.String(), nullable=False, primary_key=True),
    sa.Column('application', sa.String(length=100), nullable=False),
    sa.Column('level', sa.String(length=20), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('timestamp', sa.DateTime(timezone=True), nullable=True),
)

sa.Table(
    'monitors', metadata,
    sa.Column('id', sa.String(), nullable=False, primary_key=True),
    sa.Column('name', sa.String(length=150), nullable=False),
    sa.Column('url', sa.String(length=1000), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('response_time_ms', sa.Float(), nullable=True),
    sa.Column('status_code', sa.Integer(), nullable=True),
    sa.Column('last_checked', sa.DateTime(timezone=True), nullable=True),
    sa.Column('history', sa.JSON(), nullable=False),
)

sa.Table(
    'deployment_analyses', metadata,
    sa.Column('id', sa.String(), nullable=False, primary_key=True),
    sa.Column('deployment_id', sa.String(), sa.ForeignKey('deployments.id', ondelete=None), nullable=False),
    sa.Column('failure_reason', sa.Text(), nullable=False),
    sa.Column('root_cause', sa.Text(), nullable=False),
    sa.Column('severity', sa.String(length=30), nullable=False),
    sa.Column('recommendation', sa.Text(), nullable=False),
    sa.Column('analysis_type', sa.String(length=50), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Index('ix_deployment_analyses_deployment_id', 'deployment_id'),
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    legacy = set(metadata.tables)
    if not existing.intersection(legacy):
        metadata.create_all(bind, checkfirst=False)
        return
    if not legacy.issubset(existing):
        raise RuntimeError("The legacy schema is incomplete. No baseline was recorded.")

    def include_object(obj, name, kind, reflected, compare_to):
        return name in legacy if kind == "table" else True

    context = MigrationContext.configure(bind, opts={
        "include_object": include_object,
        "compare_type": True,
        "compare_server_default": True,
    })
    if compare_metadata(context, metadata):
        raise RuntimeError("The existing schema does not match the DeployMate baseline.")
    for table in metadata.sorted_tables:
        actual = inspector.get_pk_constraint(table.name)["constrained_columns"]
        if actual != [column.name for column in table.primary_key]:
            raise RuntimeError("A legacy table has an unexpected primary key.")


def downgrade():
    raise RuntimeError("Destructive downgrades are disabled.")
