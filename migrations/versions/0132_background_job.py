"""Hintergrundarbeiten: table background_job

Revision ID: 0132
Revises: 0131
Create Date: 2026-11-30 12:30:00

Work a page leaves for the container "jobs" (app/background_jobs.py; architecture review 2026-11-29, E7): a message
to Slack, an automatic upload to Coscine. Before, each ran in a thread of the web process and was lost when that
process ended. A new table only, which the code before never reads or writes: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0132'
down_revision = '0131'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True

OPEN = sa.text("state IN ('waiting', 'running') AND survey_id IS NOT NULL")


def upgrade():
    bind = op.get_bind()
    if 'background_job' in sa.inspect(bind).get_table_names():
        # made from the models already: an old schema repair (0014) may have removed its keys, as 0079 and 0131 say
        known = {tuple(fk['constrained_columns']) for fk in sa.inspect(bind).get_foreign_keys('background_job')}
        with op.batch_alter_table('background_job') as batch_op:
            if ('survey_id',) not in known:
                batch_op.create_foreign_key('background_job_survey_id_fkey', 'survey', ['survey_id'], ['id'],
                                            ondelete='CASCADE')
            if ('user_id',) not in known:
                batch_op.create_foreign_key('background_job_user_id_fkey', 'user', ['user_id'], ['id'],
                                            ondelete='SET NULL')
        return
    op.create_table(
        'background_job',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        sa.Column('survey_id', sa.Integer(), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('ref', sa.String(length=120), server_default='', nullable=False),
        sa.Column('payload', sa.JSON(), nullable=True),
        sa.Column('state', sa.String(length=10), server_default='waiting', nullable=False),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('error', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('run_after', sa.DateTime(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('beat_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['survey_id'], ['survey.id'], name=op.f('background_job_survey_id_fkey'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('background_job_user_id_fkey'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('background_job_pkey')),
    )
    with op.batch_alter_table('background_job', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_background_job_survey_id'), ['survey_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_background_job_user_id'), ['user_id'], unique=False)
        batch_op.create_index('ix_background_job_state', ['state', 'run_after'], unique=False)
        batch_op.create_index('uq_background_job_open', ['kind', 'survey_id', 'ref'], unique=True,
                              sqlite_where=OPEN, postgresql_where=OPEN)


def downgrade():
    op.drop_table('background_job')
