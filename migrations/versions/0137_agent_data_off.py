"""Coding help through MCP: column organisation.agent_data_off

Revision ID: 0137
Revises: 0136
Create Date: 2026-12-02 23:30:00

The organisation's admins switch the scope agent:data off for the accounts at home there (app/api_tokens.py; MCP
concept E9). A column with a server_default, which the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0137'
down_revision = '0136'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('organisation')}
    if 'agent_data_off' not in columns:
        with op.batch_alter_table('organisation', schema=None) as batch_op:
            batch_op.add_column(sa.Column('agent_data_off', sa.Boolean(), server_default='0', nullable=False))


def downgrade():
    with op.batch_alter_table('organisation', schema=None) as batch_op:
        batch_op.drop_column('agent_data_off')
