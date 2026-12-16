"""Organisations: column organisation.factor_required

Revision ID: 0147
Revises: 0146
Create Date: 2026-12-16 21:30:00

The organisation's admins ask every account at home there for a second factor (app/twofactor.py org_requires, Ralf
2026-12-16; off by default). A column with a server_default, which the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0147'
down_revision = '0146'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('organisation')}
    if 'factor_required' not in columns:
        with op.batch_alter_table('organisation', schema=None) as batch_op:
            batch_op.add_column(sa.Column('factor_required', sa.Boolean(), server_default='0', nullable=False))


def downgrade():
    with op.batch_alter_table('organisation', schema=None) as batch_op:
        batch_op.drop_column('factor_required')
