"""Organisations: table org_join_use (invitations to join that were taken)

Revision ID: 0144
Revises: 0143
Create Date: 2026-12-13 15:30:00

An invitation to join an organisation (/org/join/<token>, app/org_admin.py) holds once: a digest of the link and the
time it was taken, nothing about the person. A new table the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0144'
down_revision = '0143'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    if 'org_join_use' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'org_join_use',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('org_join_use_pkey')),
        sa.UniqueConstraint('token_hash', name=op.f('org_join_use_token_hash_key')),
    )
    with op.batch_alter_table('org_join_use', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_org_join_use_used_at'), ['used_at'], unique=False)


def downgrade():
    op.drop_table('org_join_use')
