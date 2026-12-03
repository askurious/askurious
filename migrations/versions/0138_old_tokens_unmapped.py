"""Alte Tokens: die Tabellen data_token und agent_token werden nicht mehr gelesen

Revision ID: 0138
Revises: 0137
Create Date: 2026-12-03 04:00:00

Changes nothing in the database. It marks the code that no longer maps the tables data_token and agent_token: the
read tokens of the data access and the tokens of the AI agent interface, replaced by the tokens of the programme
access (api_token, 0133; DataToken left the models in #445, AgentToken in #460, after 0137 had come). 0139 drops both
tables once this code runs everywhere (DROPS_UNUSED_SINCE = "0138").
"""


revision = '0138'
down_revision = '0137'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    pass


def downgrade():
    pass
