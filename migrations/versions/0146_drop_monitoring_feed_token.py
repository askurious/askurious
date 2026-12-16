"""Monitoring feed: delete the token of the feed with the token in the address

Revision ID: 0146
Revises: 0145
Create Date: 2026-12-16 14:00:00

The feed /api/monitoring/<token>, its picture and its block under Administration > Server are gone (Ralf 2026-12-16:
the monitoring goes through the personal tokens, /api/v1/monitoring). Its token stays locked in site_setting under the
key "monitoring_feed_token"; this deletes that one row. The code before reads a missing row as "no token yet" (the feed
answers 404, the block offers to make one), and the participants' side never reads it: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0146'
down_revision = '0145'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    site_setting = sa.table('site_setting', sa.column('key', sa.String))
    op.execute(site_setting.delete().where(site_setting.c.key == 'monitoring_feed_token'))


def downgrade():
    pass  # the token is not made again: the feed it opened is gone
