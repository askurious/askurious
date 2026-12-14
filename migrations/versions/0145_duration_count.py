"""Geschätzte Dauer: table duration_count (page times counted without a participation)

Revision ID: 0145
Revises: 0144
Create Date: 2026-12-14 23:30:00

Calibration of the estimated duration (E4, app/duration_count.py): per survey, kind of element, coarse device and
class of the factor actual ÷ estimated, how many pages. A new table the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0145'
down_revision = '0144'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    if 'duration_count' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'duration_count',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('survey_id', sa.Integer(), nullable=False),
        sa.Column('item_type', sa.String(length=40), nullable=False),
        sa.Column('device', sa.String(length=10), nullable=False),
        sa.Column('bucket', sa.Integer(), nullable=False),
        sa.Column('n', sa.Integer(), server_default='0', nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('duration_count_pkey')),
        sa.UniqueConstraint('survey_id', 'item_type', 'device', 'bucket',
                            name=op.f('duration_count_survey_id_item_type_device_bucket_key')),
    )
    with op.batch_alter_table('duration_count', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_duration_count_survey_id'), ['survey_id'], unique=False)


def downgrade():
    op.drop_table('duration_count')
