"""Frozen DeployMate schema revision."""

from alembic import op
import sqlalchemy as sa

revision = '0002_auth'
down_revision = '0001_legacy_schema'
branch_labels = None
depends_on = None

metadata = sa.MetaData()
sa.Table(
    'auth_invitations', metadata,
    sa.Column('digest', sa.LargeBinary(length=32), nullable=False, primary_key=True),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
)

sa.Table(
    'auth_rate_limits', metadata,
    sa.Column('key', sa.String(length=100), nullable=False, primary_key=True),
    sa.Column('count', sa.Integer(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Index('ix_auth_rate_limits_expires_at', 'expires_at'),
)

sa.Table(
    'users', metadata,
    sa.Column('id', sa.String(length=36), nullable=False, primary_key=True),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False, unique=True),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
)

sa.Table(
    'auth_sessions', metadata,
    sa.Column('digest', sa.LargeBinary(length=32), nullable=False, primary_key=True),
    sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
    sa.Column('csrf_token', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Index('ix_auth_sessions_expires_at', 'expires_at'),
    sa.Index('ix_auth_sessions_user_id', 'user_id'),
)

sa.Table(
    'dashboard_owner', metadata,
    sa.Column('slot', sa.Integer(), nullable=False, primary_key=True),
    sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete=None), nullable=False, unique=True),
    sa.CheckConstraint('slot = 1', name='ck_dashboard_owner_single_slot'),
)


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    raise RuntimeError("Destructive downgrades are disabled.")
