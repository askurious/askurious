"""Schnittstelle: table idempotency_key (the first answer of a writing call with an Idempotency-Key, a day)

Revision ID: 0143
Revises: 0142
Create Date: 2026-12-12 21:00:00

A writing call of /api/v1 or MCP may name an Idempotency-Key (app/idempotency.py, API concept E4): the same key from
the same token within a day gives the stored first answer instead of making the change again. Only the token's id, two
digests, the status and the answer. A new table the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0143'
down_revision = '0142'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    if 'idempotency_key' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'idempotency_key',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('token', sa.String(length=40), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False),
        sa.Column('request_hash', sa.String(length=64), nullable=False),
        sa.Column('status', sa.Integer(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('idempotency_key_pkey')),
        sa.UniqueConstraint('token', 'key_hash', name='uq_idempotency_key_token_key'),
    )
    with op.batch_alter_table('idempotency_key', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_idempotency_key_created_at'), ['created_at'], unique=False)


def downgrade():
    op.drop_table('idempotency_key')
