"""Herkunft der Einträge in den Warteschlangen: column origin of background_job, mail_outbox, participant_cleanup

Revision ID: 0141
Revises: 0140
Create Date: 2026-12-06 16:00:00

Each queue row notes the database role that wrote it: the column takes CURRENT_USER by itself, and the roles of the
participants' and the interviewers' containers may write every column but this one (app/participant_grants.py,
app/interviewer_grants.py). The containers that carry the rows out (jobs, housekeeping) then do for those roles only
what those roles leave there (app/queue_origin.py). Rows from before stay empty: written by the researchers' side or
before any role of its own, as before. A column that may stay empty: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0141'
down_revision = '0140'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True

TABLES = ('background_job', 'mail_outbox', 'participant_cleanup')


def upgrade():
    bind = op.get_bind()
    for table in TABLES:
        if 'origin' in {c['name'] for c in sa.inspect(bind).get_columns(table)}:
            continue
        # the rows there stay empty; the default only for the rows to come (PostgreSQL would fill old rows with it)
        op.add_column(table, sa.Column('origin', sa.String(length=63), nullable=True))
    from app.queue_origin import install

    install(bind)


def downgrade():
    for table in TABLES:
        op.drop_column(table, 'origin')
