"""Every blueprint, with the names its templates use (Jinja globals), and the add-on modules.

One step of create_app (app/__init__.py), which calls the steps in their order."""
from flask import g

from app.extensions import db


def install(app):
    from app.admin import pages as admin_pages
    from app.admin import background as admin_background  # noqa: F401 - its page joins the blueprint of base
    from app import auth_page
    from app import constructs_page
    from app import dashboard
    from app import editor
    from app import element_types
    from app import element_types_page
    from app import feedback
    from app import feedback_page
    from app import media
    from app import participate
    from app import participate_page
    from app import public
    from app import samplesize
    from app import samplesize_page
    from app import seal
    from app import surveys
    from app import terms
    from app import terms_page
    from app import translations
    from app import translations_page
    from app import wizard
    from app import wizard_page
    from app import zenodo_auth
    from app import zenodo_auth_page

    app.register_blueprint(public.bp)
    from app import blog

    app.register_blueprint(blog.bp)  # the news page /blog and its administration (blog-konzept.md)
    app.register_blueprint(auth_page.bp)
    app.register_blueprint(dashboard.bp)
    app.register_blueprint(constructs_page.bp)
    app.register_blueprint(element_types_page.bp)  # the overview of all element types (concept of 2026-10-08)
    app.register_blueprint(terms_page.bp)
    app.register_blueprint(feedback_page.bp)
    app.register_blueprint(admin_pages.bp)
    from app import designs
    from app import designs_page

    app.register_blueprint(designs_page.bp)
    from app import geo

    app.register_blueprint(geo.bp)
    from app import compute
    from app import compute_page

    app.register_blueprint(compute_page.bp)  # Rechenknecht reports (off without COMPUTE_URL and COMPUTE_SECRET)
    app.jinja_env.globals.update(designs_for=designs.available, design_may_edit=designs.may_edit)
    from app.variable_names import VARIABLE_PATTERN

    app.jinja_env.globals.update(variable_name_pattern=VARIABLE_PATTERN)
    from app import org_designs

    app.jinja_env.globals.update(org_designs_for=org_designs.for_user)
    from app.panel import entry as panel_mod

    app.jinja_env.globals.update(panel_outcome_help=panel_mod.outcome_help)  # "Was bedeuten die Status?"
    from app import groups, groups_page

    app.register_blueprint(groups_page.bp)
    app.jinja_env.globals.update(groups_in_nav=groups.in_nav, groups_of=groups.of, group_label=groups.label)
    from app import names, org_admin, orgs

    app.register_blueprint(org_admin.bp)  # "Verwaltung" of an organisation's admins (stage 3)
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
    from app import twofactor as twofactor_rules

    # a site admin's rights on an ordinary page: with the second factor while ADMIN_TOTP is on (twofactor.admin_rights)
    app.jinja_env.globals.update(admin_rights=twofactor_rules.admin_rights)
    from app import accounts_page

    from app.models import is_orcid

    app.register_blueprint(accounts_page.bp)
    from app import twofactor
    from app import twofactor_page

    app.register_blueprint(twofactor_page.bp)
    from app import passkeys
    from app import passkeys_page

    app.register_blueprint(passkeys_page.bp)  # signing in with a passkey (WebAuthn), a third way besides ORCID and password
    app.jinja_env.globals.update(passkey_offered=passkeys.offered)  # pages offer "Mit Passkey bestätigen"
    from app import invites
    from app import invites_page

    app.register_blueprint(invites_page.bp)  # invitations by e-mail address (mail on only)
    app.jinja_env.globals["open_invites"] = invites.open_for
    app.jinja_env.globals["invite_refusal"] = invites.invite_refusal  # "Per E-Mail einladen" or why not (_people.html)
    app.jinja_env.globals["invite_days"] = invites.INVITE_DAYS
    from app import invite_links
    from app import invite_links_page

    app.register_blueprint(invite_links_page.bp)  # personal links for several people at once (Ralf 2026-11-20)
    app.jinja_env.globals["invite_links"] = invite_links
    from app import joinlinks
    from app import joinlinks_page

    app.register_blueprint(joinlinks_page.bp)  # links to join a group (gruppen-freischaltung-konzept.md)
    from app import signup_links
    from app import signup_links_page

    app.register_blueprint(signup_links_page.bp)  # registration links of the platform (app/signup_links.py)
    from app import org_links
    from app import org_links_page

    app.register_blueprint(org_links_page.bp)  # founding links of new organisations (app/org_links.py)
    from app import bulk_invites

    app.register_blueprint(bulk_invites.bp)  # lists of addresses for a course (konzept-nutzertypen-2026-10-15.md)
    from app import survey_invites
    from app import survey_invites_page

    app.register_blueprint(survey_invites_page.bp)  # invitation mails to participants (mail on only)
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
    app.register_blueprint(samplesize_page.bp)
    app.register_blueprint(wizard_page.bp)
    app.register_blueprint(surveys.bp)
    app.register_blueprint(surveys.cron_bp)
    from app import data_access
    from app import data_access_page

    app.register_blueprint(data_access_page.bp)  # read tokens for R and Python (export page)
    from app import agent_access, mcp
    from app import agent_access_page

    app.register_blueprint(agent_access_page.bp)  # tokens of the AI agent interface (page "Konto")
    app.register_blueprint(mcp.bp)  # the MCP endpoint for AI agents (experimental "agent")
    app.register_blueprint(editor.bp)
    app.register_blueprint(editor.share_bp)
    from app import quota_views  # its routes hang on the flow blueprint; the share links have their own

    app.register_blueprint(editor.flow_bp)
    app.register_blueprint(quota_views.share_bp)
    from app import boards

    app.register_blueprint(boards.bp)
    app.register_blueprint(boards.share_bp)
    from app import monitoring_feed
    from app import monitoring_feed_page

    app.register_blueprint(monitoring_feed_page.bp)  # counts of the last seven days for the operators' monitoring, by token
    app.register_blueprint(translations_page.bp)
    from app import media_page

    app.register_blueprint(media_page.bp)  # /media: the files of a survey (app/media.py stores them)
    app.register_blueprint(participate_page.bp)
    app.register_blueprint(zenodo_auth_page.bp)
    from app import coscine
    from app import coscine_page

    app.register_blueprint(coscine_page.bp)  # experimental (app/experimental.py)
    app.jinja_env.globals.update(coscine_connected=lambda user: coscine.connection(user) is not None,
                                 coscine_handle=coscine.handle_url, coscine_auto_label=coscine.auto_label,
                                 coscine_space_warn=coscine.SPACE_WARN, coscine_day=coscine.day_of)
    from app import slack_actions

    app.register_blueprint(slack_actions.bp)
    from app import live

    app.register_blueprint(live.bp)
    app.register_blueprint(live.public_bp)
    from app.interview import pages as interview_pages

    app.register_blueprint(interview_pages.bp)
    from app.diary import api as diary_api
    from app.diary import api_page as diary_api_page
    from app.diary import pages as diary_pages

    app.register_blueprint(diary_pages.bp)
    app.register_blueprint(diary_api_page.bp)
    from app import ai_chat
    from app import ai_chat_page

    app.register_blueprint(ai_chat_page.bp)  # the model access of a survey with the element "KI-Chat"
    ai_chat.keep_with_responses()
    from app.interview import ai as interview_ai

    app.register_blueprint(interview_ai.bp)
    from app.diary import ai as diary_ai

    app.register_blueprint(diary_ai.bp)  # the AI assistant of a diary survey (design, moment questions, check)
    from app.interview import data_page as interview_data_page

    app.register_blueprint(interview_data_page.bp)
    from app.interview import results_page as interview_results_page

    app.register_blueprint(interview_results_page.bp)
    from app.interview import audio_page as interview_audio_page

    app.register_blueprint(interview_audio_page.bp)
    from app.interview import transcribe_page as interview_transcribe_page

    app.register_blueprint(interview_transcribe_page.bp)
    from app.interview import search_page as interview_search_page

    app.register_blueprint(interview_search_page.bp)
    from app.interview import summaries as interview_summaries

    app.register_blueprint(interview_summaries.bp)
    from app.interview import remote as interview_remote

    app.register_blueprint(interview_remote.bp)
    from app.interview import screen_page as interview_screen_page  # the interviewee's own screen for tasks, experimental

    app.register_blueprint(interview_screen_page.bp)
    app.register_blueprint(interview_screen_page.public_bp)
    from app.interview import offline_page as interview_offline_page  # interviews without a network

    app.register_blueprint(interview_offline_page.bp)
    from app import interviewer_page

    app.register_blueprint(interviewer_page.bp)  # links for interviewers without an account
    from app.transcript_coding import pages as transcript_coding_pages
    from app.transcript_coding import ai_page as transcript_coding_ai_page
    from app.transcript_coding import double_page as transcript_coding_double_page
    from app.transcript_coding import export as transcript_coding_export
    from app.transcript_coding import links as transcript_coding_links
    from app.transcript_coding import live as transcript_coding_live
    from app.transcript_coding import memos_page as transcript_coding_memos_page
    from app.transcript_coding import review_page as transcript_coding_review_page
    from app.transcript_coding import search as transcript_coding_search
    from app.transcript_coding import view_page as transcript_coding_view_page  # noqa: F401  coding transcripts, experimental; the links' and the view's routes join its blueprint

    app.register_blueprint(transcript_coding_pages.bp)
    from app import ainstein

    app.register_blueprint(ainstein.bp)  # experimental (app/experimental.py)
    from app import learning
    from app import learning_page

    app.register_blueprint(learning_page.bp)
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
    from app import study_plan_page, study_templates  # the templates add their route to the plan's blueprint

    app.register_blueprint(study_plan_page.bp)
    from app import waves
    from app import waves_page

    app.register_blueprint(waves_page.bp)  # waves of a longitudinal design: set on the plan's page, merged on the Export page
    from app import coding, coding_page

    app.register_blueprint(coding_page.bp)  # categorising open answers: opened from the results page
    from app import paper
    from app import paper_page

    app.register_blueprint(paper_page.bp)  # paper questionnaires: print, scan, take over (experimental)
    app.jinja_env.globals.update(paper_review_choices=paper.review_choices, paper_keep_choices=paper.keep_choices,
                                 paper_why=paper.why_label)
    app.jinja_env.globals["coding_check"] = coding.coding_check  # the second coder does not see the categories
    app.jinja_env.globals["coding"] = coding  # the button "Kategorisieren" and the categories on the results page
    from app import ai_access, ai_access_page

    app.register_blueprint(ai_access_page.bp)  # the page "KI-Nutzung" with the own AI key
    ai_access.init_app(app)  # generative AI off: the pages that are AI as a whole say so
    app.jinja_env.globals["ai_access_shown"] = ai_access.shown  # "KI: eigener Zugang (…)" at the AI functions
    app.jinja_env.globals["ai_recipient"] = ai_access.recipient  # "… geht an OpenAI" or the own provider
    app.jinja_env.globals["ai_on"] = ai_access.ai_on  # the switch on "KI-Nutzung": off, no AI function shows (E4)
    from app import ai_fetch

    ai_fetch.init_app(app)  # AI calls of the page's script: limit dialog and errors at the button, no banner
    from app import demo_webapp

    app.register_blueprint(demo_webapp.bp)  # weather demo of an external section
    from app import handbook
    from app import handbook_page

    app.register_blueprint(handbook_page.bp)  # the handbook under /docs/, reached by the book in the header
    from app import plugins

    plugins.load(app)  # installed add-on modules (app/plugins.py): their pages, features and buttons
    # "Hilfe zu dieser Seite": the tab notes itself, the header links its section (UI/UX audit 2026-10-16, 17)
