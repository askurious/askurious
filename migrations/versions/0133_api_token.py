"""Programmzugänge: table api_token, column organisation.api_off

Revision ID: 0133
Revises: 0132
Create Date: 2026-12-02 09:00:00

The personal tokens of the public interface /api/v1 (app/api_tokens.py, app/api/; api-konzept.md E3 to E5), which
replace the read tokens (data_token) and the agent tokens (agent_token); those stay until they expire and their
tables go in a later deploy. And the switch with which an organisation's admins turn the tokens of their accounts off.
A new table and a column with a server_default, which the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0133'
down_revision = '0132'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if 'api_token' not in tables:
        op.create_table(
            'api_token',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('token_hash', sa.String(length=64), nullable=False),
            sa.Column('scopes', sa.JSON(), nullable=False),
            sa.Column('surveys', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('last_used_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id', name=op.f('api_token_pkey')),
            sa.UniqueConstraint('token_hash', name=op.f('api_token_token_hash_key')),
        )
        with op.batch_alter_table('api_token', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_api_token_user_id'), ['user_id'], unique=False)
    columns = {c['name'] for c in sa.inspect(bind).get_columns('organisation')}
    if 'api_off' not in columns:
        with op.batch_alter_table('organisation', schema=None) as batch_op:
            batch_op.add_column(sa.Column('api_off', sa.Boolean(), server_default='0', nullable=False))


def downgrade():
    with op.batch_alter_table('organisation', schema=None) as batch_op:
        batch_op.drop_column('api_off')
    op.drop_table('api_token')
