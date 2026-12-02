"""MCP clients with OAuth: table oauth_domain; columns oauth_client.metadata_url, oauth_code.resource, api_token.resource

Revision ID: 0136
Revises: 0135
Create Date: 2026-12-02 22:00:00

Programs that name themselves by a client-ID metadata document, let in from the domains the platform's admins list
(app/oauth_clients.py), and the resource a token was asked for (RFC 8707). A new table and columns that may stay
empty, which the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0136'
down_revision = '0135'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()
    if 'oauth_domain' not in tables:
        op.create_table(
            'oauth_domain',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('domain', sa.String(length=253), nullable=False),
            sa.Column('created_by_id', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id', name=op.f('oauth_domain_pkey')),
            sa.UniqueConstraint('domain', name=op.f('oauth_domain_domain_key')),
        )
        with op.batch_alter_table('oauth_domain', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_oauth_domain_created_by_id'), ['created_by_id'], unique=False)
    columns = {c['name'] for c in inspector.get_columns('oauth_client')}
    if 'metadata_url' not in columns:
        with op.batch_alter_table('oauth_client', schema=None) as batch_op:
            batch_op.add_column(sa.Column('metadata_url', sa.String(length=500), nullable=True))
            batch_op.create_index(batch_op.f('ix_oauth_client_metadata_url'), ['metadata_url'], unique=False)
    if 'resource' not in {c['name'] for c in inspector.get_columns('oauth_code')}:
        with op.batch_alter_table('oauth_code', schema=None) as batch_op:
            batch_op.add_column(sa.Column('resource', sa.String(length=500), nullable=True))
    if 'resource' not in {c['name'] for c in inspector.get_columns('api_token')}:
        with op.batch_alter_table('api_token', schema=None) as batch_op:
            batch_op.add_column(sa.Column('resource', sa.String(length=500), nullable=True))


def downgrade():
    with op.batch_alter_table('api_token', schema=None) as batch_op:
        batch_op.drop_column('resource')
    with op.batch_alter_table('oauth_code', schema=None) as batch_op:
        batch_op.drop_column('resource')
    with op.batch_alter_table('oauth_client', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_oauth_client_metadata_url'))
        batch_op.drop_column('metadata_url')
    op.drop_table('oauth_domain')
