"""Dashboard links of a group of links per person: column board_share.link_group

Revision ID: 0148
Revises: 0147
Create Date: 2026-12-17 17:00:00

A dashboard link may count the participations through all links of one group of the links per person (concept
"Teilnahmelinks und Gruppen über MCP", E8, Ralf 2026-12-17). A column with a server_default, which the code before
never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0148'
down_revision = '0147'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('board_share')}
    if 'link_group' not in columns:
        with op.batch_alter_table('board_share', schema=None) as batch_op:
            batch_op.add_column(sa.Column('link_group', sa.String(length=20), server_default='', nullable=False))


def downgrade():
    with op.batch_alter_table('board_share', schema=None) as batch_op:
        batch_op.drop_column('link_group')
