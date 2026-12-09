"""The rights of the interviewers' own database role (prepared, off by default; Ralf 2026-12-01).

The interviewers' containers (deploy/docker: interviewer-a, interviewer-b; SIDE=interviewer) answer only the pages a
link may open (app/hosts.py, LINK_BLUEPRINTS: the interviewer's start and list, the guide's pages with interviews,
recordings, transcripts and coding) and the shared media/geo/static/health endpoints, and they take no sign-in. Once
INTERVIEWER_DB_USER is in the .env they run under a role of their own, which the migration job (app/schema_migrate.py,
grant_interviewer) gives exactly these rights after every migration; a table that is not in GRANTS stays closed to
it, also a new one (no default privileges). Accounts and their sign-in, sessions, organisations, groups, invitations,
the mail and job queues of others, the access log, AI accesses and everything of the other survey types are closed.

How the list was found: a recorder of every SQL statement sent while a request to such a page was answered, and in
the thread of a transcription such a page started (tests/helpers/interviewer_sql.py), over all tests; plus reading
the code for what the tests cannot see (the mail and job queues, which a process with SIDE set uses instead of
sending itself; the seal chain, which tests leave out; the cache triggers of app/data_revision.py, which write with
the caller's rights). Most tests open these pages signed in as a researcher: what they touch counts too, except the
tables only an account's own sign-in reads (interviewer_sql.ACCOUNT). tests/conftest.py checks the tests of
tests/interview against this list, so a page that needs a right outside it fails there. Run
`INTERVIEWER_SQL_RECORD=<file> pytest tests/interview` to measure anew.

Every write includes SELECT: PostgreSQL needs it for WHERE and RETURNING. SELECT ... FOR UPDATE needs UPDATE.
"UPDATE (a, b)" lets an UPDATE set those columns only.
"""
from app import participant_grants

R = ("SELECT",)
RW = ("SELECT", "INSERT", "UPDATE", "DELETE")

# table: (privileges, why the interviewers' side needs them)
GRANTS = {
    "alembic_version": (R, "the start compares the schema's version with the code (DATABASE_SCHEMA_MODE=check)"),
    # never the owner, status, texts, flow, seal or publishing settings: only the guide's own settings (a field pack
    # for offline interviews), the code for deletions that the first interview of a guide creates, and updated_at
    "survey": (("SELECT", "UPDATE (interview, erase_code, updated_at)"),
               "every page reads its guide; a field pack is noted in the guide's settings, the first interview "
               "creates the code for deletions"),
    "block": (R, "the blocks of the guide, which every page of it reads"),
    "item": (R, "the guide's questions, the short questionnaire and the postscript"),
    "quota": (R, "the results page of an interview reads the guide as a whole"),
    "survey_theme": (R, "the look of the pages"),
    "survey_member": (R, "the researchers of the guide (names on the pages, who may see what)"),
    "survey_group": (R, "the groups a guide is shared with, read with its members"),
    "user": (R, "the researchers' names the pages show; no sign-in data, which lies in user_login"),
    "interviewer_access": (("SELECT", "UPDATE (devices, last_used_at, hints_version)"),
                           "the link itself: its hash, whether it is blocked, the devices it was opened on and its "
                           "last use"),
    "response": (RW, "the interviews: created, conducted (notes, recordings, transcripts, summaries), finished, "
                 "reopened and deleted by their interviewer"),
    "response_revision": (("SELECT", "INSERT", "UPDATE"), "the cache trigger of app/data_revision.py counts every "
                          "write to an interview, with the caller's rights"),
    "coding_project": (RW, "the analyses of \"Interviews kodieren\" a coder link opens"),
    "coding_category": (RW, "the category systems of these analyses"),
    "coding_event": (RW, "the codings and their history"),
    "coding_key": (RW, "the keys of analyses with their own encryption"),
    "coding_member": (RW, "who codes in an analysis, and the coder links themselves"),
    "coding_memo": (RW, "the memos coders write on passages and categories"),
    "edit_mark": (("SELECT", "DELETE"), "a field pack ends the marks of who is editing the guide"),
    "ai_chat_turn": (("SELECT", "DELETE"), "deleting an interview takes the turns of its AI chat along"),
    # what a process with SIDE set leaves for the other containers, as the participants' side does
    # (app/participant_grants.py): the rights are the same, so the two lists cannot drift apart
    "erasure": (participant_grants.GRANTS["erasure"][0], "the count of interviews deleted (no content)"),
    "seal_entry": (participant_grants.GRANTS["seal_entry"][0], "the seal chain gets the hash of each finished "
                   "interview and of each deletion"),
    "seal_chain": (participant_grants.GRANTS["seal_chain"][0], "the first finished interview of a guide with the "
                   "seal chain on begins the chain"),
    "whisper_cancel": (participant_grants.GRANTS["whisper_cancel"][0], "a deletion queues the cancel of a "
                       "transcription when the service cannot be told directly"),
    "mail_outbox": (participant_grants.GRANTS["mail_outbox"][0], "SIDE=interviewer leaves a mail in the queue for the "
                    "housekeeping instead of sending it (app/mail.py, queued_here)"),
    # the counter of wrong interviewer keys (limits.allow_interviewer_try): without it every attempt on the
    # interviewers' address was refused as "too many" (2026-12-09); the sweep that deletes old rows runs elsewhere
    "rate_hit": (("SELECT", "INSERT"), "the count of interviewer links that lead nowhere, per sender (a keyed digest, "
                 "never the address), against guessing"),
    "background_job": (participant_grants.GRANTS["background_job"][0], "SIDE=interviewer leaves a message about an "
                       "error for the container jobs (app/notify.py, app/background_jobs.py)"),
}

# functions the interviewers' role may call (EXECUTE): none; participations are deleted with DELETE itself here
FUNCTIONS = {}


def columns(table, verb="SELECT"):
    """The columns `verb` is granted for on `table`, None when it is granted for the whole table (or not at all:
    allowed() decides that)."""
    for privilege in GRANTS.get(table, ((), ""))[0]:
        if privilege.startswith(verb + " ("):
            return {c.strip() for c in privilege[len(verb) + 2:-1].split(",")}
    return None


def allowed(table):
    return tuple(p.split(" ")[0] for p in GRANTS.get(table, ((), ""))[0])


# What the interviewers' role must never have: checked when a container with SIDE=interviewer starts with
# INTERVIEWER_ROLE_CHECK (deploy/docker sets it once INTERVIEWER_DB_USER is in the .env). A container that came up
# with the researchers' role by mistake (a wrong .env, a URL left over) then stops instead of answering.
FORBIDDEN = (
    ("table", "user_login", None, "SELECT"),
    ("table", "login_session", None, "SELECT"),
    ("table", "access_log", None, "SELECT"),
    ("table", "organisation", None, "SELECT"),
    ("table", "survey_member", None, "INSERT"),
    ("table", "survey", None, "DELETE"),
    ("table", "survey", None, "UPDATE"),   # only the columns of GRANTS["survey"], never the whole row
    ("column", "survey", "flow", "UPDATE"),
    ("column", "survey", "status", "UPDATE"),
    ("column", "background_job", "origin", "INSERT"),  # the queues: the role a row comes from notes itself
    ("column", "mail_outbox", "origin", "INSERT"),
)


def role_problem(connection):
    """None when the connection's role is the interviewers' restricted one, else a sentence naming what it may do
    that it must not."""
    from sqlalchemy import text

    found = []
    for kind, table, column, privilege in FORBIDDEN:
        if kind == "column":
            ok = connection.execute(text("SELECT has_column_privilege(current_user, :t, :c, :p)"),
                                    {"t": f"public.{table}", "c": column, "p": privilege}).scalar()
        else:
            ok = connection.execute(text("SELECT has_table_privilege(current_user, :t, :p)"),
                                    {"t": f"public.{table}", "p": privilege}).scalar()
        if ok:
            found.append(f"has {privilege} on {table}" + (f".{column}" if column else ""))
    if not found:
        return None
    user = connection.execute(text("SELECT current_user")).scalar()
    return f"the database role {user!r} {', '.join(found)}: not the interviewers' restricted role"
