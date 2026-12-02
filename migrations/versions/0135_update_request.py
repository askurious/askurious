"""Aktualisierung aus der Administration: tables update_request and update_run

Revision ID: 0135
Revises: 0132
Create Date: 2026-12-02 10:00:00

Administration > Server, section "Aktualisierung" (Ralf 2026-12-02): a platform admin leaves a request (check a
release, bring it in) for the service on the Docker server (deploy/docker/update_service.py), which writes the
protocol of each update into update_run. Two new tables only, which the code before never reads or writes: the
deploy rolls. Revisions 0133 and 0134 are kept free for the API being built on another branch; once they are on main,
this one names it as its predecessor.
"""
from alembic import op
import sqlalchemy as sa


revision = '0135'
down_revision = '0132'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    tables = sa.inspect(op.get_bind()).get_table_names()
    if 'update_request' not in tables:
        op.create_table(
            'update_request',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('kind', sa.String(length=10), nullable=False),
            sa.Column('version', sa.String(length=20), nullable=True),
            sa.Column('backup', sa.Boolean(), server_default='1', nullable=False),
            sa.Column('timing', sa.String(length=10), server_default='now', nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('state', sa.String(length=10), server_default='open', nullable=False),
            sa.Column('taken_at', sa.DateTime(), nullable=True),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('update_request_user_id_fkey'),
                                    ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id', name=op.f('update_request_pkey')),
        )
        with op.batch_alter_table('update_request', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_update_request_user_id'), ['user_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_update_request_state'), ['state'], unique=False)
    if 'update_run' not in tables:
        op.create_table(
            'update_run',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('request_id', sa.Integer(), nullable=True),
            sa.Column('user_id', sa.Integer(), nullable=True),
            sa.Column('started_at', sa.DateTime(), nullable=False),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.Column('from_version', sa.String(length=40), server_default='', nullable=False),
            sa.Column('to_version', sa.String(length=40), server_default='', nullable=False),
            sa.Column('backup', sa.Boolean(), server_default='0', nullable=False),
            sa.Column('result', sa.String(length=20), server_default='', nullable=False),
            sa.Column('seconds', sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(['request_id'], ['update_request.id'], name=op.f('update_run_request_id_fkey'),
                                    ondelete='SET NULL'),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('update_run_user_id_fkey'),
                                    ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id', name=op.f('update_run_pkey')),
        )
        with op.batch_alter_table('update_run', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_update_run_request_id'), ['request_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_update_run_user_id'), ['user_id'], unique=False)


def downgrade():
    op.drop_table('update_run')
    op.drop_table('update_request')
