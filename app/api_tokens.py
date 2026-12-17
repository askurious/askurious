"""Program access ("Programmzugänge"): personal tokens for the public interface /api/v1 (app/api/) and for the MCP
endpoint (app/mcp.py); concept api-konzept.md, E3 to E5 and E12 to E14 (Ralf, 2026-12-02: open to everyone at once,
not experimental).

One kind of token, "askpt_…", with scopes, replaced the read tokens "askdt_…" of one survey (gone since 2026-12-02,
their table goes in the next deploy) and the agent tokens "askat_…" (gone as well, app/mcp.py refuses them); new ones
are made only here (page "Konto › Verbindungen", block "Programmzugänge").

A token belongs to one person and reads what that person may read, never more: each scope needs a role in the survey
(SCOPES; reading data, interviews and audio and every writing from "Bearbeiten" on, like the download buttons),
checked at every request, so
losing a role stops the token for that survey at once. It may be limited to a list of surveys. The token goes in the
header "Authorization: Bearer …", never in the address (a request that carries one there is refused); only its hash
is stored (models.once_hash) and it is shown once. It works for DEFAULT_DAYS days (at most MAX_DAYS), while its person
is not blocked (an account whose period ended counts as blocked), may sign in, accepted the current terms of use and
the admins of their organisation did not switch the program access off (Organisation.api_off). Revoking, changing
the password, "Überall abmelden" (app/account_access.py) and deleting the account remove it.

Making one needs a recent sign-in (accounts_web.need_fresh) and the tick that data leave the platform through it and
the person is responsible for the program that uses it. Making, revoking and every request are in the access log
("Programmzugang"), with the token's name, the scope and the survey."""
import hashlib
import json
import secrets
from datetime import timedelta

from flask import current_app
from markupsafe import Markup
from sqlalchemy.exc import IntegrityError

from app import brand, orgs
from app.digits import is_whole
from app.extensions import db
from app.lang import de_en
from app.models import ApiToken, EditMark, IdempotencyKey, OAuthClient, Survey, SurveyMember, User, once_hash, utcnow

PREFIX = "askpt_"       # tells a token apart in a script, a configuration or a secret scanner
DEFAULT_DAYS = 90
MAX_DAYS = 365
PER_PERSON = 20         # valid tokens of one person
KEEP_EXPIRED_DAYS = 30  # an expired token stays listed (as expired) this long, then it goes
QUERY_NAMES = ("token", "access_token", "api_key", "key", "bearer", "auth")  # never accepted in the address
AGENT_KEY = "p"         # the agent's id of such a token in the editor's marks and undo steps ("p12"; app/edit_guard.py)

# scope: the role it needs in a survey (None: no survey). One set of scopes for /api/v1 and the MCP endpoint alike
# (concept "Bereiche der Programmzugänge vereinheitlichen", E1, Ralf 2026-12-12): a scope says what a token may, not
# through which door. Content times activity (MATRIX) plus two ticks of their own for what leaves the platform or
# costs (EXTRAS) and the monitoring of admins.
SCOPES = {
    "surveys:read": "viewer",
    "surveys:write": "editor",
    "surveys:create": "editor",
    "data:read": "editor",
    "interviews:read": "editor",
    "interviews:write": "editor",
    "audio:read": "editor",
    "audio:write": "editor",
    "images": "editor",
    "texts:ai": "editor",
    "links:write": "admin",
    "monitoring:read": None,
}
# the names of before (E4): accepted for ever wherever a scope is checked, never stored again. Each stands for exactly
# what it allowed: agent:create included agent:edit and agent:read, drafts:write was reading in survey files,
# translations of drafts, transcripts and recordings.
ALIASES = {
    "agent:read": ("surveys:read",),
    "agent:edit": ("surveys:write", "surveys:read"),
    "agent:create": ("surveys:create", "surveys:write", "surveys:read"),
    "drafts:write": ("surveys:create", "surveys:write", "interviews:write", "audio:write"),
    "agent:images": ("images",),
    "agent:data": ("texts:ai",),
}
READ, WRITE, CREATE = "surveys:read", "surveys:write", "surveys:create"
# the own links of a survey for people, their groups, targets and dashboards ("Eigene Links für Personen oder
# Gruppen" on "Datenerhebung"), also while it runs: as on the page only for its admins (concept "Teilnahmelinks und
# Gruppen über MCP", Ralf 2026-12-17)
LINKS_SCOPE = "links:write"
IMAGES_SCOPE = "images"
# the rows of the table in the dialog (E2): key, title, what belongs to it, and the scope of each column (read, edit,
# create; None: not offered)
MATRIX = (
    ("surveys", ("Befragungen", "Surveys"), ("Fragebogen, Leitfaden, Codebuch, Feldstand, Übersetzungen",
                                              "questionnaire, interview guide, codebook, fieldwork counts, translations"),
     (READ, WRITE, CREATE)),
    ("data", ("Daten", "Data"), ("Datensatz, Ergebnisse", "data set, results"), ("data:read", None, None)),
    ("interviews", ("Interviews", "Interviews"), ("Transkripte, Kodierungen", "transcripts, codings"),
     ("interviews:read", "interviews:write", None)),
    ("audio", ("Tonaufnahmen", "Audio recordings"), ("", ""), ("audio:read", "audio:write", None)),
    ("links", ("Teilnahmelinks", "Participation links"),
     ("eigene Links mit Namen, Gruppen, Soll, Dashboards", "own links with names, groups, targets, dashboards"),
     (None, LINKS_SCOPE, None)),
)
# the use of the platform or of one organisation as counts (/api/v1/monitoring, app/monitoring_feed.py), for a desk
# display or a script: only site admins (the whole platform) and admins of an organisation (their organisation) may
# choose it, only in a token of their own (never through OAuth, OWN_ONLY), and a request with it is answered only while
# the person still is such an admin (Ralf, 2026-12-05)
MONITORING_SCOPE = "monitoring:read"
OWN_ONLY = (MONITORING_SCOPE,)
DATA_SCOPE = "texts:ai"  # answer texts and transcripts for coding (MCP concept E9): a tick of its own, off per organisation
# what leaves the platform or costs (E3): a tick of its own each, below the table
EXTRAS = (IMAGES_SCOPE, DATA_SCOPE)
# the scopes some tool of the MCP endpoint needs (tests/platform/test_mcp_registry.py keeps it equal to agent_tools):
# what /mcp describes as its scopes (RFC 9728); an MCP client asks for them when nothing else says which (probe
# 2026-12-03: it asked for every scope, interviews and audio included). The names of before are still taken (E5).
# Since every request of /api/v1 is a tool as well (app/api/tools_page.py), that is every scope but the monitoring,
# which only a token of one's own holds (OWN_ONLY).
MCP_SCOPES = tuple(s for s in SCOPES if s not in OWN_ONLY)
# what a 401 of /mcp suggests to ask for (WWW-Authenticate scope, which MCP clients take first): every tool except the
# answer texts for coding, which a program asks for by name
MCP_ASKED = tuple(s for s in MCP_SCOPES if s != DATA_SCOPE)


def expand(scopes):
    """The scopes a token holds, in today's names: a name of before stands for those it allowed (ALIASES), a name not
    known is left out. Every check of a scope goes through it (has)."""
    have = set()
    for s in scopes or ():
        if s in ALIASES:
            have.update(ALIASES[s])
        elif s in SCOPES:
            have.add(s)
    return frozenset(have)


def has(scopes, scope):
    """Whether a token with these stored scopes (new names or those of before) holds `scope`."""
    return scope in expand(scopes)


def normalised(scopes):
    """The stored scopes in today's names, in the order of SCOPES (for lists, /api/v1/me and the token answer)."""
    have = expand(scopes)
    return [s for s in SCOPES if s in have]


def scope_label(scope):
    """The name of a scope for people; a name of before is named by those it stands for."""
    if scope in ALIASES:
        return ", ".join(scope_label(s) for s in normalised([scope]))
    return {
        "surveys:read": de_en("Befragungen lesen", "read surveys"),
        "surveys:write": de_en("Befragungen bearbeiten", "edit surveys"),
        "surveys:create": de_en("Befragungen anlegen", "create surveys"),
        "data:read": de_en("Daten lesen", "read data"),
        "interviews:read": de_en("Interviews lesen", "read interviews"),
        "interviews:write": de_en("Interviews bearbeiten", "edit interviews"),
        "audio:read": de_en("Tonaufnahmen lesen", "read audio recordings"),
        "audio:write": de_en("Tonaufnahmen hochladen", "upload audio recordings"),
        "images": de_en("Bilder erzeugen", "generate images"),
        "texts:ai": de_en("Antworten und Interviews an KI weitergeben", "pass answers and interviews to AI"),
        "links:write": de_en("Teilnahmelinks verwalten", "manage participation links"),
        "monitoring:read": de_en("Monitoring lesen", "read monitoring"),
    }.get(scope, scope)


def scope_hint(scope):
    """The line under a tick of its own (EXTRAS, monitoring); the rows of the table carry theirs in MATRIX."""
    return {
        "images": de_en("Prompt geht an das Bildmodell der Plattform; nur mit „bearbeiten“ oder „anlegen“",
                        "the prompt goes to the platform’s image model; only with “edit” or “create”"),
        "texts:ai": de_en("Datensatz, offene Antworten, geprüfte Transkripte und Kodierungen gehen geschwärzt und ohne "
                          "Teilnahmenummern an den KI-Anbieter des Programms, oft außerhalb der EU, mit „Tonaufnahmen "
                          "lesen“ auch Tonaufnahmen, die sich nicht schwärzen lassen; nur echte Teilnahmen und nur wo "
                          "die Teilnehmenden darüber informiert sind",
                          "data set, open answers, checked transcripts and codings go, masked and without participation "
                          "numbers, to the program’s AI provider, often outside the EU, with “read audio recordings” "
                          "also recordings, which cannot be masked; only real participations and only where the "
                          "participants were told"),
        "monitoring:read": de_en("Nutzung als Zählungen und Zustand der Dienste, etwa für ein Tischdisplay: der ganzen "
                                 "Plattform für ihre Admins, einer Organisation für deren Admins", "use as counts and "
                                 "the state of the services, for instance for a desk display: of the whole platform "
                                 "for its admins, of an organisation for its admins"),
    }.get(scope, "")


def matrix(offered_scopes, ticked=(), only=None):
    """The table of the dialog, the consent page and Administration › Programme: rows of (title, what, cells), each
    cell None ("–") or (scope, label, ticked). `only`: show a cell only for these scopes (the consent page: what the
    program asked for). Rows without a cell left out."""
    offered_scopes, ticked = set(offered_scopes), set(ticked)
    rows = []
    for _key, (title_de, title_en), (what_de, what_en), columns in MATRIX:
        cells = [(s, scope_label(s), s in ticked) if s and s in offered_scopes and (only is None or s in only) else None
                 for s in columns]
        if any(cells):
            rows.append((de_en(title_de, title_en), de_en(what_de, what_en) if what_de else "", cells))
    return rows


def extras(offered_scopes, only=None):
    """The ticks of their own below the table, (scope, label, hint), as far as offered (and asked: `only`)."""
    offered_scopes = set(offered_scopes)
    return [(s, scope_label(s), scope_hint(s)) for s in (*EXTRAS, MONITORING_SCOPE)
            if s in offered_scopes and (only is None or s in only)]


def hashed(token):
    return once_hash(token or "")


def offered(user, oauth=False):
    """The scopes this person may give a new token: texts:ai (for everyone since 2026-12-17, before only with the
    experimental feature "agent") while the person's organisation has not switched it off; monitoring:read only to admins of the platform or of an organisation, and
    never to a program through OAuth."""
    return [s for s in SCOPES if (s != DATA_SCOPE or not org_data_off(user))
            and (s not in OWN_ONLY or (not oauth and monitors(user)))]


def monitors(user):
    """Whether the person may read the monitoring (monitoring:read): a site admin, or an admin of an organisation."""
    return orgs.site_admin(user) or bool(orgs.administered(user))


def org_data_off(user):
    """The admins of the person's home organisation switched texts:ai (formerly agent:data) off."""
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
    return row if row is not None and client_holds(row) else None


def client_holds(row):
    """Whether the program a token came from (OAuth) is still switched on; a token without a program always holds.
    Checked wherever a token row is used, also for work left in the background (agent_tools)."""
    if row.client_id is None:
        return True
    client = db.session.get(OAuthClient, row.client_id)
    return client is not None and bool(client.active)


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
    """A new token for `user`: (row, token). Part of the caller's transaction. Raises Refused. texts:ai needs its own
    tick (`data_understood`): answer texts go to the program's AI provider. Names of before are taken as today's
    (expand); "create" brings "edit" and "edit" brings "read" of the surveys. oauth: made for a program (app/oauth.py),
    which never gets the scopes of OWN_ONLY."""
    name = " ".join((name or "").split())[:80]
    if not name:
        raise Refused(de_en("Bitte dem Token einen Namen geben, z. B. „Auswertung Laptop“.",
                            "Please give the token a name, e.g. “analysis laptop”."))
    allowed = offered(user, oauth=oauth)
    asked = set(expand(scopes))  # a name of before (a program that asks for it) counts as today's names
    if CREATE in asked:
        asked.add(WRITE)  # creating includes editing and reading, as agent:create did
    if WRITE in asked:
        asked.add(READ)
    scopes = [s for s in SCOPES if s in asked and s in allowed]
    if not scopes:
        raise Refused(de_en("Bitte mindestens einen Bereich wählen.", "Please choose at least one scope."))
    if DATA_SCOPE in scopes and not data_understood:
        raise Refused(de_en("Für „Antworten und Interviews an KI weitergeben“ bitte bestätigen, dass Antworten und "
                            "Interviews an den KI-Anbieter des Programms gehen.", "For “pass answers and interviews to "
                            "AI” please confirm that answers and interviews go to the program’s AI provider."))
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
        if CREATE in scopes:
            scopes.remove(CREATE)  # a new draft could not be reached by a token limited to a list
    if IMAGES_SCOPE in scopes and WRITE not in scopes:
        scopes.remove(IMAGES_SCOPE)  # generating needs "edit" (or "create", which includes it)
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


def for_mcp(row):
    """The token has a scope some MCP tool needs (agent_tools.TOOLS): it may use the endpoint (open to everyone since
    2026-12-02, the tools of texts:ai too since 2026-12-17)."""
    from app import agent_tools

    return bool(expand(row.scopes) & {t.scope for t in agent_tools.TOOLS.values()})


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
             "scopes": [scope_label(s) for s in normalised(r.scopes)],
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
    """The organisation's admins switch texts:ai off or on for its accounts. Part of the caller's transaction."""
    org.agent_data_off = bool(off)


def set_org_off(org, off):
    """The organisation's admins switch the program access of its accounts off or on. Part of the caller's
    transaction."""
    org.api_off = bool(off)


def endpoint_url():
    """The address of the MCP endpoint for AI agents (app/mcp.py)."""
    from flask import url_for

    return brand.public_base() + url_for("mcp.endpoint")


def setup_command(token):
    """The line that adds the server to Claude Code (README, section "AI agent interface (MCP)")."""
    return f'claude mcp add --transport http askurious {endpoint_url()} --header "Authorization: Bearer {token}"'


def api_url():
    """The base address of the interface for scripts and programs (app/api/base.py)."""
    return brand.public_base() + "/api/v1"


APP_KIND = "askurious-dashboard"


def app_setup_text(url, token):
    """What the QR code for the Android app "Askurious Dashboard" carries when a token of the program access with
    "Monitoring lesen" is made (Konto › Verbindungen): the address of /api/v1/monitoring and the token, which the app
    sends in the header. {"askurious": "askurious-dashboard", "v": 2, "url": ..., "token": "askpt_..."} (Ralf
    2026-12-16: the monitoring goes through the personal tokens, the feed under Administration › Server goes)."""
    return json.dumps({"askurious": APP_KIND, "v": 2, "url": url, "token": token}, separators=(",", ":"))


def app_setup_qr(url, token):
    """That QR code as inline SVG."""
    import segno

    return Markup(segno.make(app_setup_text(url, token), error="m").svg_inline(scale=5, border=2, dark="#1c1c1a",
                                                                                omitsize=True))


def setup(token, mcp, monitoring=False):
    """What a program needs besides the token, for the notice of a token just made (Ralf, 2026-12-14: "nicht nur den
    token, sondern auch die url"): the addresses, the header and copyable templates with the token in them. The
    token itself shows only in its field; header and templates only shortened or only to copy. mcp: the token has a
    scope of the MCP tools (for_mcp); without one the MCP rows are left out. monitoring: the token has
    "Monitoring lesen"; then the QR code that sets up the Android app "Askurious Dashboard" with one scan."""
    header = f"Authorization: Bearer {token}"
    out = {"api": api_url(), "header": header, "header_shown": f"Authorization: Bearer {token[:12]}…",
           "curl": f'curl -H "{header}" {api_url()}/surveys'}
    if mcp:
        out["mcp"] = endpoint_url()
        out["mcp_json"] = json.dumps({"mcpServers": {"askurious": {
            "type": "http", "url": endpoint_url(), "headers": {"Authorization": f"Bearer {token}"}}}}, indent=2)
        out["command"] = setup_command(token)
    if monitoring:
        out["monitoring_qr"] = app_setup_qr(api_url() + "/monitoring", token)
    return out


def used(row):
    """When a token was last used. The caller commits."""
    row.last_used_at = utcnow()


# --- repeating a writing call safely (API concept E4) ----------------------------------------------------------------
# Repeating a writing call safely (API concept E4): a program or AI agent that is not sure its call arrived (a lost
# answer, a timeout) sends it again with the same key, the header Idempotency-Key of /api/v1 or the MCP argument
# "idempotency_key". The first answer is stored for a day (table idempotency_key); the same key from the same token
# within that day gives it again, without making the change a second time. The same key with another call (another
# tool or other arguments) is refused (422), so a key cannot be reused by mistake. Without a key a call works as before.
# 
# Stored are only the token's id, a digest of the key and of the call, the status and the answer of the change. Such an
# answer names what the change made (numbers, codes, texts of the questionnaire), never data of participants; what is
# shown only once (the key of a new webhook, SHOWN_ONCE) is left out of it. A refused call or a dry run stores nothing:
# sent again, it runs again.

IDEMPOTENCY_WINDOW = timedelta(hours=24)
# a key taken by a call that is still running (status PENDING) holds the others off this long: a call that broke off
# without its answer does not block the key for the whole window (security check 2026-12-13)
PENDING, PENDING_FOR = 0, timedelta(minutes=10)
IDEMPOTENCY_KEY_MOST = 255  # characters of a key
SHOWN_ONCE = ("secret",)  # keys of an answer that is given only the first time (add_webhook)


class IdempotencyRefused(Exception):
    """The key cannot be taken (another call under the same key, or a key that is too long); the text says why."""


def _idempotency_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def call_digest(tool, arguments):
    """The digest of a call: the tool and its arguments (controls such as if_version included)."""
    return _idempotency_digest(json.dumps({"tool": tool, "arguments": arguments}, sort_keys=True, ensure_ascii=False, default=str))


def check_idempotency_key(key):
    if not isinstance(key, str) or not key.strip() or len(key) > IDEMPOTENCY_KEY_MOST:
        raise IdempotencyRefused(de_en("Der Idempotency-Key muss ein Text von 1 bis {n} Zeichen sein.",
                            "The Idempotency-Key must be a text of 1 to {n} characters.", n=IDEMPOTENCY_KEY_MOST))
    return key.strip()


def stored_answer(token, key, digest):
    """The stored_answer first answer of this token's key within the window (a dict, marked "replayed"), or None. Raises
    IdempotencyRefused if the key was used for another call."""
    row = db.session.scalar(db.select(IdempotencyKey).where(
        IdempotencyKey.token == str(token), IdempotencyKey.key_hash == _idempotency_digest(key),
        IdempotencyKey.created_at > utcnow() - IDEMPOTENCY_WINDOW))
    if row is None:
        return None
    if row.status == PENDING and row.request_hash == digest:
        if row.created_at > utcnow() - PENDING_FOR:
            raise IdempotencyRefused(de_en("Ein Aufruf mit diesem Idempotency-Key läuft noch; bitte gleich noch einmal "
                                           "fragen.", "A call with this Idempotency-Key is still running; please ask "
                                           "again shortly."))
        db.session.delete(row)  # broken off long ago: the key is free again
        db.session.flush()
        return None
    if row.request_hash != digest:
        raise IdempotencyRefused(de_en("Dieser Idempotency-Key gehört zu einem anderen Aufruf (anderes Werkzeug oder andere "
                            "Angaben); bitte für einen neuen Aufruf einen neuen Schlüssel nehmen.",
                            "This Idempotency-Key belongs to another call (another tool or other arguments); please "
                            "take a new key for a new call."))
    return {**json.loads(row.answer or "{}"), "replayed": True}


def claim(token, key, digest):
    """Take the key for this call before it runs (part of the caller's transaction): True when it is this call's,
    False when another request took it at the same moment (its answer counts; stored_answer then gives it or says it
    still runs). Two calls with the same key never both carry out their change."""
    now = utcnow()
    db.session.execute(db.delete(IdempotencyKey).where(  # an old row of the same key, past the window
        IdempotencyKey.token == str(token), IdempotencyKey.key_hash == _idempotency_digest(key),
        IdempotencyKey.created_at <= now - IDEMPOTENCY_WINDOW))
    try:
        with db.session.begin_nested():
            db.session.add(IdempotencyKey(token=str(token), key_hash=_idempotency_digest(key), request_hash=digest,
                                          status=PENDING, answer="", created_at=now))
    except IntegrityError:
        return False
    return True


def release(token, key):
    """The call of a claimed key failed: the key is free again (with the caller's transaction)."""
    db.session.execute(db.delete(IdempotencyKey).where(
        IdempotencyKey.token == str(token), IdempotencyKey.key_hash == _idempotency_digest(key),
        IdempotencyKey.status == PENDING))


def keep_answer(token, key, digest, answer, status=200):
    """Store the first answer of the call on the key it claimed (part of the caller's transaction)."""
    kept = {k: ("" if k in SHOWN_ONCE else v) for k, v in answer.items() if not k.startswith("_")}
    text = json.dumps(kept, ensure_ascii=False, default=str)
    done = db.session.execute(db.update(IdempotencyKey).where(
        IdempotencyKey.token == str(token), IdempotencyKey.key_hash == _idempotency_digest(key),
        IdempotencyKey.status == PENDING).values(status=status, answer=text)).rowcount
    if not done and claim(token, key, digest):  # the claim went with a commit that failed: stored now
        db.session.execute(db.update(IdempotencyKey).where(
            IdempotencyKey.token == str(token), IdempotencyKey.key_hash == _idempotency_digest(key),
            IdempotencyKey.status == PENDING).values(status=status, answer=text))


def sweep_answers(now=None):
    """Remove the rows past the window (the housekeeping round, once a minute). Returns how many went."""
    gone = db.session.execute(db.delete(IdempotencyKey).where(
        IdempotencyKey.created_at <= (now or utcnow()) - IDEMPOTENCY_WINDOW)).rowcount
    db.session.commit()  # commit: job
    return gone
