"""Nutzung der KI-Werkzeuge: table tool_use

Revision ID: 0140
Revises: 0139
Create Date: 2026-12-03 16:30:00

Administration > KI-Nutzung shows how often the tools of the AI agent interface were called, refused or failed, per
tool and day (MCP round 2, E8): numbers only, no account, no token, no survey, no content (app/tool_usage.py). A new
table only, without foreign keys: it only adds, so the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0140'
down_revision = '0139'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    if 'tool_use' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'tool_use',
        sa.Column('day', sa.String(length=10), nullable=False),
        sa.Column('tool', sa.String(length=60), nullable=False),
        sa.Column('calls', sa.Integer(), nullable=False),
        sa.Column('refused', sa.Integer(), nullable=False),
        sa.Column('failed', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('day', 'tool', name=op.f('tool_use_pkey')),
    )


def downgrade():
    op.drop_table('tool_use')
