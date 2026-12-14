"""The rights of the participants' own database role (audit 2026-10-18, CFG-04; prepared, off by default).

The participants' containers (deploy/docker: participant-a, participant-b, brand-participant) answer only the
participants' paths (app/hosts.py: participate, live_public, preview_share, board_share, quota_share, demo_webapp,
diary_api, interview_screen_public and the shared media/geo/static/health endpoints). Once PARTICIPANT_DB_USER is in the .env they run under a
role of their own, which the migration job (app/schema_migrate.py, grant_participant) gives exactly these rights after
every migration; a table that is not in GRANTS stays closed to it, also a new one (no default privileges).

How the list was found: a recorder of every SQL statement sent while a participants' request was answered
(tests/helpers/participant_sql.py) over the tests of participation, quotas, live, diary, privacy (deletion codes,
complaints), dashboards, items, panel, external sections, the demo web app and paper; plus reading the code for what
those tests cannot see (SIDE=participant: the mail queue, the old cookie's handover rows; the cache triggers of
app/data_revision.py, which write with the caller's rights). tests/conftest.py checks the tests of those folders
against this list, so a participant request that needs a right outside it fails there; and
tests/platform/test_participant_grants.py refuses a table (model or migration) that is in neither GRANTS nor
NOT_GRANTED. Run `PARTICIPANT_SQL_RECORD=<file> pytest tests/<folder>` to measure anew.

Every write includes SELECT: PostgreSQL needs it for WHERE and RETURNING. SELECT ... FOR UPDATE needs UPDATE.
"SELECT (a, b)" grants those columns only: a query that names another column of the table is refused; "UPDATE (a, b)"
likewise lets an UPDATE set those columns only.
"""

R = ("SELECT",)
RW = ("SELECT", "INSERT", "UPDATE", "DELETE")
# the queues the jobs and the housekeeping carry out: every column but origin, which notes the writing role by itself
# (app/queue_origin.py; tests/platform/test_queue_origin.py checks the lists against the tables)
_INSERT_JOB = ("INSERT (id, kind, survey_id, user_id, ref, payload, state, attempts, error, created_at, run_after, "
               "started_at, beat_at, finished_at)")
_INSERT_MAIL = ("INSERT (id, survey_id, invite_id, kind, to, subject, body, reply_to, created_at, claimed_at, "
                "attempts, sender_id, sent_at)")
_INSERT_CLEANUP = "INSERT (id, kind, survey_id, payload, created_at)"

# table: (privileges, why the participants' side needs them)
GRANTS = {
    "alembic_version": (R, "the start compares the schema's version with the code (DATABASE_SCHEMA_MODE=check)"),
    # column rights (measured 2026-11-12 with PARTICIPANT_SQL_RECORD): closing when the sample is full (status,
    # closed_at, close_reason, status_log), the count of declines and updated_at, which also takes the row's lock
    # (SELECT ... FOR UPDATE needs UPDATE on one column). Never the owner, organisation, texts, seal, periods or
    # publishing settings, nor the flow or the data pool: the mark after deletions lies in board_erase_floor, and
    # a layout no longer writes the normalized flow back (flow.normalize_for_reading; access audit 2026-11-11, B2
    # stage 2)
    "survey": (("SELECT", "UPDATE (status, closed_at, close_reason, status_log, declined_count, updated_at)"),
               "every participant page reads its survey; a full sample closes it, declines move their count"),
    "block": (R, "the questionnaire's blocks for the flow, pages and dashboards"),
    "item": (R, "the questions and elements shown and checked"),
    "survey_label": (R, "own link names (/s/name) resolve to their survey"),
    "survey_theme": (R, "the look of the participant pages"),
    "survey_member": (R, "the researchers the consent and the privacy page name (name, affiliation)"),
    "user": (R, "the researchers' names the consent and the privacy page show (SurveyMember.display_name); no "
             "sign-in data, which lies in user_login"),
    # column rights: never the password hash, the second factor or the sign-in state
    "user_login": (("SELECT (user_id, email, kinds, status, valid_until, session_version)",), "the privacy page of a "
                   "live vote without its own contact address names the email of the account that created it "
                   "(app/live/base.py, contact_email); a pretest link checks the survey types its maker may still see "
                   "(app/kind_access.py, kinds) and that its maker's sign-in still holds: not blocked, period not over, "
                   "same session_version as when the link was made (app/editor/share.py, _maker_still_signs)"),
    # a pretest or phone link (/p/...) holds only while its maker still has access to the survey
    # (app/editor/share.py, _shared_survey: access.own_role_of_user, kind_access.home_cap)
    "survey_group": (R, "a pretest link: does its maker still reach the survey through a group"),
    "workgroup_member": (R, "a pretest link: is its maker still in that group"),
    "organisation": (R, "a pretest link: the cap of its maker's home organisation on survey types"),
    "organisation_member": (R, "a pretest link: its maker's home organisation"),
    "asset": (R, "images of elements shown on the page"),
    "construct": (R, "the scales of linked construct elements shown on a page"),
    "construct_sync": (R, "the active construct catalogue (construct_catalog.active()): which wordings stay with the "
                       "participants of a study"),
    "construct_tag": (R, "with the construct: its keywords, loaded with it"),
    "tag": (R, "with the construct: the keywords themselves"),
    # no DELETE: a participation goes only through participant_erase_response, which checks the proof (FUNCTIONS,
    # app/participant_erase.py)
    "response": (("SELECT", "INSERT", "UPDATE"), "the participation itself: started, answered page by page, ended"),
    "duration_count": (("SELECT", "INSERT", "UPDATE"), "the first \"Next\" of a page adds one to its class of page time "
                       "against the estimate, without the participation (app/duration_count.py)"),
    "response_revision": (("SELECT", "INSERT", "UPDATE"), "the cache trigger on response counts every change here "
                          "(app/data_revision.py, runs with the caller's rights)"),
    "split_session": (RW, "the separated part of a participation (contact details apart from the answers)"),
    "contact_entry": (("SELECT", "INSERT"), "email address and comment of the separated part"),
    "participant_handover": (RW, "a participation under way handed over from the main address, taken once; the old "
                             "cookie's fingerprint rows (app/hosts.py)"),
    "once_value": (RW, "link parameters that may take part only once, and their release"),
    "whisper_cancel": (("SELECT", "INSERT"), "a deletion that takes an interview recording along queues the cancel of "
                       "its transcription; the housekeeping hands it on (app/transcribe_jobs.py, audit 2026-10-22, E-01)"),
    "browser_receipt": (RW, "short-lived receipts of live devices, declines, random assignments and diary devices"),
    "rate_hit": (("SELECT", "INSERT", "DELETE"), "the shared rate limits for deletion codes, live joins and tokens "
                 "(SQLite takes its write lock with an empty DELETE)"),
    "rate_count": (("SELECT", "INSERT", "UPDATE"), "the load limits for new participations, live votes and complaints"),
    "quota": (R, "quotas checked in the flow and shown by quota and dashboard links"),
    "quota_cell": (("SELECT", "UPDATE"), "cells counted when a participation ends"),
    "quota_share": (R, "the quota links (/q/...)"),
    "board": (R, "the dashboards the public links show"),
    "board_share": (("SELECT", "UPDATE"), "the dashboard links (/d/...): last use"),
    # column rights: a deletion on the participants' side (deletion code, the diary app, a word taken back in a
    # live word cloud) empties salt and participation id of that case's entries (seal._forget); neither goes into
    # the hash, so the chain itself stays unchangeable for the participants' side. Without them the deletion was
    # refused and rolled back, and the answers stayed (2026-10-28)
    "seal_entry": (("SELECT", "INSERT", "UPDATE (salt, response_id)"), "the seal chain gets the hash of each ended "
                   "case and deletion; a deletion empties salt and participation id of that case's entries"),
    # a new survey starts with the chain on but without an entry (SEAL_DEFAULT): its first ended case begins the chain
    # and names the survey here (seal._remember). Closed, every first answer of a new live vote and the first finished
    # participation of a new survey ended in a server error (live quiz, 2026-10-23)
    "seal_chain": (("SELECT", "INSERT"), "the first ended case of a survey with the seal chain on records the survey "
                   "of the chain (its number, uid, title)"),
    # the first deletion of a day and way inserts the row, every further one adds to its two counts (erasure.count)
    "erasure": (("SELECT", "INSERT", "UPDATE (responses, contacts)"), "the count of participations deleted with their "
                "code (no content)"),
    "participant_cleanup": (("SELECT", _INSERT_CLEANUP), "what a deletion with the code leaves for the housekeeping, which "
                            "has the rights for it: anchor examples of the coding guide, the analyses of interview "
                            "transcripts, a field pack's place (app/participant_cleanup.py; no answers in it)"),
    # the personal link of an invitation mail (?einladung=...) and "no further mails" (/no-mail/...): found by the
    # hash of its token, its state noted, opting out empties address and name. Never reading address or name
    "survey_invite": (("SELECT (id, survey_id, status, pending_status, token_hash)",
                       "UPDATE (status, pending_status, email, name)"),
                      "the entry of an invitation list behind a personal link: found, marked begun or done, opted out "
                      "(app/survey_invites.py); the address and the name are never read"),
    "board_erase_floor": (("SELECT", "INSERT", "UPDATE"), "a deletion with the code or from the diary app raises the "
                          "count the dashboard links wait for (app/erasure.py, _raise_floor; INSERT ... ON CONFLICT "
                          "DO UPDATE)"),
    "preview_comment": (("SELECT", "INSERT", "DELETE"), "comments of testers on the pretest link (/p/...): written, "
                        "shown with their screenshot, taken back by their writer"),
    "feedback": (("SELECT", "INSERT"), "complaints of participants about a survey: kept, counted per day, the case "
                 "number read back after the commit (the row is loaded anew, all its columns); a column right is "
                 "possible once participate.complaint no longer reloads it"),
    # the id only (RETURNING of the new row's key): reading the queue, the mails of others, stays closed
    "mail_outbox": (("SELECT (id)", _INSERT_MAIL), "SIDE=participant leaves its mails (receipt of a complaint) in the "
                    "queue for the housekeeping (app/mail.py, queued_here)"),
    # as mail_outbox: a complaint of a participant leaves its message to Slack for the container "jobs"
    "background_job": (("SELECT (id)", _INSERT_JOB), "SIDE=participant leaves a message to Slack (a complaint) for the "
                       "container jobs (app/notify.py, app/background_jobs.py)"),
    "enrolment": (RW, "the people of a diary study: joining, entries, pause, leaving and deleting through the app"),
    "diary_invite": (("SELECT", "UPDATE"), "an invitation code of a diary study is redeemed"),
    "live_question": (("SELECT", "INSERT", "UPDATE"), "audience questions in a live vote: asked, listed, voted"),
    "live_reaction": (("SELECT", "INSERT", "DELETE"), "emoji reactions in a live vote, the old ones dropped after two "
                      "minutes"),
    "live_feedback": (("SELECT", "INSERT"), "emojis per slide in a live vote"),
    "live_ink": (R, "the presenter's pen notes on slides, shown on the audience's devices with their notes (app/live/notes.py)"),
    "paper_sheet": (("SELECT", "UPDATE"), "a deletion code typed for a paper sheet not taken over yet marks it erased "
                    "(app/paper.py, erase_unscanned; locked FOR UPDATE)"),
    # the element "KI-Chat" (app/ai_chat.py): the participants' containers call the model of the survey, so they read
    # its access (the key in the participants' box) and write the messages; deleting a participation takes them along
    "ai_chat_access": (R, "the model access of a survey with the element KI-Chat: address, model and key (encrypted)"),
    "ai_chat_turn": (RW, "the messages of the KI-Chat: written while the person chats, marked when the model did not "
                     "answer, counted for the limits, deleted with the participation"),
    "paper_page": (("SELECT", "DELETE"), "with it, the scans of that sheet go (paper.drop_scans, _drop_doubles)"),
}

# functions the participants' role may call (EXECUTE), with why; schema_migrate.grant_participant grants them
FUNCTIONS = {
    "participant_erase_response(bigint[], bigint[], text, text)": "deletes participations when the proof of the "
    "transaction fits them: deletion code, the browser's participation, the diary app's secret, a declined "
    "participation, a further live word (app/participant_erase.py)",
}

# table: why the participants' side never needs it
NOT_GRANTED = {
    "access_log": "the access log of researchers' and admins' actions on data",
    "account_job": "password reset requests of accounts",
    "account_supervisor": "supervisors of researchers' accounts",
    "account_type": "user types of accounts",
    "api_token": "tokens of the program access (/api/v1, app/api_tokens.py)",
    "idempotency_key": "first answers of writing program calls with an Idempotency-Key (app/api_tokens.py)",
    "oauth_client": "programs registered for OAuth 2.1 (app/oauth.py)",
    "oauth_code": "codes of OAuth 2.1 (app/oauth.py)",
    "oauth_domain": "domains whose programs may sign in through a metadata document, kept by site admins "
                    "(app/oauth_clients.py)",
    "webhook": "notifications of programs; the participants' side leaves only the event (survey.webhooks_on)",
    "ai_access": "researchers' own AI keys",
    "ai_call": "AI requests of researchers",
    "ai_usage": "AI use per person and day",
    "auth_token": "one-time links of accounts",
    "blog_image": "the public blog, served by the researchers' side",
    "blog_post": "the public blog, served by the researchers' side",
    "blog_slug": "the public blog, served by the researchers' side",
    "construct_citation": "the construct toolbox of researchers",
    "construct_group_share": "sharing of linked elements between researchers",
    "construct_pick": "researchers' favourite constructs",
    "construct_share": "sharing of linked elements between researchers",
    "construct_shortlist": "the editor's quick box of recommended constructs",
    "construct_submission": "submissions to the construct toolbox and their review",
    "contact": "researchers invited recently",
    "coscine_connection": "researchers' Coscine tokens",
    "deleted_account": "numbers of deleted accounts",
    "design": "saved designs of researchers (the survey's own look is survey_theme)",
    "design_editor": "who may change a shared design",
    "design_group_share": "designs shared with a group",
    "design_share": "designs shared with a person",
    "edit_mark": "who edits which part of a draft",
    "edit_step": "undo and redo of the editor",
    "experiment_grant": "experimental features switched on for researchers",
    "sem_version": "versions of the structural equation model on the results page of researchers",
    "group_join_link": "join links of researchers' groups",
    "id_floor": "highest ids of deleted surveys, blocks and questions: written when researchers delete (participations: on SQLite only)",
    "interviewer_access": "interviewer links of the interview guide (researchers' side)",
    "coding_project": "analyses of interview transcripts (researchers' side)",
    "coding_category": "category systems of those analyses (researchers' side)",
    "coding_event": "history of those analyses (researchers' side)",
    "coding_member": "members of those analyses (researchers' side)",
    "coding_memo": "memos of those analyses (researchers' side)",
    "coding_key": "keys 1 to 9 of the coders in those analyses (researchers' side)",
    "login_session": "researchers' sign-ins per browser",
    "passkey": "researchers' passkeys for signing in (app/passkeys.py)",
    "researcher_activity": "active sign-in sessions of researchers per hour (Administration > Befragungen)",
    "tool_use": "calls of the AI agents' tools per day and tool (Administration > KI-Nutzung)",
    "member_invite": "invitations of researchers to surveys and groups",
    "find_count": "counts of the researchers' function search per organisation (app/find.py)",
    "org_alias": "numbers of hidden names in organisations, shown on researchers' pages only",
    "org_deletion": "accounts marked for deletion by organisation admins",
    "paper_run": "print runs of paper questionnaires, made by researchers",
    "research_project": "research projects in AInstein",
    "response_pool_revision": "former data-pool revisions, no longer written (since response_revision)",
    "seal_anchor": "DFN timestamps, fetched by the housekeeping",
    "seal_status": "the last check of a seal chain, by the housekeeping",
    "sign_in_grant": "accounts allowed to sign in",
    "sign_in_orcid": "ORCID iDs allowed to sign in",
    "sign_in_wait": "former waiting list of sign-ups, no longer read (dropped after 0107)",
    "org_found_link": "founding links of new organisations, made by site admins",
    "org_join_use": "who joined an organisation with which join link, seen by its admins",
    "org_seat_request": "requests of organisation admins for more places, decided by site admins",
    "sign_up_link": "registration links of the platform, made by site admins",
    "site_setting": "settings of the platform from the administration",
    "survey_hide": "surveys hidden from a researcher's list",
    "survey_pin": "surveys pinned on a researcher's start page",
    "translation_mark": "the editor's translation state",
    "trashed_item": "the editor's bin of deleted questions",
    "workgroup": "researchers' work groups",
    "zenodo_connection": "researchers' Zenodo tokens",
    "update_request": "requests of platform admins to the server's update service",
    "update_run": "the protocol of updates of the platform",
}


def columns(table, verb="SELECT"):
    """The columns of a privilege granted for some columns only ("SELECT (a, b)", "UPDATE (a)"), else None (all of
    them, or the privilege is not granted at all: allowed() decides that)."""
    for privilege in GRANTS.get(table, ((), ""))[0]:
        if privilege.startswith(verb + " ("):
            return {c.strip() for c in privilege[len(verb) + 2:-1].split(",")}
    return None


def allowed(table):
    """The privileges the participants' role has on `table` (an empty tuple when it is closed)."""
    return tuple(p.split(" ")[0] for p in GRANTS.get(table, ((), ""))[0])


# What the participants' role must never have: checked when a participants' container starts with
# PARTICIPANT_ROLE_CHECK (deploy/docker sets it once PARTICIPANT_DB_USER is in the .env). A container that came up
# with the researchers' role by mistake (a wrong .env, a URL left over) then stops instead of answering.
FORBIDDEN = (
    ("column", "user_login", "password_hash", "SELECT"),
    ("table", "user_login", None, "UPDATE"),
    ("table", "survey_member", None, "INSERT"),
    ("table", "survey", None, "UPDATE"),   # only the columns of GRANTS["survey"], never the whole row
    ("column", "survey", "flow", "UPDATE"),
    ("column", "survey", "data_pool", "UPDATE"),
    ("table", "response", None, "DELETE"),  # participations go through participant_erase_response only
    ("table", "access_log", None, "SELECT"),
    ("column", "survey_invite", "email", "SELECT"),  # the address list: only the columns of GRANTS["survey_invite"]
    ("column", "survey", "codings", "UPDATE"),
    ("column", "background_job", "origin", "INSERT"),  # the queues: the role a row comes from notes itself
    ("column", "mail_outbox", "origin", "INSERT"),
    ("column", "participant_cleanup", "origin", "INSERT"),
)


def role_problem(connection):
    """None when the database role of `connection` (PostgreSQL) is the participants' restricted one, else what it may
    that it must not."""
    from sqlalchemy import text

    found = []
    for function in sorted(FUNCTIONS):  # what it must be able to do: without it no participation could be deleted
        ok = connection.execute(text("SELECT to_regprocedure(:f) IS NOT NULL AND "
                                     "has_function_privilege(current_user, to_regprocedure(:f), 'EXECUTE')"),
                                {"f": f"public.{function}"}).scalar()
        if not ok:
            found.append(f"has no EXECUTE on {function.split('(')[0]}")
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
    return f"the database role {user!r} {', '.join(found)}: not the participants' restricted role"
