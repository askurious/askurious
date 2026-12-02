"""Programmzugänge, Stufe 3: tables webhook, oauth_client, oauth_code; columns api_token.client_id, survey.webhooks_on

Revision ID: 0134
Revises: 0133
Create Date: 2026-12-02 12:00:00

Notifications of programs about events of a survey (app/webhooks.py) and programs registered for OAuth 2.1
(app/oauth.py), whose tokens are tokens of the programme access with the program named (api-konzept.md E3, E10).
New tables and a column that may stay empty, which the code before never reads: the deploy rolls.
"""
from alembic import op
import sqlalchemy as sa


revision = '0134'
down_revision = '0133'
branch_labels = None
depends_on = None
# True only when the migration just adds (a table, a column that may stay empty or has a server_default, an index):
# then a deploy restarts the participants' containers one after the other (deploy/docker/restart.sh, CLAUDE.md).
ROLLING = True


def upgrade():
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if 'webhook' in tables:
        # made from the models already: an old schema repair (0014) may have removed its keys, as 0132 says
        known = {tuple(fk['constrained_columns']) for fk in sa.inspect(bind).get_foreign_keys('webhook')}
        with op.batch_alter_table('webhook') as batch_op:
            if ('survey_id',) not in known:
                batch_op.create_foreign_key('webhook_survey_id_fkey', 'survey', ['survey_id'], ['id'], ondelete='CASCADE')
            if ('created_by_id',) not in known:
                batch_op.create_foreign_key('webhook_created_by_id_fkey', 'user', ['created_by_id'], ['id'],
                                            ondelete='SET NULL')
    else:
        op.create_table(
            'webhook',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('survey_id', sa.Integer(), nullable=False),
            sa.Column('created_by_id', sa.Integer(), nullable=True),
            sa.Column('url', sa.String(length=500), nullable=False),
            sa.Column('secret', sa.Text(), nullable=False),
            sa.Column('events', sa.JSON(), nullable=False),
            sa.Column('active', sa.Boolean(), server_default='1', nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('last_at', sa.DateTime(), nullable=True),
            sa.Column('last_status', sa.String(length=80), nullable=True),
            sa.Column('failures', sa.Integer(), server_default='0', nullable=False),
            sa.ForeignKeyConstraint(['survey_id'], ['survey.id'], name=op.f('webhook_survey_id_fkey'), ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['created_by_id'], ['user.id'], name=op.f('webhook_created_by_id_fkey'),
                                    ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id', name=op.f('webhook_pkey')),
        )
        with op.batch_alter_table('webhook', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_webhook_survey_id'), ['survey_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_webhook_created_by_id'), ['created_by_id'], unique=False)
    if 'oauth_client' not in tables:
        op.create_table(
            'oauth_client',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('client_id', sa.String(length=64), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('redirect_uris', sa.JSON(), nullable=False),
            sa.Column('scopes', sa.JSON(), nullable=False),
            sa.Column('created_by_id', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('active', sa.Boolean(), server_default='1', nullable=False),
            sa.PrimaryKeyConstraint('id', name=op.f('oauth_client_pkey')),
            sa.UniqueConstraint('client_id', name=op.f('oauth_client_client_id_key')),
        )
        with op.batch_alter_table('oauth_client', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_oauth_client_created_by_id'), ['created_by_id'], unique=False)
    if 'oauth_code' not in tables:
        op.create_table(
            'oauth_code',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('code_hash', sa.String(length=64), nullable=False),
            sa.Column('client_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('redirect_uri', sa.String(length=500), nullable=False),
            sa.Column('scopes', sa.JSON(), nullable=False),
            sa.Column('surveys', sa.JSON(), nullable=True),
            sa.Column('challenge', sa.String(length=128), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id', name=op.f('oauth_code_pkey')),
            sa.UniqueConstraint('code_hash', name=op.f('oauth_code_code_hash_key')),
        )
        with op.batch_alter_table('oauth_code', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_oauth_code_client_id'), ['client_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_oauth_code_user_id'), ['user_id'], unique=False)
    if 'webhooks_on' not in {c['name'] for c in sa.inspect(bind).get_columns('survey')}:
        # no table copy: survey has triggers (as 0101)
        op.add_column('survey', sa.Column('webhooks_on', sa.Boolean(), server_default='0', nullable=False))
    columns = {c['name'] for c in sa.inspect(bind).get_columns('api_token')}
    if 'client_id' not in columns:
        with op.batch_alter_table('api_token', schema=None) as batch_op:
            batch_op.add_column(sa.Column('client_id', sa.Integer(), nullable=True))
            batch_op.create_index(batch_op.f('ix_api_token_client_id'), ['client_id'], unique=False)


def downgrade():
    with op.batch_alter_table('api_token', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_api_token_client_id'))
        batch_op.drop_column('client_id')
    # SQLite copies the tables for this; the revision triggers name them and go first (app/data_revision.py)
    from app.data_revision import install, uninstall

    uninstall(op.get_bind())
    with op.batch_alter_table('survey') as batch:
        batch.drop_column('webhooks_on')
    install(op.get_bind())
    op.drop_table('oauth_code')
    op.drop_table('oauth_client')
    op.drop_table('webhook')
