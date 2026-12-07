"""Funktionssuche: table find_count (how often an organisation picked a function of the search)

Revision ID: 0142
Revises: 0141
Create Date: 2026-12-07 10:00:00

The function search in the header (app/find.py) counts per organisation which pages, tabs, settings blocks and element
types were picked, to show the most picked first. Only the key and a number: no person, no time. A new table the code
before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0142'
down_revision = '0141'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    if 'find_count' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'find_count',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('org_id', sa.Integer(), nullable=True),
        sa.Column('key', sa.String(length=80), nullable=False),
        sa.Column('n', sa.Integer(), server_default='0', nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('find_count_pkey')),
        sa.UniqueConstraint('org_id', 'key', name='uq_find_count_org_key'),
    )
    with op.batch_alter_table('find_count', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_find_count_org_id'), ['org_id'], unique=False)


def downgrade():
    op.drop_table('find_count')
