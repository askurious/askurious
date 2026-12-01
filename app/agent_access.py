"""Personal tokens of the AI agent interface (experimental "agent"; concept KI-Agenten-Schnittstelle 2026-10-15,
decisions 1b and 2b), made and revoked on the page "Konto"; the endpoint itself is app/mcp.py, the tools app/agent_tools.py.

Modelled on the read tokens of app/data_access.py: the token goes in the header "Authorization: Bearer askat_…", never
in the address (a request that carries one there is refused); only its hash is stored (models.once_hash), and it is
shown once, right after it was made. It works for DAYS days, while the feature is on for its person, their account is
not blocked and may sign in, and they accepted the current terms of use; the role in each survey is checked at every
call (agent_tools._survey), so losing a role stops the token there at once. Its scope is "read" (reading the
questionnaires), "edit" (reading, and changing drafts) or "create" (also making new drafts, which needs the right to
create surveys and a token not limited to a list); it may be limited to a list of surveys. A token can be
revoked at any time; changing the password or "Überall abmelden" revokes all of them (app/account_access.py), and the
rows go with the account.

Making a token needs a recent sign-in (accounts.need_fresh) and the tick on the hint that the questionnaires' contents
go to the AI service the agent uses. Askurious sends nothing to a model on its own; the one exception is the tool
generate_image, which sends an image prompt to the platform's image model as the button in the editor does, and only
with a token whose tick "Bilder erzeugen" (images) was set when it was made. Making,
revoking and every call are in the access log ("Agenten-Zugriff"). Calls per token are limited (limits.allow_agent),
wrong tokens per sender like the read tokens (limits.allow_token_try)."""
from datetime import timedelta

from flask import current_app, url_for

from app import experimental
from app.extensions import db, json_missing
from app.models import AgentToken, EditMark, Survey, once_hash, utcnow

PREFIX = "askat_"       # tells a token apart in a configuration or a secret scanner
DAYS = 90               # a token expires after this many days (concept: 90 days)
PER_PERSON = 10         # valid tokens of one person
KEEP_EXPIRED_DAYS = 30  # an expired token stays listed (as expired) this long, then it goes
QUERY_NAMES = ("token", "access_token", "api_key", "key", "bearer", "auth")  # never accepted in the address
FEATURE = "agent"


def hashed(token):
    return once_hash(token or "")


def owner_may(owner):
    """May the person of a token still use it: the feature on for them, an account that is not blocked and may sign
    in (as auth.load_user asks for a sign-in), and the current terms of use accepted."""
    from app import accounts, auth, terms

    if owner is None or accounts.is_blocked(owner):
        return False
    if not current_app.config["DEV_LOGIN"] and not auth.may_sign_in(owner.orcid):
        return False
    if owner.terms_version != terms.version():
        return False
    return experimental.enabled(FEATURE, user=owner)


def sweep():
    """Tokens expired more than KEEP_EXPIRED_DAYS ago go (before every listing and with the housekeeping)."""
    gone = db.session.execute(db.delete(AgentToken).where(
        AgentToken.expires_at < utcnow() - timedelta(days=KEEP_EXPIRED_DAYS))).rowcount
    if gone:
        db.session.commit()  # commit: job


def listing(user):
    """The person's tokens for the page "Konto", newest first: {"row", "state": "active" | "expired", "surveys":
    [titles] or None}."""
    sweep()
    rows = list(db.session.scalars(db.select(AgentToken).where(AgentToken.user_id == user.id)
                                   .order_by(AgentToken.created_at.desc())))
    ids = {i for r in rows for i in (r.surveys or [])}
    titles = {i: t for i, t in db.session.execute(db.select(Survey.id, Survey.title).where(Survey.id.in_(ids)))}
    now = utcnow()
    return [{"row": r, "state": "expired" if r.expires_at < now else "active",
             "surveys": None if r.surveys is None else [titles.get(i, f"#{i}") for i in r.surveys]} for r in rows]


def choosable(user):
    """The surveys a token can be limited to: the person's own and their groups', newest first, without live polls."""
    from app import access

    return list(db.session.scalars(db.select(Survey).where(Survey.id.in_(access.survey_ids(user)),
                                                           json_missing(Survey.live)).order_by(Survey.id.desc())))


def endpoint_url():
    from app import brand

    return brand.public_base() + url_for("mcp.endpoint")


def setup_command(token):
    """The line that adds the server to Claude Code (README, section "Agenten-Schnittstelle (MCP)")."""
    return f'claude mcp add --transport http askurious {endpoint_url()} --header "Authorization: Bearer {token}"'


def forget(row):
    """Remove a token and its marks in the editors (edit_guard.agent_seen). Part of the caller's transaction."""
    from app.edit_guard import AGENT_KEY

    db.session.execute(db.delete(EditMark).where(EditMark.key == f"{AGENT_KEY}{row.id}"))
    db.session.delete(row)


def names(token_ids):
    """{token id: name} for the editor's presence and banner."""
    if not token_ids:
        return {}
    return {i: n for i, n in db.session.execute(db.select(AgentToken.id, AgentToken.name)
                                                .where(AgentToken.id.in_(token_ids)))}
