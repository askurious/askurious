"""Program access ("Programmzugänge"): personal tokens for the public interface /api/v1 (app/api/) and for the MCP
endpoint (app/mcp.py); concept api-konzept.md, E3 to E5 and E12 to E14 (Ralf, 2026-12-02: open to everyone at once,
not experimental).

One kind of token, "askpt_…", with scopes, replaced the read tokens "askdt_…" of one survey (gone since 2026-12-02,
their table goes in the next deploy) and the agent tokens "askat_…" (gone as well, app/mcp.py refuses them); new ones
are made only here (page "Konto › Verbindungen", block "Programmzugänge").

A token belongs to one person and reads what that person may read, never more: each scope needs a role in the survey
(SCOPES; "data:read" and "audio:read" from "Bearbeiten" on, like the download buttons), checked at every request, so
losing a role stops the token for that survey at once. It may be limited to a list of surveys. The token goes in the
header "Authorization: Bearer …", never in the address (a request that carries one there is refused); only its hash
is stored (models.once_hash) and it is shown once. It works for DEFAULT_DAYS days (at most MAX_DAYS), while its person
is not blocked (an account whose period ended counts as blocked), may sign in, accepted the current terms of use and
the admins of their organisation did not switch the program access off (Organisation.api_off). Revoking, changing
the password, "Überall abmelden" (app/account_access.py) and deleting the account remove it.

Making one needs a recent sign-in (accounts_web.need_fresh) and the tick that data leave the platform through it and
the person is responsible for the program that uses it. Making, revoking and every request are in the access log
("Programmzugang"), with the token's name, the scope and the survey."""
import secrets
from datetime import timedelta

from flask import current_app

from app import orgs
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import ApiToken, EditMark, OAuthClient, Survey, SurveyMember, User, once_hash, utcnow

PREFIX = "askpt_"       # tells a token apart in a script, a configuration or a secret scanner
DEFAULT_DAYS = 90
MAX_DAYS = 365
PER_PERSON = 20         # valid tokens of one person
KEEP_EXPIRED_DAYS = 30  # an expired token stays listed (as expired) this long, then it goes
QUERY_NAMES = ("token", "access_token", "api_key", "key", "bearer", "auth")  # never accepted in the address
AGENT_KEY = "p"         # the agent's id of such a token in the editor's marks and undo steps ("p12"; app/edit_guard.py)

# scope: the role it needs in a survey (None: no survey), and its name on the page
SCOPES = {
    "surveys:read": "viewer",
    "data:read": "editor",
    "interviews:read": "editor",
    "audio:read": "editor",
    "drafts:write": "editor",
    "agent:read": "viewer",
    "agent:edit": "editor",
    "agent:create": "editor",
    "agent:images": "editor",
    "agent:data": "editor",
    "monitoring:read": None,
}
AGENT_SCOPES = ("agent:read", "agent:edit", "agent:create", "agent:images", "agent:data")
# the use of the platform or of one organisation as counts (/api/v1/monitoring, app/monitoring_feed.py), for a desk
# display or a script: only site admins (the whole platform) and admins of an organisation (their organisation) may
# choose it, only in a token of their own (never through OAuth, OWN_ONLY), and a request with it is answered only while
# the person still is such an admin (Ralf, 2026-12-05)
MONITORING_SCOPE = "monitoring:read"
OWN_ONLY = (MONITORING_SCOPE,)
DATA_SCOPE = "agent:data"  # answer texts and transcripts for coding (MCP concept E9): a tick of its own, off per organisation
# the scopes some tool of the MCP endpoint needs (tests/platform/test_mcp_registry.py keeps it equal to agent_tools):
# what /mcp describes as its scopes (RFC 9728); an MCP client asks for them when nothing else says which (probe
# 2026-12-03: it asked for every scope, interviews and audio included)
MCP_SCOPES = ("surveys:read", "data:read", "drafts:write", *AGENT_SCOPES)
# what a 401 of /mcp suggests to ask for (WWW-Authenticate scope, which MCP clients take first): every tool except the
# answer texts for coding, which a program asks for by name
MCP_ASKED = tuple(s for s in MCP_SCOPES if s != DATA_SCOPE)


def scope_label(scope):
    return {
        "surveys:read": de_en("Befragungen lesen", "read surveys"),
        "data:read": de_en("Daten lesen", "read data"),
        "interviews:read": de_en("Interviews lesen", "read interviews"),
        "audio:read": de_en("Tonaufnahmen lesen", "read audio recordings"),
        "drafts:write": de_en("Entwürfe schreiben", "write drafts"),
        "agent:read": de_en("KI-Agent: lesen", "AI agent: read"),
        "agent:edit": de_en("KI-Agent: Entwürfe bearbeiten", "AI agent: edit drafts"),
        "agent:create": de_en("KI-Agent: Entwürfe anlegen", "AI agent: create drafts"),
        "agent:images": de_en("KI-Agent: Bilder erzeugen", "AI agent: generate images"),
        "agent:data": de_en("KI-Agent: Antworttexte und Transkripte kodieren", "AI agent: code answer texts and "
                            "transcripts"),
        "monitoring:read": de_en("Monitoring lesen", "read monitoring"),
    }.get(scope, scope)


def scope_hint(scope):
    return {
        "surveys:read": de_en("Liste, Fragebogen, Codebuch, Feldstand, Teilnahmelink; mit der Agenten-Schnittstelle auch "
                              "über MCP", "list, questionnaire, codebook, fieldwork counts, participation link; with the "
                              "agent interface also through MCP"),
        "data:read": de_en("Datensatz und Ergebnisse; ab Rolle „Bearbeiten“", "data set and results; from the role "
                           "“Edit” on"),
        "interviews:read": de_en("Interviews, Transkripte, Kodierungen; ab Rolle „Bearbeiten“", "interviews, transcripts, "
                                 "codings; from the role “Edit” on"),
        "audio:read": de_en("Tonaufnahmen von Interviews; ab Rolle „Bearbeiten“", "audio recordings of interviews; from "
                            "the role “Edit” on"),
        "drafts:write": de_en("Befragungsdateien einlesen, Übersetzungen von Entwürfen, Transkripte und Aufnahmen hochladen; "
                              "ab Rolle „Bearbeiten“", "read in survey files, translations of drafts, upload transcripts "
                              "and recordings; from the role “Edit” on"),
        "agent:read": de_en("Fragebögen und Angaben des Editors über MCP lesen", "read questionnaires and what the "
                            "editor shows through MCP"),
        "agent:edit": de_en("Entwürfe über MCP ändern", "change drafts through MCP"),
        "agent:create": de_en("neue Entwürfe über MCP; nur ohne Beschränkung auf Befragungen", "new drafts through MCP; "
                              "only without a limit to surveys"),
        "agent:images": de_en("der Bild-Prompt geht an das Bildmodell der Plattform", "the image prompt goes to the "
                              "platform’s image model"),
        "agent:data": de_en("offene Antworten und geprüfte Transkripte, geschwärzt, gehen an den KI-Anbieter des Agenten, "
                            "oft außerhalb der EU; nur wo die Teilnehmenden darüber informiert sind; ab Rolle "
                            "„Bearbeiten“", "open answers and checked transcripts, masked, go to the agent’s AI "
                            "provider, often outside the EU; only where the participants were told; from the role "
                            "“Edit” on"),
        "monitoring:read": de_en("Nutzung als Zählungen und Zustand der Dienste, etwa für ein Tischdisplay: der ganzen "
                                 "Plattform für ihre Admins, einer Organisation für deren Admins", "use as counts and "
                                 "the state of the services, for instance for a desk display: of the whole platform "
                                 "for its admins, of an organisation for its admins"),
    }.get(scope, "")


def hashed(token):
    return once_hash(token or "")


def data_feature(user):
    """The coding help with answer texts and transcripts (agent:data, MCP concept E9) stays behind the experimental
    feature "agent"; the agent interface itself is open to everyone since 2026-12-02 (E14)."""
    from app import experimental

    return experimental.enabled("agent", user=user)


def offered(user, oauth=False):
    """The scopes this person may give a new token: agent:data only with the feature "agent" and while the person's
    organisation has not switched it off; monitoring:read only to admins of the platform or of an organisation, and
    never to a program through OAuth."""
    return [s for s in SCOPES if (s != DATA_SCOPE or (data_feature(user) and not org_data_off(user)))
            and (s not in OWN_ONLY or (not oauth and monitors(user)))]


def monitors(user):
    """Whether the person may read the monitoring (monitoring:read): a site admin, or an admin of an organisation."""
    return orgs.site_admin(user) or bool(orgs.administered(user))


def org_data_off(user):
    """The admins of the person's home organisation switched agent:data off."""
    from app import orgs
    from app.models import Organisation

    org_id = orgs.home_id(user)
    return bool(org_id and db.session.scalar(db.select(Organisation.agent_data_off).where(Organisation.id == org_id)))


def org_off(user):
    """The admins of the person's home organisation switched the program access off."""
    from app import orgs
    from app.models import Organisation

    org_id = orgs.home_id(user)
    return bool(org_id and db.session.scalar(db.select(Organisation.api_off).where(Organisation.id == org_id)))


def owner_refusal(owner):
    """None while the person of a token may still use it, else why not (a text for the error)."""
    from app import accounts, auth, terms

    if owner is None or accounts.is_blocked(owner):
        return de_en("Das Konto dieses Tokens ist gesperrt oder gelöscht.", "The account of this token is blocked or deleted.")
    if not current_app.config["DEV_LOGIN"] and not auth.may_sign_in(owner.orcid):
        return de_en("Das Konto dieses Tokens darf sich nicht anmelden.", "The account of this token may not sign in.")
    if owner.terms_version != terms.version():
        return de_en("Die Person dieses Tokens muss zuerst die geänderten Nutzungsbedingungen annehmen (nach der nächsten "
                     "Anmeldung); danach funktioniert das Token wieder.", "The person of this token must first accept the "
                     "changed terms of use (after the next sign-in); then the token works again.")
    if org_off(owner):
        return de_en("Die Organisation dieses Kontos hat Programmzugänge ausgeschaltet.",
                     "The organisation of this account has switched program access off.")
    return None


def find(value):
    """The token row of a presented token, or None. A token a program got (OAuth) holds only while the admins keep
    that program switched on (Administration > Programme): switched off, its tokens stop at once."""
    if not value or not value.startswith(PREFIX):
        return None
    row = db.session.scalar(db.select(ApiToken).filter_by(token_hash=hashed(value)))
    if row is not None and row.client_id is not None:
        client = db.session.get(OAuthClient, row.client_id)
        if client is None or not client.active:
            return None
    return row


def owner_of(row):
    return db.session.get(User, row.user_id)


def choosable(user):
    """The surveys a token can be limited to: those the person can open, newest first."""
    from app import access

    return list(db.session.scalars(db.select(Survey).where(Survey.id.in_(access.survey_ids(user)))
                                   .order_by(Survey.id.desc())))


class Refused(Exception):
    """A token may not make a new token as asked; the text says why."""


def make(user, name, scopes, surveys=None, days=DEFAULT_DAYS, data_understood=False, oauth=False):
    """A new token for `user`: (row, token). Part of the caller's transaction. Raises Refused. agent:data needs its own
    tick (`data_understood`): answer texts go to the agent's AI provider. oauth: made for a program (app/oauth.py),
    which never gets the scopes of OWN_ONLY."""
    name = " ".join((name or "").split())[:80]
    if not name:
        raise Refused(de_en("Bitte dem Token einen Namen geben, z. B. „Auswertung Laptop“.",
                            "Please give the token a name, e.g. “analysis laptop”."))
    allowed = offered(user, oauth=oauth)
    scopes = [s for s in SCOPES if s in set(scopes or ()) and s in allowed]
    if not scopes:
        raise Refused(de_en("Bitte mindestens einen Bereich wählen.", "Please choose at least one scope."))
    if DATA_SCOPE in scopes and not data_understood:
        raise Refused(de_en("Für „KI-Agent: Antworttexte und Transkripte kodieren“ bitte bestätigen, dass Antworttexte "
                            "an den KI-Anbieter des Agenten gehen.", "For “AI agent: code answer texts and transcripts” "
                            "please confirm that answer texts go to the agent’s AI provider."))
    if not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
        raise Refused(de_en("Ein Token gilt 1 bis {n} Tage.", "A token is valid for 1 to {n} days.", n=MAX_DAYS))
    if org_off(user):
        raise Refused(de_en("Ihre Organisation hat Programmzugänge ausgeschaltet.",
                            "Your organisation has switched program access off."))
    if surveys is not None:
        reachable = {s.id for s in choosable(user)}
        surveys = sorted({i for i in surveys if i in reachable})
        if not surveys:
            raise Refused(de_en("Bitte mindestens eine Befragung wählen oder „alle meine Befragungen“.",
                                "Please choose at least one survey or “all my surveys”."))
        if "agent:create" in scopes:
            scopes.remove("agent:create")  # a new draft could not be reached by a token limited to a list
    if "agent:images" in scopes and not {"agent:edit", "agent:create"} & set(scopes):
        scopes.remove("agent:images")  # generating needs an edit scope
    now = utcnow()
    mine = db.session.scalar(db.select(db.func.count(ApiToken.id)).where(
        ApiToken.user_id == user.id, ApiToken.expires_at >= now))
    if mine >= PER_PERSON:
        raise Refused(de_en("Mehr als {n} gültige Token je Person sind nicht möglich; bitte ein altes widerrufen.",
                            "More than {n} valid tokens per person are not possible; please revoke an old one.",
                            n=PER_PERSON))
    token = PREFIX + secrets.token_urlsafe(32)
    row = ApiToken(user_id=user.id, name=name, token_hash=hashed(token), scopes=scopes, surveys=surveys,
                   created_at=now, expires_at=now + timedelta(days=days))
    db.session.add(row)
    return row, token


def reaches(row, owner, survey, scope, need=None):
    """None if the token may use `scope` on this survey, else (status, text): 404 when the survey is out of its reach
    (not there, outside its list, no role, only an example), 403 when the role is too low for the scope."""
    from app import access

    role = survey.role_of(owner) if survey is not None else None
    if (role is None or (row.surveys is not None and survey.id not in row.surveys)
            or access.showcase_only(owner, survey)):
        return 404, de_en("Keine Befragung mit dieser Nummer, die dieses Token erreicht.",
                          "No survey with this number that this token reaches.")
    need = need or SCOPES.get(scope) or "viewer"
    if SurveyMember.LEVEL[role] < SurveyMember.LEVEL[need]:
        names = SurveyMember.roles()
        return 403, de_en("Dafür fehlen die Rechte: Ihre Rolle ist „{role}“, nötig ist „{need}“.",
                          "You lack the rights for this: your role is “{role}”, “{need}” is needed.",
                          role=names[role][0], need=names[need][0])
    return None


def mcp_scopes(scopes):
    """The scopes a token has on the MCP endpoint (MCP concept E2): its own, where an agent scope stands for the
    ones below it (agent:create > agent:edit > agent:read), agent:read counts as surveys:read and agent:edit as
    drafts:write, so that tokens made before keep the tools that now need the scope of their logic."""
    have = set(scopes or ())
    if "agent:create" in have:
        have.add("agent:edit")
    if "agent:edit" in have:
        have |= {"agent:read", "drafts:write"}
    if "agent:read" in have:
        have.add("surveys:read")
    return frozenset(have)


def for_mcp(row):
    """The token has a scope some MCP tool needs (agent_tools.TOOLS): it may use the endpoint (open to everyone since
    2026-12-02; the tools of agent:data ask the feature "agent", data_feature)."""
    from app import agent_tools

    return bool(mcp_scopes(row.scopes) & {t.scope for t in agent_tools.TOOLS.values()})


def sweep():
    """Tokens expired more than KEEP_EXPIRED_DAYS ago go (before every listing and with the housekeeping)."""
    gone = db.session.execute(db.delete(ApiToken).where(
        ApiToken.expires_at < utcnow() - timedelta(days=KEEP_EXPIRED_DAYS))).rowcount
    if gone:
        db.session.commit()  # commit: job


RECENT_CALLS = 20  # the calls of a token the page "Verbindungen" shows (MCP concept E12)


def recent_calls(user, row):
    """The last RECENT_CALLS requests and tool calls with this token from the access log (actions "Programmzugang"
    and "Agenten-Zugriff"), newest first. The log names the token by its name: two tokens of the same name share
    their rows, so only rows from the token's creation on count."""
    from app.audit import API_ACTION
    from app.models import AccessLog

    return list(db.session.scalars(db.select(AccessLog).where(
        AccessLog.user_id == user.id, AccessLog.action.in_((API_ACTION[0], "Agenten-Zugriff")),
        AccessLog.at >= row.created_at, AccessLog.detail.contains(f"Token „{row.name}“", autoescape=True))
        .order_by(AccessLog.id.desc()).limit(RECENT_CALLS)))


def call_text(log_row, token_name):
    """What a row of recent_calls says beyond the token: the scope or the tool, refused or failed."""
    return (log_row.detail or "").replace(f"Token „{token_name}“", "").strip(" ,")


def listing(user):
    """The person's tokens for the page "Verbindungen", newest first: {"row", "state": "active" | "expired",
    "surveys": [titles] or None, "scopes": [labels], "calls": [access log rows] (recent_calls)}."""
    sweep()
    rows = list(db.session.scalars(db.select(ApiToken).where(ApiToken.user_id == user.id)
                                   .order_by(ApiToken.created_at.desc())))
    ids = {i for r in rows for i in (r.surveys or [])}
    titles = {i: t for i, t in db.session.execute(db.select(Survey.id, Survey.title).where(Survey.id.in_(ids)))}
    now = utcnow()
    return [{"row": r, "state": "expired" if r.expires_at < now else "active",
             "scopes": [scope_label(s) for s in r.scopes or ()],
             "surveys": None if r.surveys is None else [titles.get(i, f"#{i}") for i in r.surveys],
             "calls": [(c, call_text(c, r.name)) for c in recent_calls(user, r)]} for r in rows]


def forget(row):
    """Remove a token and its marks in the editors. Part of the caller's transaction."""
    from app.edit_guard import AGENT_KEY as MARK

    db.session.execute(db.delete(EditMark).where(EditMark.key == f"{MARK}{AGENT_KEY}{row.id}"))
    db.session.delete(row)


def names(ids):
    """{"p<id>": name} for the editor's presence and banner."""
    numbers = {int(i[len(AGENT_KEY):]) for i in ids if str(i).startswith(AGENT_KEY) and is_whole(str(i)[len(AGENT_KEY):])}
    if not numbers:
        return {}
    return {f"{AGENT_KEY}{i}": n for i, n in db.session.execute(db.select(ApiToken.id, ApiToken.name)
                                                                .where(ApiToken.id.in_(numbers)))}


def set_org_data_off(org, off):
    """The organisation's admins switch agent:data off or on for its accounts. Part of the caller's transaction."""
    org.agent_data_off = bool(off)


def set_org_off(org, off):
    """The organisation's admins switch the program access of its accounts off or on. Part of the caller's
    transaction."""
    org.api_off = bool(off)


def endpoint_url():
    """The address of the MCP endpoint for AI agents (app/mcp.py)."""
    from flask import url_for

    from app import brand

    return brand.public_base() + url_for("mcp.endpoint")


def setup_command(token):
    """The line that adds the server to Claude Code (README, section "AI agent interface (MCP)")."""
    return f'claude mcp add --transport http askurious {endpoint_url()} --header "Authorization: Bearer {token}"'


def used(row):
    """When a token was last used. The caller commits."""
    row.last_used_at = utcnow()
