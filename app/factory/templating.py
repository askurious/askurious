"""What the templates work with: further names, the filters for numbers and dates in the page language, the
texts and tool tips of the interface.

One step of create_app (app/__init__.py), which calls the steps in their order."""


def _round_filter(value, precision=0, method="common"):
    """Jinja's round, but "common" rounds half up (kaufmännisch): 12.5 -> 13. Returns a float like Jinja's."""
    import math

    from app import units

    if method == "ceil":
        return math.ceil(value * 10 ** precision) / 10 ** precision
    if method == "floor":
        return math.floor(value * 10 ** precision) / 10 ** precision
    rounded = units.round_half_up(value, precision)
    return float(rounded) if rounded is not None else value


def install(app):
    from app import page_helpers

    page_helpers.install(app)  # the names and filters the pages of both sides use (E8)
    from app import handbook
    from app import handbook_web
    from app import lang
    from app import study_plan
    from app import study_templates
    from app import timeutil

    app.jinja_env.globals.update(help_note=handbook.note_tab, help_url=handbook_web.help_url)
    app.jinja_env.globals["study_plan"] = study_plan  # the study plan: settings, wizard, editor, results
    from app import ddi

    app.jinja_env.globals["ddi"] = ddi  # what a data archive gets: the last step of the wizard
    from app import sample_model

    app.jinja_env.globals["sample_model"] = sample_model  # one sample model for every page (UI/UX audit 2026-10-07, S3)
    from app import item_source

    app.jinja_env.globals["item_source"] = item_source  # the source of a scale's items (user test 2026-10-27)
    from app import scale_default

    app.jinja_env.globals["scale_default"] = scale_default  # the standard of a survey's scales (user test 2026-10-27)
    from app import constructs as constructs_mod
    from app.wizard import DEMOGRAPHICS

    # names Askurious gives in both languages, for texts that name them (UI/UX audit 2026-10-07, W115)
    app.jinja_env.globals["seed_name"] = constructs_mod.seed_name
    from app import orgs as orgs_mod

    app.jinja_env.globals["org_name"] = orgs_mod.name  # the organisation of a construct of its own (app/org_constructs.py)
    app.jinja_env.globals["demographics_block"] = lambda: lang.pick(DEMOGRAPHICS)
    from app.sem import model as sem_model

    app.jinja_env.globals["sem_model"] = sem_model  # structural equation models (experimental): results page
    from app.sem import bootstrap as sem_bootstrap
    from app.sem import diagram as sem_diagram
    from app.sem import planning as sem_planning
    from app.sem import r_script as sem_r_script
    from app.sem import tables as sem_tables
    from app.sem import verdicts as sem_verdicts

    app.jinja_env.globals.update(sem_bootstrap=sem_bootstrap, sem_diagram=sem_diagram, sem_planning=sem_planning,
                                 sem_r_script=sem_r_script, sem_tables=sem_tables, sem_verdicts=sem_verdicts)
    from app.sem import versions as sem_versions

    app.jinja_env.globals["sem_versions"] = sem_versions  # versions of the model (model versions 2026-10-26)
    from app.panel import models as panel_models

    app.jinja_env.globals["panel_models"] = panel_models  # models over the waves: power of the hypotheses over time
    from app import plan_model

    app.jinja_env.globals["plan_model"] = plan_model  # the drawing of the model in the study plan (experimental)
    app.jinja_env.globals["study_templates"] = study_templates.TEMPLATES
    from app import methods_text

    app.jinja_env.globals["methods_text"] = methods_text  # the paragraph on exclusions (Qualitätssicherung)

    from jinja2 import pass_context

    from app import units

    # numbers and dates on the researchers' and admins' pages follow their page language (E11: 6 Oct 2026, 1,234.5,
    # 12%); participant templates, the participants' blueprints and everything outside a request stay as they were
    # (units.page_lang). |round, |fixed and |pct stay machine numbers: they also fill CSS widths and hidden fields
    @pass_context
    def _localdt(ctx, dt, with_time=True):
        return timeutil.fmt(dt, with_time, units.page_lang(ctx.name))

    @pass_context
    def _localdate(ctx, dt):
        return timeutil.fmt(dt, False, units.page_lang(ctx.name))

    @pass_context
    def _endday(ctx, end):  # a field end: the last day it covers, midnight at its end being the day before (FUNC-06)
        return timeutil.fmt_local(timeutil.last_day(end), False, units.page_lang(ctx.name))

    @pass_context
    def _walldt(ctx, loc, with_time=True):  # a datetime already in local time (snapshot names), W113
        return timeutil.fmt_local(loc, with_time, units.page_lang(ctx.name))

    @pass_context
    def _stat_num(ctx, value, places=2, lang=None, signed=False):
        return units.stat(value, places, lang or units.page_lang(ctx.name), signed)

    @pass_context
    def _p_bare(ctx, p):
        return units.p_bare(p, units.page_lang(ctx.name))

    @pass_context
    def _dec(ctx, value, places=2, signed=False):
        return units.decimal_text(value, places, signed, units.page_lang(ctx.name))

    @pass_context
    def _filesize(ctx, value):
        """A file size with the page's decimal mark: 3,9 MB or 3.9 MB (Jinja's filesizeformat writes 3.9 MB on every
        page, UI audit 2026-10-07, W92); steps of 1000 as filesizeformat."""
        size, unit = float(value or 0), 0
        while size >= 1000 and unit < 4:
            size, unit = size / 1000, unit + 1
        if not unit:
            return f"{int(size)} Bytes"
        return f"{units.decimal_text(size, 1, False, units.page_lang(ctx.name))} {('kB', 'MB', 'GB', 'TB')[unit - 1]}"

    @pass_context
    def _thousands(ctx, value):
        return units.whole_text(value, units.page_lang(ctx.name))

    @pass_context
    def _percent(ctx, share):
        return units.percent_text(share, units.page_lang(ctx.name))

    @pass_context
    def _percent0(ctx, share):
        return units.percent_text(share, units.page_lang(ctx.name), places=0)

    @pass_context
    def _pctsign(ctx, value):
        pre, suf = units.affixes("percent", lang=units.page_lang(ctx.name))
        return f"{pre}{value}{suf}"

    def _after_colon(text):
        from app import lang

        return text if not text or lang.english() else text[:1].upper() + text[1:]

    @pass_context
    def _tick_labels(ctx, values, signed=False, most=3):
        return units.tick_labels(values, signed, most, units.page_lang(ctx.name))

    app.jinja_env.filters["localdt"] = _localdt
    app.jinja_env.filters["localdate"] = _localdate
    app.jinja_env.filters["endday"] = _endday
    # a stored (UTC) end for a date field: the local day, YYYY-MM-DD (app/account_types.py)
    app.jinja_env.filters["localdate_iso"] = lambda dt: timeutil.to_local(dt).date().isoformat() if dt else ""
    app.jinja_env.filters["walldt"] = _walldt
    app.jinja_env.filters["localclock"] = timeutil.clock
    app.jinja_env.filters["pct"] = units.percent
    from app.hypotheses import note_html, sentence_html, verdict_class, verdict_label
    app.jinja_env.filters["hyp_verdict"] = verdict_label  # the verdict of a hypothesis in the page language
    app.jinja_env.filters["hyp_verdict_class"] = verdict_class
    app.jinja_env.filters["hyp_note"] = note_html  # notes of the hypotheses: only their subscripts as HTML (X1)
    app.jinja_env.filters["hyp_sentence"] = sentence_html  # their sentences: only i/sub/sup as HTML (C-01)
    # a share with its sign in the page language and one decimal: 12,5 % or 12.5% (results, dashboards, downloads)
    app.jinja_env.filters["percent"] = _percent
    app.jinja_env.filters["percent0"] = _percent0  # whole: progress and other shares of the operation, axis ticks
    # a number already in per cent (shown as it is) with the sign of the page language: 13 % or 13% (W111)
    app.jinja_env.filters["pctsign"] = _pctsign
    app.jinja_env.filters["dec"] = _dec  # fixed(places) with the page's decimal mark: 2,5 or 2.5
    app.jinja_env.filters["filesize"] = _filesize  # 3,9 MB or 3.9 MB
    app.jinja_env.filters["thousands"] = _thousands  # a whole number with the page's separators: 93.367 or 93,367
    # the first word after a colon in German starts with a capital ("Datenpool: Echte Teilnahmen"); English keeps
    # its lower case ("Data pool: real participations"), as British style does for a phrase (pre-test 2026-10-20, 12)
    app.jinja_env.filters["after_colon"] = _after_colon
    # numbers on every page round half up (kaufmännisch): Jinja's round rounds half to even (12.5 -> 12), and
    # "%.2f"|format does the same on the binary value; templates use |round and |fixed(places) instead
    app.jinja_env.filters["round"] = _round_filter
    app.jinja_env.filters["fixed"] = units.fixed
    app.jinja_env.globals["stat_num"] = _stat_num  # the num() of _macros.html: results page and researcher pages
    app.jinja_env.globals["p_places"] = units.p_places  # a p just below .05 does not read as .050
    app.jinja_env.globals["p_bare"] = _p_bare  # p in APA style, no leading zero, on every page (X61)
    from app.panel import entry as panel_mod

    # links per person by name, "Anna Schmidt (f9jpxr)", for whom may see names (UI/UX audit 2026-10-09, X56)
    app.jinja_env.globals["link_value"] = panel_mod.shown_value
    app.jinja_env.globals["quota_cell_label"] = panel_mod.cap_cell_label
    from app import results as results_mod

    from app import flow as flow_mod

    app.jinja_env.globals["flow_parts"] = flow_mod.parts  # the single conditions of an element "Bedingung"
    app.jinja_env.globals["level_colour"] = results_mod.level_colour  # stacked levels on the diverging scale (V55, S11)
    app.jinja_env.globals["diverging_colour"] = results_mod.diverging_colour
    app.jinja_env.globals["sequential_colour"] = results_mod.sequential_colour  # maps and heat maps (S11)
    from app.items import federal_state as _states

    app.jinja_env.globals["state_outline"] = _states.outline  # the results map of federal states without tiles (V58)
    from markupsafe import Markup as _Markup

    app.jinja_env.globals["bkg_credit"] = _Markup("© " + _states.BKG)  # dl-de/by-2-0 under outline maps
    app.jinja_env.globals["round_ticks"] = results_mod.round_ticks  # round values on an axis (W64)
    from app import design as design_mod

    app.jinja_env.globals["looks_ordered"] = design_mod.looks_ordered  # ordered answers measured as nominal (W66)
    app.jinja_env.globals["bar_top"] = results_mod.bar_top  # frequency bars scaled to the largest share (V57)
    from app.items.base import plain as _plain
    app.jinja_env.filters["plain"] = _plain  # a text without its formatting marks, for lists (UI audit 2026-10-12, U29)
    app.jinja_env.filters["by_count"] = results_mod.by_count  # nominal frequencies: most frequent first, "keine Angabe" last
    app.jinja_env.globals["tick_labels"] = _tick_labels
    from jinja2 import pass_context

    from app import ui_i18n

    @pass_context
    def _ui(ctx, de, en, lang=None, **values):
        """ui("Weiter", "Next"): platform text in the language of the page (app/ui_i18n.py)."""
        return ui_i18n.tr(lang or ctx.get("lang"), de, en, **values)

    app.jinja_env.globals["ui"] = _ui

    @pass_context
    def _tool(ctx, de, en, **values):
        """tool("Pflicht prüfen", "Check required"): a text of the preview's own controls (bar, comments, device
        stage, untranslated marks). The researcher reads them in their own language whatever the survey's language
        (Ralf, 2026-10-07); a test person on the phone link has no account and reads the survey's language."""
        if ctx.get("on_phone"):
            return ui_i18n.tr(ctx.get("lang"), de, en, **values)
        return lang.de_en(de, en, **values)

    @pass_context
    def _tool_attrs(ctx):
        """ lang and dir for an element holding tool() texts: the researcher's language, left to right."""
        from markupsafe import Markup

        if ctx.get("on_phone"):
            return Markup("")
        return Markup(' lang="{}" dir="ltr"').format(lang.current())

    app.jinja_env.globals["tool"] = _tool
    app.jinja_env.globals["tool_attrs"] = _tool_attrs

    @pass_context
    def _text_attrs(ctx, item, key, *path):
        """ lang="de" dir="auto" on a text of an element that falls back to the default language (W45, S9); in the
        preview with "Unübersetzte markieren" also data-untranslated, which the preview marks as not translated."""
        from markupsafe import Markup

        lang = ctx.get("lang")
        if not lang or item is None or lang == item.block.survey.default_language:
            return Markup("")
        source = item.text_lang(key, lang, *path)
        if ui_i18n.html_lang(source) == ui_i18n.html_lang(lang):
            return Markup("")
        mark = ""
        if ctx.get("preview") and ctx.get("mark_untranslated"):
            mark = Markup(' data-untranslated="{}"').format(_tool(ctx, "noch nicht übersetzt", "not translated yet"))
        return Markup(' lang="{}" dir="auto"').format(ui_i18n.html_lang(source)) + mark

    app.jinja_env.globals["text_attrs"] = _text_attrs
    app.jinja_env.globals["ui_texts_js"] = ui_i18n.for_js
    app.jinja_env.globals["html_lang"] = ui_i18n.html_lang
    app.jinja_env.globals["html_dir"] = ui_i18n.html_dir
    from app import tempo

    app.jinja_env.globals["tempo"] = tempo
    from app import experimental

    app.jinja_env.globals["experimental"] = experimental.enabled  # experimental features (switched on by site admins)
    app.jinja_env.globals["experimental_on"] = experimental.active
    from app import vignettes

    app.jinja_env.globals["vignettes_of"] = vignettes.nodes  # the vignette loops of a survey
    from app import export as export_mod
    from app import export_long

    app.jinja_env.globals["speeder_rule_text"] = export_mod.page_rule_text  # "Relative Speed Index über 2,0" or the share
    app.jinja_env.globals["loop_tables_of"] = export_long.loop_tables  # the loops with a table (Export page)
    app.jinja_env.globals["loop_long_of"] = export_long.loop_long_nodes  # the loops with a long format of their own
    app.jinja_env.globals["loop_table_tsv"] = export_long.loop_table_tsv  # its "Kopieren" button (Export page)
    from app import retention

    app.jinja_env.globals["retention"] = retention  # settings, Export page: the periods to pick from
    from app import pagetime

    app.jinja_env.globals["pagetime"] = pagetime
    from app import paradata

    app.jinja_env.globals["marker_days"] = __import__("app.participate", fromlist=["MARKER_DAYS"]).MARKER_DAYS
    app.jinja_env.globals["focus_source"] = paradata.DIEDENHOFEN  # settings: source of "Fensterwechsel und Einfügen"
    from app import quality

    app.jinja_env.globals["agent_sources"] = quality.AGENT_SOURCES  # page "Qualitätssicherung": bots and AI agents
    from app import geoip

    app.jinja_env.globals["geoip"] = geoip  # settings: sources, attribution and issue of the IP table
    from app.items import geolocation

    app.jinja_env.globals["geolocation_finest"] = geolocation.finest  # consent editor: what the location element stores
    from collections.abc import Mapping

    class _GeolocationStores(Mapping):  # what the location element stores, in the language of the page
        def __getitem__(self, key):
            return geolocation.STORES_EN[key] if lang.english() else geolocation.STORES[key]

        def __iter__(self):
            return iter(geolocation.STORES)

        def __len__(self):
            return len(geolocation.STORES)

    app.jinja_env.globals["geolocation_stores"] = _GeolocationStores()
    from app.surveys import LANGUAGE_NAMES

    app.jinja_env.globals["language_names"] = LANGUAGE_NAMES
    from app import duration

    app.jinja_env.globals.update(duration_label=duration.label, duration_label_html=duration.label_html, duration_short=duration.short, duration_estimate_short=duration.estimate_short,
                                 duration_minutes=duration.minutes, estimate_duration=duration.estimate)
    from app import constructs as constructs_mod

    app.jinja_env.globals["construct_badge"] = constructs_mod.badge
    app.jinja_env.globals["toolbox_key"] = constructs_mod.toolbox_key
    from app import edit_guard

    app.jinja_env.globals["edit_guard"] = edit_guard
    from app import theme

    app.jinja_env.globals.update(themes=theme, theme_css=theme.survey_css, theme_logo=theme.logo_for, theme_icon=theme.icon_for, theme_partners=theme.partners_for)
    from app.items import consent as consent_item

    app.jinja_env.globals["survey_sender"] = consent_item.sender
