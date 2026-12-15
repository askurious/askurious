"""Every blueprint, with the names its templates use (Jinja globals), and the add-on modules.

One step of create_app (app/__init__.py), which calls the steps in their order."""
import os

from flask import g

from app.extensions import db
from app import dummy  # noqa: F401  its kind of background work, dummy_run (agents, MCP round 2, E5): both sides
from app import api_queries  # noqa: F401  its kind of background work, results_summary (MCP round 2, E6): both sides
from app import agent_tools  # noqa: F401  its kind of background work, agent_data (large data sets for MCP): both sides


# the stand-ins of the researchers' paths in a container of the participants (E8), written by
# `python tests/platform/test_participant_side.py --update`
RESEARCHER_RULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "researcher_rules.json")


def participant_only(app):
    """A container of the participants (SIDE=participant) loads the blueprints of its side only (architecture review
    2026-11-29, E8): the researchers' pages are neither imported nor answered there, which hosts.guard already made
    sure of (404, the landing and legal pages move to the main address)."""
    from app import hosts

    return app.config.get("SIDE") == hosts.PARTICIPANT


def interviewer_only(app):
    """A container of the interviewers without an account (SIDE=interviewer, app/hosts.py) loads, of the researchers'
    blueprints, only those with a page a link may open (hosts.LINK_BLUEPRINTS)."""
    from app import hosts

    return app.config.get("SIDE") == hosts.INTERVIEWER


def one_side(app):
    """This container does not load every page of the researchers (participant_only or interviewer_only)."""
    return participant_only(app) or interviewer_only(app)


def _stands_in(app, name):
    from app import hosts

    if name == "public" or hosts.BLUEPRINT_SIDES.get(name) != hosts.RESEARCHER:
        return False
    return participant_only(app) or (interviewer_only(app) and name not in hosts.LINK_BLUEPRINTS)


def _blueprint(app, name, module, attr="bp", joins=()):
    """Register the blueprint `name` (module.attr), after the modules whose routes join it; in a container of the
    participants or of the interviewers a blueprint of the researchers it does not answer only gets stand-ins of its
    paths (_stand_ins)."""
    import importlib

    if _stands_in(app, name):
        _stand_ins(app, name)
        return
    for part in joins:
        importlib.import_module(part)
    blueprint = getattr(importlib.import_module(module), attr)
    if blueprint.name != name:
        raise RuntimeError(f"{module}.{attr} is the blueprint {blueprint.name!r}, not {name!r}")
    app.register_blueprint(blueprint)


def _away(**values):
    """The view of a researchers' path in a container of the participants: never reached, hosts.guard answers first."""
    from flask import abort

    abort(404)


_RULES = {}


def _stand_ins(app, name):
    """The paths of a researchers' blueprint, so that url_for builds a link to the main address (hosts.url_for) and
    hosts.guard sees which side a path belongs to, without the blueprint's code."""
    import json

    if not _RULES:
        with open(RESEARCHER_RULES, encoding="utf-8") as f:  # storage: local (a file of the code)
            _RULES.update(json.load(f))
    for rule, endpoint, methods, defaults, strict, redirect_to in _RULES.get(name, ()):
        app.add_url_rule(rule, endpoint=endpoint, view_func=_away, methods=methods, defaults=defaults or None,
                         strict_slashes=strict, redirect_to=redirect_to)


def install(app):
    from app import seal

    _blueprint(app, "public", "app.public")

    _blueprint(app, "blog", "app.blog_page")  # the news page /blog and its administration (blog-konzept.md)
    _blueprint(app, "auth", "app.auth_page")
    _blueprint(app, "dashboard", "app.dashboard")
    _blueprint(app, "constructs", "app.constructs_page")
    _blueprint(app, "element_types", "app.element_types_page")  # the overview of all element types (concept of 2026-10-08)
    _blueprint(app, "terms", "app.terms_page")
    _blueprint(app, "feedback", "app.feedback_page")
    _blueprint(app, "admin", "app.admin.pages", joins=("app.admin.background", "app.admin.oauth_page"))
    from app import designs

    _blueprint(app, "designs", "app.designs_page")

    _blueprint(app, "geo", "app.geo")

    _blueprint(app, "compute", "app.compute_page")  # Rechenknecht reports (off without COMPUTE_URL and COMPUTE_SECRET)
    app.jinja_env.globals.update(designs_for=designs.available, design_may_edit=designs.may_edit)
    from app.variable_names import VARIABLE_PATTERN

    app.jinja_env.globals.update(variable_name_pattern=VARIABLE_PATTERN)
    from app import org_designs

    app.jinja_env.globals.update(org_designs_for=org_designs.for_user)
    from app.panel import entry as panel_mod

    app.jinja_env.globals.update(panel_outcome_help=panel_mod.outcome_help)  # "Was bedeuten die Status?"
    from app import groups

    _blueprint(app, "groups", "app.groups_page")
    app.jinja_env.globals.update(groups_in_nav=groups.in_nav, groups_of=groups.of, group_label=groups.label)
    from app import names, orgs

    _blueprint(app, "org", "app.org_admin_page")  # "Verwaltung" of an organisation's admins (stage 3)
    # organisations (app/orgs.py): shown only once there is more than one (A24)
    app.jinja_env.globals.update(org_several=orgs.several, org_get=orgs.get, org_of=orgs.of, org_label=orgs.label,
                                 orgs_creatable=orgs.creatable, org_is_admin=orgs.is_admin_of,
                                 orgs_administered=orgs.administered, org_for_new=orgs.for_new,
                                 org_display_name=orgs.display_name, org_name_of=orgs.name_of,
                                 orgs_creatable_all=lambda: orgs.all_orgs(guests=False),
                                 org_affiliation=orgs.affiliation_of,
                                 invite_scopes=orgs.SCOPES, invite_scope_label=orgs.scope_label,
                                 platform_scope=orgs.platform_scope, scope_of=orgs.scope_of,
                                 open_from_outside=orgs.open_from_outside,
                                 names_modes=names.MODES, names_mode_label=names.mode_label, names_hide=names.hides,
                                 name_hidden=names.is_hidden, orcid_hidden=names.orcid_hidden,
                                 person_name_of=names.of_id, names_own_note=names.own_note,
                                 org_short=orgs.short_of,
                                 org_logo_for=lambda survey: __import__("app.theme", fromlist=["x"]).org_logo(orgs.of(survey)))
    from app import access as access_rules

    app.jinja_env.globals.update(showcase_only=access_rules.showcase_only)  # an example survey seen only as one
    from app import retention

    # the retention periods in the closing list of "Datenerhebung" (surveys/_status.html; UI/UX audit 2026-10-16, 2)
    app.jinja_env.globals.update(retention_of=retention.of, retention_label=retention.label)
    # duplicating in the menu "⋯" of a survey (surveys/_survey_menu.html) only with the right to create surveys
    app.jinja_env.globals["may_create_surveys"] = lambda user: __import__("app.auth", fromlist=["x"]).may_create_surveys(user)
    from app import kind_access

    def _kind_sees(kind, user=None):
        from flask_login import current_user

        return kind_access.sees(user or current_user, kind)

    # the survey types this person sees (app/kind_access.py): help sections, header areas
    app.jinja_env.globals.update(kind_sees=_kind_sees, kind_label=kind_access.label, kind_level_label=kind_access.level_label,
                                 kind_keys=kind_access.KINDS, kind_level_of=kind_access.level,
                                 kind_levels_mine=lambda: kind_access.levels(__import__("flask_login").current_user),
                                 kind_rank=lambda level: kind_access._RANK.get(level, 0),
                                 # "Anlegen" for a type: duplicating a survey of it (dashboard, menu "⋯")
                                 kind_creates=lambda kind: kind_access.may_create(__import__("flask_login").current_user, kind))
    from app import account_types

    # user types with a period (app/account_types.py): lists in the administration, the hint before the end (N11)
    app.jinja_env.globals.update(account_type_options=lambda org_id=None: account_types.all_types(hidden=False,
                                                                                                    org_id=org_id),
                                 account_type_name=account_types.name, period_describe=account_types.describe,
                                 course_spec=account_types.course_spec,
                                 account_type_get=lambda type_id: account_types.get(type_id),
                                 expiry_notice=lambda: account_types.notice_for(__import__("flask_login").current_user))
    from app import twofactor_web as twofactor_rules_web

    # a site admin's rights on an ordinary page: with the second factor while ADMIN_TOTP is on (twofactor.admin_rights)
    app.jinja_env.globals.update(admin_rights=twofactor_rules_web.admin_rights)

    from app.models import is_orcid

    _blueprint(app, "accounts", "app.accounts_page")

    _blueprint(app, "twofactor", "app.twofactor_page")
    from app import passkeys

    _blueprint(app, "passkeys", "app.passkeys_page")  # signing in with a passkey (WebAuthn), a third way besides ORCID and password
    app.jinja_env.globals.update(passkey_offered=passkeys.offered)  # pages offer "Mit Passkey bestätigen"
    from app import invites

    _blueprint(app, "invites", "app.invites_page")  # invitations by e-mail address (mail on only)
    app.jinja_env.globals["open_invites"] = invites.open_for
    app.jinja_env.globals["invite_refusal"] = invites.invite_refusal  # "Per E-Mail einladen" or why not (_people.html)
    app.jinja_env.globals["invite_days"] = invites.INVITE_DAYS
    from app import invite_links

    _blueprint(app, "invite_links", "app.invite_links_page")  # personal links for several people at once (Ralf 2026-11-20)
    app.jinja_env.globals["invite_links"] = invite_links

    _blueprint(app, "joinlinks", "app.joinlinks_page")  # links to join a group (gruppen-freischaltung-konzept.md)

    _blueprint(app, "signup_links", "app.signup_links_page")  # registration links of the platform (app/signup_links.py)

    _blueprint(app, "org_links", "app.org_links_page")  # founding links of new organisations (app/org_links.py)

    _blueprint(app, "bulk_invites", "app.bulk_invites")  # lists of addresses for a course (konzept-nutzertypen-2026-10-15.md)
    from app import survey_invites

    _blueprint(app, "survey_invites", "app.survey_invites_page")  # invitation mails to participants (mail on only)
    app.jinja_env.globals.update(invitations_on=survey_invites.may_use, invitation_state=survey_invites.state)
    app.jinja_env.globals["is_orcid"] = is_orcid
    from app import mail

    app.jinja_env.globals["mail_enabled"] = mail.enabled  # off: no page shows a mail function (app/mail.py)

    def orcid_has_account(orcid):
        """True when someone signed in here with this ORCID iD (only ORCID sign-in gives an account an iD as key):
        _macros.orcid_link shows other iDs as "unauthenticated" (ORCID display guidelines). Once per iD and request."""
        from app.models import User

        if not orcid:
            return False  # an empty key names no account (orgs.display_name, 2026-10-19)
        known = g.setdefault("orcid_accounts", {})
        if orcid not in known:
            known[orcid] = db.session.scalar(db.select(User.id).filter(User.orcid == orcid, User.pending.is_(False))
                                             .limit(1)) is not None
        return known[orcid]

    app.jinja_env.globals["orcid_has_account"] = orcid_has_account

    def once(name):
        """True the first time a page asks for `name` in this request: script tags that several parts of a page
        need (Leaflet and the map scripts of every map on the results page) are written once (code review
        2026-10-07, F9)."""
        written = g.setdefault("written_once", set())
        if name in written:
            return False
        written.add(name)
        return True

    app.jinja_env.globals["once"] = once
    _blueprint(app, "samplesize", "app.samplesize_page")
    _blueprint(app, "wizard", "app.wizard_page")
    # "Datensatz ansehen" (app/surveys/dataset.py) joins here, not in app/surveys/__init__.py: no module of the export
    # reaches it, so it stays out of the import cycles (tests/platform/test_import_cycles.py)
    _blueprint(app, "surveys", "app.surveys", joins=("app.surveys.dataset",))
    _blueprint(app, "cron", "app.surveys", "cron_bp")

    _blueprint(app, "data_access", "app.data_access_page")  # read tokens for R and Python (export page)

    _blueprint(app, "api_tokens", "app.api_tokens_page")  # tokens of the program access (page "Konto")
    _blueprint(app, "webhooks", "app.webhooks_page")  # notifications of programs, per survey (export page)
    _blueprint(app, "oauth", "app.oauth_page")  # programs registered for OAuth 2.1 (app/oauth.py)
    _blueprint(app, "mcp", "app.mcp")  # the MCP endpoint for AI agents (for everyone)
    # the public interface /api/v1 for programs (app/api/, api-konzept.md): its parts hang their routes on it
    _blueprint(app, "api", "app.api.base", joins=("app.api.me_page", "app.api.surveys_page", "app.api.data_page",
                                                  "app.api.interviews_page", "app.api.drafts_page",
                                                  "app.api.monitoring_page",
                                                  "app.api.spec_page", "app.api.tools_page"))
    _blueprint(app, "editor", "app.editor")
    _blueprint(app, "preview_share", "app.editor", "share_bp")

    _blueprint(app, "flow_page", "app.editor", "flow_bp", joins=("app.quota_views",))  # quota_views: its routes hang on it
    _blueprint(app, "quota_share", "app.quota_views", "share_bp")

    _blueprint(app, "boards", "app.boards")
    _blueprint(app, "board_share", "app.boards", "share_bp")

    _blueprint(app, "monitoring_feed", "app.monitoring_feed_page")  # counts of the last seven days for the operators' monitoring, by token
    _blueprint(app, "translations", "app.translations_page")

    _blueprint(app, "media", "app.media_page")  # /media: the files of a survey (app/media.py stores them)
    _blueprint(app, "participate", "app.participate_page")
    _blueprint(app, "zenodo_auth", "app.zenodo_auth_page")
    from app import coscine

    _blueprint(app, "coscine", "app.coscine_page")  # experimental (app/experimental.py)
    app.jinja_env.globals.update(coscine_connected=lambda user: coscine.connection(user) is not None,
                                 coscine_handle=coscine.handle_url, coscine_auto_label=coscine.auto_label,
                                 coscine_space_warn=coscine.SPACE_WARN, coscine_day=coscine.day_of)

    _blueprint(app, "slack", "app.slack_actions")

    _blueprint(app, "live", "app.live")
    _blueprint(app, "live_public", "app.live", "public_bp")

    _blueprint(app, "interview", "app.interview.pages")

    _blueprint(app, "diary", "app.diary.pages")
    _blueprint(app, "diary_api", "app.diary.api_page")
    from app import ai_chat

    _blueprint(app, "ai_chat", "app.ai_chat_page")  # the model access of a survey with the element "KI-Chat"
    ai_chat.keep_with_responses()

    _blueprint(app, "interview_ai", "app.interview.ai_page")

    _blueprint(app, "diary_ai", "app.diary.ai_page")  # the AI assistant of a diary survey (design, moment questions, check)

    _blueprint(app, "interview_data", "app.interview.data_page")

    _blueprint(app, "interview_results", "app.interview.results_page")

    _blueprint(app, "interview_audio", "app.interview.audio_page")

    _blueprint(app, "interview_transcribe", "app.interview.transcribe_page")

    _blueprint(app, "interview_search", "app.interview.search_page")

    _blueprint(app, "interview_summaries", "app.interview.summaries")

    _blueprint(app, "interview_remote", "app.interview.remote")

    _blueprint(app, "interview_screen", "app.interview.screen_page")
    _blueprint(app, "interview_screen_public", "app.interview.screen_page", "public_bp")

    _blueprint(app, "interview_offline", "app.interview.offline_page")

    _blueprint(app, "interviewer", "app.interviewer_page")  # links for interviewers without an account

    _blueprint(app, "transcript_coding", "app.transcript_coding.pages",  # coding transcripts, experimental
               joins=tuple(f"app.transcript_coding.{part}" for part in (
                   "ai_page", "double_page", "export_page", "links", "live", "memos_page", "review_page", "search", "view_page")))

    _blueprint(app, "ainstein", "app.ainstein_page")  # experimental (app/experimental.py)
    from app import learning

    _blueprint(app, "learning", "app.learning_page")
    app.jinja_env.globals["learning"] = learning  # Lernhilfen: templates/_learn.html
    app.jinja_env.globals["learning_on"] = learning.on
    from app import apa

    from app.media import size as image_size

    from app.media import thumbnail_name

    app.jinja_env.globals["image_thumbnail"] = thumbnail_name
    app.jinja_env.globals["image_size"] = image_size  # width/height for <img>: no jumping while it loads
    app.jinja_env.globals["apa"] = apa  # sources in APA style: templates/_sources.html
    from app import quality

    app.jinja_env.globals["quality"] = quality  # its citations for the short references on "Qualitätssicherung"
    from app import display

    app.jinja_env.globals["display_attributes"] = display.attributes  # the look of these pages per person, base.html
    from app import brand as brand_mod

    app.jinja_env.globals["site"] = brand_mod.site  # the brand of the domain (data-site, start page; app/brand.py)
    brand_mod.install(app)  # "Askurious" written in a template: the name of the domain (M1, app/brand.py)
    app.jinja_env.globals["brand_status_url"] = brand_mod.status_url  # status.polltergeist.de under that brand
    from app.live import live_now

    app.jinja_env.globals["live_now"] = live_now  # status_badge: a live poll being presented "läuft" (W87)
    from app import lang

    # the language of these pages per person (German or English): de_en("Konto", "Account"), base.html's <html lang>
    app.jinja_env.globals.update(de_en=lang.de_en, de_en_n=lang.de_en_n, de_en_pick=lang.pick, ui_language=lang.current)
    app.jinja_env.globals["seal_problem"] = seal.problem_text  # a problem of the seal chain as a sentence (E10)

    _blueprint(app, "study_plan", "app.study_plan_page", joins=("app.study_templates",))  # the templates add their route

    _blueprint(app, "waves", "app.waves_page")  # waves of a longitudinal design: set on the plan's page, merged on the Export page
    from app import coding

    _blueprint(app, "coding", "app.coding_page",  # categorising open answers: opened from the results page; the
               joins=("app.coding_ai_page", "app.coding_check_page"))  # AI suggestions and the second coder join it
    from app import paper

    _blueprint(app, "paper", "app.paper_page")  # paper questionnaires: print, scan, take over (experimental)
    app.jinja_env.globals.update(paper_review_choices=paper.review_choices, paper_keep_choices=paper.keep_choices,
                                 paper_why=paper.why_label)
    app.jinja_env.globals["coding"] = coding  # the button "Kategorisieren", the categories on the results page and
    # coding.blind_for: the second coder does not see the categories
    from app import ai_access

    _blueprint(app, "ai_access", "app.ai_access_page")  # the page "KI-Nutzung" with the own AI key
    ai_access.init_app(app)  # generative AI off: the pages that are AI as a whole say so
    app.jinja_env.globals["ai_access_shown"] = ai_access.shown  # "KI: eigener Zugang (…)" at the AI functions
    app.jinja_env.globals["ai_recipient"] = ai_access.recipient  # "… geht an OpenAI" or the own provider
    app.jinja_env.globals["ai_on"] = ai_access.ai_on  # the switch on "KI-Nutzung": off, no AI function shows (E4)
    from app import ai_fetch

    ai_fetch.init_app(app)  # AI calls of the page's script: limit dialog and errors at the button, no banner

    _blueprint(app, "demo_webapp", "app.demo_webapp")  # weather demo of an external section

    _blueprint(app, "find", "app.find_page")  # the function search in the header (app/find.py)
    _blueprint(app, "handbook", "app.handbook_page")  # the handbook under /docs/, reached by the book in the header
    from app import plugins

    plugins.load(app)  # installed add-on modules (app/plugins.py): their pages, features and buttons
    # "Hilfe zu dieser Seite": the tab notes itself, the header links its section (UI/UX audit 2026-10-16, 17)
