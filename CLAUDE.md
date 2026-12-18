# Askurious: rules for every change

## Every text in every language

Askurious speaks to two kinds of readers, and every new or changed text has to reach both in all their languages.

- **Researchers and admins** (everything outside `app/templates/participant/` and the participant parts of the
  element types): German (the standard) and English, chosen per person on "Konto" (app/lang.py). Write each text as
  a pair, German first: `{{ de_en("Konto", "Account") }}` in templates, `de_en("…", "…")` in Python (`from app.lang
  import de_en`), `de_en("…", "…")` in app/static/*.js. Values go in as str.format fields:
  `de_en("{n} Tage", "{n} days", n=days)`. Never compare a shown label to decide something; use a key.
- **Participants**: every survey language. Write `ui("Weiter", "Next")` in templates, `tr(lang, "…", "…")` in
  Python, `uiT("…", "…")` in participant.js, and add the English text with all its translations to
  `app/ui_catalog.json` (app/ui_i18n.py).
- Words: `docs/glossar.md`, German and English (section "Englisch"). German addresses researchers with "Sie",
  English with "you"; British spelling.
- Tests that guard this and run with every change to templates, scripts or messages:
  `tests/ui/test_researcher_i18n.py` (no German without its English half; a page written as a whole in each language
  keeps its German branch beside `{% include "…_en.html" %}`, as terms.html and public/privacy.html do),
  `tests/ui/test_ui_i18n.py` (participants' catalog) and `tests/ui/test_glossary.py`.

Decisions behind this: decisions.md, "Sprache der Oberfläche für Forschende und Admins (2026-10-06)". decisions.md and
the operations manual BETRIEB.md are kept outside this repository since the public release (2026-10-23,
tests/helpers/internal_docs.py); code comments may still name them.

## No concepts or audit reports in the repository

Concepts, audit and review reports, remediation lists and other planning documents never go into the repository
(Ralf, 2026-10-19): they belong in the project's library. The repository is to become public, and such documents
carry internal plans and lists of weaknesses. Code comments may still name a concept by its file name.
`tests/platform/test_no_concepts_in_repo.py` refuses tracked documents named like one (konzept, concept, audit,
prüfung, review, remediation) outside app/, tests/ and migrations/.

## Legal texts with every change

Every code change can make a legal text wrong. Before a PR is ready, check whether one of these has to change, and
if so change it in the same PR:

- `README.md` and `licence.md` in the repository (licence.md is also the terms of use researchers accept; a change
  there needs a new "Version:" line, app/terms.py, so everyone accepts it again).
- In the app: the privacy page (`app/templates/public/privacy.html`, `privacy_en.html`), the participants' privacy
  texts (`app/templates/participant/privacy.html`, `privacy_info_text` in app/items/consent.py, the sentences of
  the standard consent in app/consent_text.py) and the terms of
  use (`app/templates/terms.html`, `terms_en.html`).
- The privacy concept under Administration > Datenschutz (`app/privacy_concept.py` with its parts
  `app/privacy_activities.py` and `app/privacy_measures.py`, Word file app/privacy_concept_docx.py): it is built from the code, so a new kind of personal data, a new outside service,
  a new role or a new protective measure has to appear there.

Typical triggers: new personal data or a new field about people, a new outside service or host, cookies, logging,
retention or deletion, sharing or export, new roles or rights. In the PR description name what was adjusted, or
write one sentence: "Rechtstexte geprüft, keine Änderung nötig." (Ralf, 2026-10-10.)

## Handbook with every tab and page change

Ändert ein PR Reiter oder Seitenaufbau, ändert er das Handbuch mit: the pages `app/data/handbook/<lang>/*.md` (`build`,
`field`, `analysis`, `kinds`, `more` and the others of `handbook_md.PAGES`, German and English) describe every tab and
page. Each tab of `surveys/_tabs.html` and each page of the menus outside a survey has a section there, linked as "Hilfe
zu dieser Seite" from the menu "Hilfe und Werkzeuge" (`TAB_ANCHORS` and `PAGE_ANCHORS` in app/handbook.py);
`tests/platform/test_handbook.py` refuses a tab or such a page without an anchor in both languages (UI/UX audit
2026-10-16, 156).

Ändert ein PR den Metadatenexport (DDI Lifecycle 4.0 in app/ddi.py: neue Einträge, Verweise oder Inhalte), zieht er
die Abbildung „Askurious-Metadaten“ im Handbuch (/docs/metadata) mit: `tools/ddi_figure.py` anpassen und ausführen
(schreibt `app/static/handbook/<lang>/ddi-structure.svg`). `tests/exports/test_ddi_figure.py` verlangt jede Art aus
`ddi.CONTAINER_ORDER` in der Abbildung und dass die Dateien der Ausgabe des Skripts entsprechen (Ralf 2026-10-27).

The figures of `docs/architecture.md` (how a server runs, the layers of the app, work in the background; the first
is also in README.md) are written by `tools/architecture_figures.py`. After a change to the services of
`deploy/docker/compose.yaml`, the steps of `create_app` or the steps of the housekeeping round, adjust its tables
where needed, run it and commit the files; `tests/platform/test_architecture_figures.py` refuses a service, step or
guard test missing from a figure and files that differ from the script's output. The figures carry no numbers that
change with every pull request (Ralf 2026-12-04).

## Blog: no experimental features

Readers of the public blog (/blog, app/blog.py) do not see experimental features (app/experimental.py).
Write about a feature only once it is open to everyone, and then as a new feature; before that not even as a
mention or with "(experimentell)". When a feature leaves the experimental group, check the published entries
too. The AI draft gets the list from FEATURES (blog.draft_instructions). (Ralf, 2026-10-11.)

## Migrations and the rolling deploy

The participants' side runs in two containers on the Docker server, and a deploy restarts them one after the other
(deploy/docker/restart.sh), so that participants never see an error page. For that moment the container not yet
restarted runs the **old code against the new schema**. Every new Alembic migration therefore says what it does:

- `ROLLING = True` when it only adds: a new table, a column that may stay empty or has a `server_default`, an
  index, a longer text column. Then the deploy rolls.
- `ROLLING = False` (the default of `migrations/script.py.mako`; also when the line is missing) when it drops or
  renames a table or column, makes a column required, or changes data the old code reads differently. Deployment
  then stops: split the change into compatible deployments first. Ralf, 2026-10-13: participant containers must
  always restart sequentially; the first must be healthy and serving again before the second is touched.
  FORCE_ROLLING must not bypass an incompatible migration; ALL_AT_ONCE is refused.

`tests/platform/test_rolling_restart.py` refuses `ROLLING = True` on a migration that drops, renames or adds a required
column, changes a type, adds a UNIQUE, changes or deletes rows or replaces triggers (read from the syntax tree of the
whole module, helpers and loops included), unless `ROLLING_ALLOWED` names that step for the revision with the reason
why the old code is not hurt. A `ROLLING = True` migration that creates or drops an index on a large table of
participation (`BIG_TABLES`: response and others) does it with `postgresql_concurrently=True` inside
`with op.get_context().autocommit_block():`, so PostgreSQL does not hold the table for the whole build (audit
2026-10-21, B13). To rename without a gap, take two deploys: add the new column and fill both, later drop the old one.
That later drop says `ROLLING = False` and `DROPS_UNUSED_SINCE = "<revision>"`, the revision whose code stopped
reading what it drops: restart.sh rolls it once the database is at that revision, never in the same deploy
(Ralf, 2026-10-18; first use: the key columns of konto-schluessel-2b-vorschlag.md). "Stopped reading" means the
models of that revision no longer map it: SQLAlchemy puts every mapped column into every query of its class, so a
column still in the old models breaks the old participant as soon as it is gone (503 on every survey page, audit
2026-10-18, FUNC-01). So the first deploy takes the column out of the models (or the class out for a table), the
next one drops it, and the drop lists it in `DROPS = ("table.column", "table", ...)`;
`tests/platform/test_rolling_restart.py` reads the models of `<revision>` from git and refuses a drop they still map.
Concept: zwei-teilnahme-container-konzept.md (Ralf, 2026-10-08).

## Packages instead of one big file

`app/surveys/`, `app/editor/`, `app/live/` and `app/boards/` are packages with one module per part (a tab, a page
group, a step), plus `base.py` with the blueprint and shared helpers. New code goes into the module of its part; a
helper two parts need goes into `base.py` (the modules import only from `base.py` or along one direction, never in a
circle). Other code imports from the package (`from app.surveys import get_survey`); its `__init__.py` re-exports
those names. A test that replaces a helper with `monkeypatch` replaces it in the module that calls it
(`monkeypatch.setattr(boards.compute, "build", ...)`). Architecture concept 2026-10-12, D.

`create_app` (app/__init__.py) only calls the steps of `app/factory/` in their order, each a module with
`install(app)`: `checks` (settings that stop a start), `static`, `routing` (sides, proxies, converters, form sizes),
`database` (with sign-in and CSRF), `failures` (error handlers), `pages` (every blueprint and the names its templates
use), `templating` (filters and further names), `responses` (headers, content security policy, cookies) and
`startup` (migrations and data steps). A new blueprint goes into `pages`, a new filter into `templating`. The order
counts: Flask runs `before_request` functions in the order they were registered (architecture review 2026-11-29, E1).

A container of the participants (`SIDE=participant`) loads only the blueprints of its side (architecture review
2026-11-29, E8): `pages` registers each blueprint with `_blueprint(app, name, module, ...)`, and one of the researchers
gets only stand-ins of its paths there (`app/factory/researcher_rules.json`), so links to the main address are still
built. A new blueprint goes in with `_blueprint`; after a change of the researchers' paths run `python
tests/platform/test_participant_side.py --update`. A name or filter the templates of both sides use lives in
`app/page_helpers.py`, not on a blueprint (`bp.app_template_global` holds only on the researchers' side), and a module
that brings database listeners or kinds of background work is imported by a step, not only by a page.
`tests/platform/test_participant_side.py` builds both apps and refuses a listener, job, name or path the participants'
side lacks.

Interviewers without an account can have an address of their own (`INTERVIEWER_BASE_URL`, `app/hosts.py`; Ralf
2026-12-01): it answers only the pages a link may open, takes no sign-in and has a cookie of its own, and a container
with `SIDE=interviewer` loads, of the researchers' blueprints, only those in `hosts.LINK_BLUEPRINTS`. A route a link
may ask is marked: `interviewer_or_signed_in` and `transcript_coding.signed_in_or_coder` do it, a route that checks
the link itself takes `@hosts.link_page` right below its `@bp.route`. Existing links keep working: their page on the
main address moves there. `tests/interview/test_interviewer_address.py` refuses a blueprint with such a page that
`LINK_BLUEPRINTS` does not name and a page of a link that asks an address the interviewers' side does not answer.
On the Docker server the address is one line of the .env, `INTERVIEWER_HOST`, together with the profile
`interviewer` (`COMPOSE_PROFILES`): two containers `interviewer-a` and `-b` behind a server block of their own
(`nginx/locations/interviewer.conf`), restarted one after the other like the participants' (restart.sh refuses the
name without the profile and the other way round), with a maintenance switch of their own (`interviews`) and their
rows on the status page. They run old code against the new schema for a moment as well: the rules for migrations
below hold for them too (`tests/platform/test_interviewer_containers.py`).

`app/models/` is a package with one module per area (`users`, `signin`, `organisations`, `surveys`, `questionnaire`,
`constructs`, `platform` and others); `base.py` has the clock and the codes, `events.py` the listeners that keep rows
in step. Other code imports from the package (`from app.models import Survey`), and `__init__.py` names every model
and loads the parts in their order: a part imports only from parts above it. A new model goes into the part of its
area and into `__init__.py`. Tests replace the clock as `app.models.utcnow` and the survey codes as
`app.models.base.new_code` (architecture review 2026-11-29, E3).

`app/interview/` is a package of the parts of interview guides and interviews (`base` with the guide and the shared
helpers, `audio`, `data`, `transcribe`, `tasks`, `screen` and others); each part keeps its own blueprint and its
endpoint names. Other code imports a part under its former name (`from app.interview import base as interview`,
`from app.interview import audio as interview_audio`), and a test replaces a helper in the part that calls it
(architecture review 2026-11-29, E4).

`app/transcript_coding/` is the same kind of package for "Interviews kodieren" (`base` with the analyses, the
category system and the one blueprint, `view`, `review`, `double`, `memos`, `search`, `export` and others): other
code writes `from app.transcript_coding import base as transcript_coding` and `from app.transcript_coding import
view as transcript_coding_view` (architecture review 2026-11-29, E4).

`app/sem/` is the package of the structural equation models (`base` with the mathematics, `means`, `ordinal`,
`table`, `twolevel`, `model` for the models of a survey with its parts `bootstrap`, `planning`, `verdicts`, `tables`,
`r_script` and `diagram`, `versions`, `docx` and the estimation jobs `job`, `fit_job`, `power_job`): other code writes
`from app.sem import base as sem` and `from app.sem import model as sem_model`, and a part under its own name
(`from app.sem import diagram as sem_diagram`); a test replaces a name in the part that uses it (architecture review
2026-11-29, E4; parts 2026-12-01). The same for the parts of the export (`export_spss`, `export_documents`,
`export_long`): code imports the part, there is no forwarding from `app.export`.

`app/panel/` holds two fields of the same name: `entry` (persons from a panel provider: URL parameters and
redirects) and the models over the waves of a panel study (`models`, `tables`, `power`, `docx`, `job`): other code
writes `from app.panel import entry as panel` and `from app.panel import models as panel_models` (architecture
review 2026-11-29, E4).

`app/diary/` is the package of the diary studies (`base` with the study itself and no pages, `pages` with the
researchers' pages and the blueprint "diary", `api` for the app, `access`, `ai`, `model`, `scales`; each part with
pages keeps its blueprint): other code writes `from app.diary import base as diary`, `from app.diary import pages as
diary_pages` and `from app.diary import api as diary_api` (architecture review 2026-11-29, E4 and E5).

`app/admin/` is the package of Administration (`base` with what its pages need, `pages` with the blueprint, `stats` with the dashboard
of Administration > Befragungen, `background` with Administration > Hintergrundarbeiten, which shows what
`app/background.py` reads from each kind of background work): other code writes `from app.admin import base as admin`; a new group of admin
pages gets a module of its own there (architecture review 2026-11-29, E4). What a list of Administration reads from the
database (columns, filters, rows) stands in a module without pages (`people`, `survey_list`, `org_list`; for the
organisation's management in `app/org_admin.py`): the page names the filters of its address, builds the `Listing`
(app/tables.py) from those columns and shows the rows.

`app/static/app.js` holds what every page of the researchers needs (the helpers `de_en`, `flash`, `csrfToken`,
`pointerDrag`, dialogs, forms that save by themselves) and what several pages share. What only one page needs is a
script of its own (`flow.js`, `design.js`, `translation.js`, `board_designer.js`, `quality.js`, `landing.js`,
`coding.js`, `field_live.js`, `field.js`, `data.js`, `interviews.js`, `constructs.js`, `comment_images.js`, `dashboard.js`,
`dashboard_export.js`, `account_delete.js`, `transcript_upload.js`, `item_editor.js` for the element editor, `questionnaire.js` for the
questionnaire page, `glossary.js`; `live_manage.js` for the two pages with the list on the left, `study_plan.js`, `settings.js`,
`results.js` and `admin.js` for the few pages of one kind): the page's template
loads it with `defer` at the end of its content, so it runs after app.js and may use its helpers.
New page code goes into the script of its page, not into app.js. `tests/ui/test_page_scripts.py` names each script
with the attribute that starts it and refuses a template that carries the attribute without loading the script
(architecture review 2026-11-29, E9).

The same holds for the styles: `app/static/app.css` keeps the tokens and what pages of several template folders
use; a rule only the pages of one folder use goes into `app/static/css/<folder>.css` (`editor`, `surveys`,
`interview`, `transcript_coding` and others), which every page of that folder loads after app.css (`{% block page_css
%}` of base.html; pages with a head of their own put the link right after app.css). A new page of such a folder takes
that block; `tests/ui/test_page_styles.py` refuses a page without it. Tests that look for a rule read every sheet
with `tests/helpers/styles.researcher_css()`.

`tests/platform/test_layers.py` keeps two rules by a ratchet (`tests/layers_rest.json`; architecture review 2026-11-29,
E2), reading every import, also those inside functions. The computing core (list "core": estimations, designs,
statistics, file formats) imports neither Flask nor SQLAlchemy, neither `app.models` nor `app.extensions`; a module
on the list does not leave it. And a module without routes does not import a module with routes: a helper that
logic needs lives in a module without routes. The list "upward" is empty since 2026-11-30 and stays so: a module
without routes that needs a page looks it up (`current_app.view_functions["surveys.detail"]`) instead of importing it. A module that
mixed both keeps the logic under its name and gets its pages in `<name>_page.py` with the blueprint under its old name
(first: `app/study_plan.py` and `app/study_plan_page.py`), so every `from app import <name>` stays as it is (E5).
In a package the pages of `base` are in `pages.py` (`app/diary`, `app/interview`, `app/transcript_coding`,
`app/admin`) and those of another part in `<part>_page.py`; a part that adds routes to that blueprint imports `bp` from
there (`from app.transcript_coding.pages import bp`), and create_app registers the page modules. The same holds
in the packages with one module per tab (`app/live`, `app/editor`): a part with much logic keeps it and has its routes
in `<part>_page.py` (`live/audience_page.py`, `live/screen_page.py`, `editor/preview_page.py`), which the package's
`__init__.py` loads; a test that replaces a name a route uses replaces it in the page module.

`tests/platform/test_transactions.py` keeps where a transaction ends, by the same kind of ratchet
(`tests/commits_rest.json`; architecture review 2026-11-29, E6): `db.session.commit()` stands in a function with a
route or, marked `# commit: job` on its line, in the entry point of a background job, a data step or a thread of its
own, or in a part of a route (a `_private` function of the module that only its routes return the answer of,
`return _part(...)`, and no other module names); a helper changes the session (`add`, `flush`) and leaves the commit to
its caller. The commits in helpers today
are counted per module and only become fewer: after moving one, `python tests/platform/test_transactions.py
--update`; never raise a count by hand.

`tests/platform/test_route_length.py` keeps routes short, by the same kind of ratchet (`tests/routes_rest.json`): a route
reads the request, asks the logic and answers, in at most 100 lines from its `def`. What it needs beyond that stands
in functions it calls: logic in the module without routes (`ainstein.build_survey`), the answer to one kind of request
in a part of the route (`return _linked_rename(c)`, `return _take_step(...)`). The list is empty since 2026-12-01 and
stays so: never add a route by hand. The length is only an alarm; what counts is what a route does:

`tests/platform/test_route_content.py` keeps the content of routes and their parts, by the same kind of ratchet
(`tests/route_content_rest.json`; Ralf 2026-12-01: argue by content, not by the number of lines). Three rules: a
route makes no query (`db.select`, `db.session.execute`, `.scalar`, `.scalars`; loading the one row the address
names with `db.session.get` is its own), a function handles one action (a chain over a form's button with more than
three branches that do their work themselves is several routes in one; a branch that only hands on, `return
_account_email(...)`, does not count), and a route changes no row itself (`row.x = ...`, `db.session.add`,
`db.session.delete` stand in the logic: `orgs.rename`, `orgs.set_limits`, `accounts.change_email`,
`offline_answers.keep`). The questions a page asks the database stand in a module without routes (`app/my_surveys.py`
for the start page, `groups.shared_designs`). What does not keep to a rule today is counted per function and only
becomes fewer: after moving something, `python tests/platform/test_route_content.py --update`; never raise a count
or add a function by hand. New routes keep to all three from the start.

`tests/platform/test_web_access.py` keeps the request out of the logic, by the same kind of ratchet
(`tests/web_rest.json`): `request`, `session`, `flash`, `redirect` and `abort` of flask stand in the web layer, that is
in modules with routes, in the module that makes a blueprint (`base.py` of `app/surveys`, `app/editor`, `app/live`,
`app/boards`), in the steps of `app/factory/`, in the few modules that stand around every page (`AROUND` in the test,
each with its reason: `hosts`, `url_names`, `errors`, `cookies`, `sessions`, `autosave`, `ai_fetch`) and in
`<name>_web.py`: what a field needs of the request
without being a page (guards, the session, the way back) stands there, beside the logic in `<name>.py`
(`accounts_web.need_fresh`, `twofactor_web.gate`, `participate_web.leave`, `report_jobs_web.background`,
`live/audience_web.py`, `editor/preview_web.py`). Logic gets what it needs as arguments. Other code writes `from app
import accounts_web`, and a test replaces a name in the module that holds it. The uses elsewhere are counted per
module and only become fewer: after moving one, `python tests/platform/test_web_access.py --update`; never raise a
count by hand.

A template shows; it does not compute. What a page has to work out before it draws (which rows there are, sums,
shares, positions of a chart, which of several results counts) stands in Python beside the logic and reaches the
template as one name: `app/sem/page.py` (`sv` in surveys/_sem.html), `app/boards/geometry.py` (`geo` in
boards/_tiles.html), `app/flow_view.py` (`flow_view` in flow/index.html), `app/data_view.py` (`data_view` in
surveys/data.html), `study_plan.finder_data`. Such a module knows no request, so a test calls it directly
(tests/dashboards/test_tile_geometry.py, tests/editor/test_flow_view.py, tests/exports/test_data_view.py). Wording and
formatting stay in the template.

`tests/platform/test_threads.py` keeps threads out of the web process, by the same kind of ratchet
(`tests/threads_rest.json`; architecture review 2026-11-29, E7): work that has to survive a restart goes through one
of the durable ways (`app/jobs.py`, `app/report_jobs.py`, `mail_outbox` with `mail.send` for a single mail,
`account_job`, and for everything else the table `background_job`: a kind of work registers itself with
`background_jobs.register` and a page leaves it with `background_jobs.enqueue`, app/background_jobs.py; the container
"jobs" carries it out, and a job names only the kind, the survey and the account, never a key or a token), not into a
`threading.Thread` started while a page is answered. The threads of the durable ways themselves are named in the
test (`KEPT`); the rest list is empty since 2026-11-30 and stays so: never add a count by hand. Work that must not
run in the page's own process without the queue (the checks and timestamps of the seal chains) is left with
`enqueue(..., inline=False)`, and `single=True` leaves a sweep only once while one is open.

`app/interviewer_grants.py` lists what the database role of the interviewers' containers may do (`GRANTS`, off until
`INTERVIEWER_DB_USER` is set; the participants' list is `app/participant_grants.py`). A page under a link
(`hosts.LINK_BLUEPRINTS`) that reads or writes a further table or column gets it there with its reason;
`tests/conftest.py` checks every statement the tests of `tests/interview` send from such a page against the list
(tests/helpers/interviewer_sql.py), and `tests/platform/test_interviewer_grants.py` keeps what must stay closed.

`tests/platform/test_instance_overlay.py` holds the template names an installation replaces
(`instance_overlay/README.md`): each stays a template of the code that is included by exactly that name, and a new
`_operator*` template is named in the README (architecture review 2026-11-29, E12).

`app/storage.py` is the one place that knows where the files of the folder `instance` lie (architecture review
2026-11-29, E13): `storage.media(uid, ...)` for the media of a survey, `storage.results(uid, ...)` for its computed
results (`uploads/hb`), `storage.uploads(...)` for the rest of `uploads`, `storage.area(name, ...)` for the folders
beside it (each named in `storage.AREAS`) and `storage.root()` for the folder itself. No other module reads
`UPLOAD_FOLDER` (only `storage_guard.py`, which the backup runs on its own); `tests/platform/test_storage.py` refuses
it and an area missing from `AREAS`. Which folders belong to a survey (removed with it, counted against its storage)
says `storage.survey_folders`; a new area with a folder per survey goes into `SURVEY_AREAS`.
Files there are also read, written, listed and deleted through the layer: `storage.open`, `storage.exists`,
`storage.listdir`, `storage.remove`, `storage.rmtree` and the others named like those of os, os.path and shutil, plus
`storage.open_private` (a new file only its owner may read) and `storage.sync_folder`. They go to the kind of storage
set by `STORAGE_BACKEND` (`storage.BACKENDS`; today only "local", an unknown kind stops the start), so another kind
(a second server, an object store) is one class in storage.py. A direct call of os, shutil, `open()` or a pathlib
method that means this computer on purpose (a file of the code, a temporary file, /proc, the status service) carries
`# storage: local` on its line; the rest is counted per module in `tests/storage_rest.json`, which only shrinks
(`python tests/platform/test_storage.py --update`; never raise a count by hand).
Locks between requests, jobs and containers go through `app/locks.py` (`locks.take(name)` / `locks.hold(name)`):
an advisory lock of PostgreSQL that every server sees, and while the files are local also a file lock, which the
operating system frees with a holder that died; no lock files made with O_EXCL that wait to be cleared.

## ruff

`tests/platform/test_ruff.py` runs ruff over the whole repository with the rules of `ruff.toml` (pyflakes F, bugbear
B, blind except BLE, simplifications SIM, sorted imports I; line length 120; migrations/versions left out), by the
same kind of ratchet (`tests/ruff_rest.json`; code quality review 2026-12-02, E3). New code keeps to every rule; sort
the imports of a file with `python -m ruff check --select I --fix <file>`. A file whose imports must keep their order
(the `__init__.py` of app, app/models and the packages with one module per tab, which load base or their parts in
turn) carries `# isort: skip_file` with its reason, an import block `# isort: off` / `# isort: on`, and the steps of
`app/factory/` (listeners installed in their order) are left out in `ruff.toml`; an import that only
re-exports a name or brings a fixture keeps `# noqa: F401` with the reason. What does not keep to a rule today is
counted per file and rule and only becomes fewer: after removing findings, `python tests/platform/test_ruff.py
--update`; never raise a count or add a file by hand. ruff is pinned in requirements-dev.txt.

ruff also refuses reaching into the private names of another module or object (SLF001, `other._helper`; code quality
review 2026-12-02, E5); tests and migrations may. A page module that calls a helper of its logic module calls a public
name: when touching such a call, rename `_x` to `x` in the logic module and its callers. The names with an underscore
that are the public interface of their library (`_get_current_object`, `_asdict`, `_replace` and the like) are named
in `ruff.toml`.

`tests/platform/test_complexity.py` keeps the functions of app/ readable, by the same kind of ratchet
(`tests/complexity_rest.json`; code quality review 2026-12-02, E1): the cyclomatic complexity of McCabe as ruff counts
it (C901, one plus every branch) is at most 20 per function. New functions keep to 20; a long one is split into named
steps (a function per step, a table of handlers instead of a chain of elif), not into helpers that only move branches
around. The functions above 20 today are listed as `module:qualified.name` with their value, and the list only
shrinks: after splitting one, `python tests/platform/test_complexity.py --update`; a renamed or split function drops
out by itself. Never raise a value or add a function by hand. C901 stays out of the `select` of ruff.toml.

`tests/platform/test_import_cycles.py` keeps the imports between the modules of app/ from closing cycles, by the same
kind of ratchet (`tests/cycles_rest.json`; code quality review 2026-12-02, E4). An import of another module of the app
inside a function hides a cycle instead of removing it: a module that needs another inside a function to avoid a
cycle moves the helper both need into a lower module instead. Counted are the imports of the app inside functions per
module (a new module has none), the largest group of modules that all reach each other with every import counted, and
the cycles at module level; all only fall: after moving a helper, `python tests/platform/test_import_cycles.py
--update`; never raise a number by hand. Lazy imports of heavy libraries outside the app (numpy, scipy, python-docx)
are not counted.

`tests/ui/test_eslint.py` runs ESLint over the browser scripts `app/static/*.js` with
`tools/eslint/eslint.config.mjs` (the recommended rules; === instead of ==, `== null` allowed), by the same kind of
ratchet (`tests/eslint_rest.json`; code quality review 2026-12-02, E9). The scripts share the page's global scope: a
new helper of app.js or participant.js that other scripts call is named in the lists of the config. An empty catch
block says in a comment why nothing happens; a line that breaks a rule on purpose carries `// eslint-disable-line
<rule> -- <reason>`. ESLint is pinned in `tools/eslint/package.json` and its lock; the test installs it with `npm ci`
into tools/eslint/node_modules (not in git) and is skipped without Node. After removing findings, `python
tests/ui/test_eslint.py --update`; never raise a count by hand.

`tests/ui/test_inline_styles.py` keeps looks out of the templates, by the same kind of ratchet
(`tests/inline_styles_rest.json`; code quality review 2026-12-02, E11): an attribute `style="..."` stays only where it
carries a value of the page (the width of a bar, a colour of the palette, a position; best as a CSS variable
`style="--pct: {{ pct }}%"` that a rule uses). A fixed look is a class in app.css or the folder's sheet. The count per
template only falls: `python tests/ui/test_inline_styles.py --update`; never raise a count by hand.

`tests/platform/test_types.py` runs mypy (pinned in requirements-dev.txt, `tools/mypy.ini`) over the computing core,
the modules under "core" of tests/layers_rest.json, by the same kind of ratchet (`tests/types_rest.json`; code
quality review 2026-12-02, E6): the messages per file and error code only fall (`python tests/platform/test_types.py
--update`), and a module under "typed" keeps an annotation on every parameter and return. New functions in the core
carry annotations; numpy arrays as `npt.NDArray[np.float64]` (numpy.typing). A real error mypy finds is reported to
Ralf before it is fixed: it may change a result.

## Where tests go

The tests live in one folder per area: `tests/accounts`, `analysis`, `dashboards`, `diary`, `editor`, `exports`,
`interview`, `items`, `live`, `participation`, `platform`, `privacy`, `quotas`, `ui`; helpers and data files
(`conftest.py`, `tsa_fake.py`, `*.json`, `*.js`, `data/`) stay in `tests/`. A new test goes into the folder of what it
tests and is named after that, not after the audit or review it came from (say the audit in its docstring). For the
tests a change needs, run the folder of the area (`pytest tests/quotas`). The tests of the former mixed audit and
review files are in `tests/<area>/test_<area>_audit_findings.py`, their helpers in `tests/helpers/audit_<file>.py`.
`tools/sort_tests.py` sorts files left in `tests/` (architecture concept 2026-10-12, G).
No test may wait without a limit: `tests/conftest.py` ends any test after `TEST_TIMEOUT` seconds (default 1200) as a
failure, and a test that runs a script takes `tests/helpers/bounded_run.run` with a `timeout`, which kills the whole
process tree instead of `subprocess.run`, which can wait forever on a child's pipes (2026-10-15).

## Leave CPUs free when running tests

Several assistant threads run on one machine with 24 logical CPUs, and about 4 of them have to stay free for the person at the machine.

- Never `pytest -n auto`. Take `-n 4` when other threads are running (the usual case), at most `-n 8` when this is
  the only one. A single test file runs without `-n`.
- `tests/conftest.py` sets `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS` and `MKL_NUM_THREADS` to 1 before numpy is
  imported, so every worker stays on one core; do not remove it.
- A run with `-n` waits for one of two places on this machine (`TEST_SLOTS`, tests/helpers/slots.py) and says
  "Waiting for a free test place". Let it wait; do not set `TEST_SLOTS` higher or to 0 to jump the queue. Five
  suites at once each take longer than the same runs one after another.
- `pytest -n 4 --testmon tests/<area>` runs only the tests whose Python code changed since they last ran (one
  record for all checkouts in the temp folder). It does not see templates, JavaScript or JSON: after changes there run
  the area folder as before. Traced tests take about 1.6 times as long, so for a change to a central helper the plain
  folder run is faster. Before a PR is ready still `--full` without `--testmon`. Do not set `COVERAGE_CORE=sysmon`:
  on Python 3.12 testmon then misses most of the affected tests.
- Run the tests with a Python that has every package of requirements.lock and requirements-dev.txt; otherwise
  the run stops at its start and names what is missing (tests/helpers/requirements_check.py). On the development
  machine that is `E:\Softwareentwicklung\queryous\askurious-test-venv`, built with `python tools/test_venv.py
  <folder>` (run it again after a change of requirements). A test that guards speed measures CPU time
  (`time.process_time()`), not the wall clock, and a test waits for an event instead of sleeping a fixed time
  (test suite concept 2026-10-18).
- A green `--full` run of the whole `tests` folder on a clean checkout (nothing uncommitted or untracked) leaves a
  mark for its git tree; `deploy-docker.sh` does not run the same state again (`tools/green_run.py`,
  `FULL_TESTS=1` runs it anyway). So run the last `--full` before "ready" on the committed, clean branch; the
  merge commit of a branch that was up to date with main has the same tree.
- A deploy that brings a migration the server does not have yet runs the suite once more against PostgreSQL
  (`tools/pg_suite.py`: a container of the server's database image that lives for the run, with Docker, on Windows in
  WSL; architecture review 2026-11-29, E10). A deploy without a new migration does not, and a state that ran green
  there is not run again (marks beside those of the plain run). A test that holds only on SQLite therefore stops such
  a deploy: write it for both, or let it say which database it means (`db.engine.dialect.name`).
- A `--full` run of everything on Windows splits itself: the deploy tests (bash) and about half of the other test
  files run in WSL meanwhile, on a copy of the files in /tmp, with as many workers as on Windows
  (tests/helpers/wsl_deploy.py, venv `~/askurious-test-venv` with Python 3.14 from `~/.local/python3.14`, as in the Docker image). The
  halves are balanced by `tests/file_durations.txt`; files that need Node or a browser stay on Windows, and a test
  WSL skips runs again on Windows at the end. The green mark is written on Windows as before. `WSL_SPLIT=0` hands
  over only the deploy tests, `WSL_TESTS=0` keeps everything on Windows.
- The everyday run leaves out the single tests listed in `tests/slow_tests.txt` (3 s and more in a full run). Do
  not edit it by hand: `python tools/slow_tests.py <log of --full --durations=0>` writes it anew, together with
  `tests/file_durations.txt`.
- `tools/claude-cpu-begrenzen.cmd` (Windows) keeps the Claude app and everything it starts off
  CPUs 0-3 and at below-normal priority; `-Loop` repeats that every 30 seconds.
