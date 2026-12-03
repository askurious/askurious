"""Alte Tokens: Tabellen data_token und agent_token löschen

Revision ID: 0139
Revises: 0138
Create Date: 2026-12-03 04:10:00

The read tokens of the data access (data_token, 0031) and the tokens of the AI agent interface (agent_token, 0065,
images 0112) are replaced by the tokens of the programme access (api_token, 0133); every old token was revoked on
2026-12-02. The code of 0138 no longer maps either table, so they go now, in a deploy of their own after that code
runs everywhere (DROPS_UNUSED_SINCE). downgrade brings both tables back empty, as 0031, 0065 and 0112 made them.
"""
from alembic import op
import sqlalchemy as sa


revision = '0139'
down_revision = '0138'
branch_labels = None
depends_on = None
ROLLING = False
DROPS_UNUSED_SINCE = "0138"
DROPS = ("data_token", "agent_token")


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if 'data_token' in tables:
        op.drop_table('data_token')
    if 'agent_token' in tables:
        op.drop_table('agent_token')


def downgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if 'data_token' not in tables:
        op.create_table(
            'data_token',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('survey_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('token_hash', sa.String(length=64), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('last_used_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id', name=op.f('data_token_pkey')),
            sa.UniqueConstraint('token_hash', name=op.f('data_token_token_hash_key')),
        )
        op.create_index('ix_data_token_survey_id', 'data_token', ['survey_id'])
        op.create_index('ix_data_token_user_id', 'data_token', ['user_id'])
    if 'agent_token' not in tables:
        op.create_table(
            'agent_token',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('token_hash', sa.String(length=64), nullable=False),
            sa.Column('scope', sa.String(length=10), nullable=False),
            sa.Column('images', sa.Boolean(), nullable=False, server_default='0'),
            sa.Column('surveys', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('last_used_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id', name=op.f('agent_token_pkey')),
            sa.UniqueConstraint('token_hash', name=op.f('agent_token_token_hash_key')),
        )
        op.create_index('ix_agent_token_user_id', 'agent_token', ['user_id'])
