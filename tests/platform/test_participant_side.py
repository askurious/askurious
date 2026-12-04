"""A container of the participants loads only the blueprints of its side (architecture review 2026-11-29, E8).

With SIDE=participant, app/factory/pages.py imports and registers the blueprints of the participants and the shared
ones (and "public", whose health check, robots.txt and tab icon both sides answer); a blueprint of the researchers
only leaves stand-ins of its paths (app/factory/researcher_rules.json), so that links to the main address are built
and hosts.guard answers them as before. This test builds both apps, each in a process of its own (modules and their
listeners are global to a process), and compares them:

- the same paths, with the stand-ins exactly the researchers' paths of the full app;
- none of the researchers' page modules loaded;
- every database listener and every kind of background job of the full app also there, since a page module that
  brought one would take it away from the participants' side;
- the names, filters and hooks of the templates and requests the same, except those named below that only pages of
  the researchers use.

After a change of the researchers' paths:

    python tests/platform/test_participant_side.py --update
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script (--update)
    sys.path.insert(0, ROOT)

from tests.helpers.bounded_run import run  # noqa: E402

RULES = os.path.join(ROOT, "app", "factory", "researcher_rules.json")

# names of the templates that only pages of the researchers use, with the module that brings them
RESEARCHER_ONLY = {
    "globals": {
        "item_preset": "app/editor/base.py: the palette of the editor",
        "tc_live_marker": "app/transcript_coding/live.py: the pages of coding transcripts",
        "org_reset_count": "app/org_admin_page.py: the tabs of Verwaltung (org/_tabs.html)",
    },
    "filters": {
        "ainstein_reply": "app/ainstein.py: the AI assistant's pages",
        "ainstein_box": "app/ainstein.py: the AI assistant's pages",
    },
    "context": {
        "app.blog_page._blog_globals": "the news page and the landing page (main address)",
    },
    "before": {
        "app.interview.pages._guard": "pages of a survey that an interview guide has not (editor, flow, results)",
        "app.live.control._redirect_pages": "the researchers' pages of a live vote",
    },
    "after": {
        "app.interview.audio_page._private": "recordings and transcripts never cached (interview pages)",
    },
}
# the researchers' page modules a container of the participants never loads (a sample: the large ones). The pages of
# the editor and with them app.surveys stay loaded: the preview link (preview_share) is a part of the editor package
NEVER_LOADED = ("app.admin.pages", "app.interview.pages", "app.transcript_coding.pages", "app.diary.pages",
                "app.dashboard", "app.wizard_page", "app.accounts_page", "app.blog", "app.ainstein", "app.coscine_page")


def inventory(folder, side=""):
    result = run([sys.executable, "-m", "tests.helpers.app_inventory", str(folder)] + ([side] if side else []),
                 cwd=ROOT, timeout=600, text=True,
                 env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1"))
    assert result.returncode == 0, result.stderr[-3000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


def researcher_rules(full):
    """{blueprint: [rule, ...]} of the researchers' blueprints in the full app, as the stand-ins take them."""
    from app import hosts

    out = {}
    for rule in full["rules"]:
        endpoint = rule[1]
        name = endpoint.rsplit(".", 1)[0] if "." in endpoint else None
        if name and name != "public" and hosts.BLUEPRINT_SIDES.get(name) == hosts.RESEARCHER:
            out.setdefault(name, []).append(rule)
    return {name: sorted(rules) for name, rules in sorted(out.items())}


@pytest.fixture(scope="module")
def apps(tmp_path_factory):
    full = inventory(tmp_path_factory.mktemp("full"))
    participant = inventory(tmp_path_factory.mktemp("participant"), "participant")
    return full, participant


def test_the_stand_ins_are_the_researchers_paths(apps):
    full, _ = apps
    with open(RULES, encoding="utf-8") as f:
        kept = json.load(f)
    assert kept == researcher_rules(full), ("The researchers' paths changed: python tests/platform/"
                                            "test_participant_side.py --update")


def test_both_apps_answer_the_same_paths(apps):
    full, participant = apps
    assert participant["rules"] == full["rules"]


def test_the_participants_side_loads_no_page_of_the_researchers(apps):
    full, participant = apps
    assert all(name in full["modules"] for name in NEVER_LOADED)
    assert [name for name in NEVER_LOADED if name in participant["modules"]] == []
    assert "editor" not in participant["blueprints"] and "participate" in participant["blueprints"]


def test_nothing_else_goes_missing(apps):
    full, participant = apps
    # (SQLAlchemy's own listeners of the mapped attributes depend on which relationships a start already used)
    missing = sorted(x for x in set(full["listeners"]) - set(participant["listeners"]) if not x.startswith("sqlalchemy."))
    assert missing == [], "database listeners the participants' side lacks (import their module in a step of " \
                          "app/factory): " + "; ".join(missing)
    assert participant["jobs"] == full["jobs"]
    assert participant["errors"] == full["errors"]
    assert participant["tests"] == full["tests"]
    for kind in ("globals", "filters", "context", "before", "after", "teardown"):
        lacking = set(full[kind]) - set(participant[kind]) - set(RESEARCHER_ONLY.get(kind, {}))
        assert not lacking, (f"{kind} the participants' side lacks; move them to app/page_helpers.py (or name them in "
                             f"RESEARCHER_ONLY when only the researchers' pages use them): {sorted(lacking)}")
        assert set(participant[kind]) <= set(full[kind])


def test_researcher_only_names_stay_out_of_the_participants_templates():
    """A name of RESEARCHER_ONLY used in a template of the participants would fail there."""
    import re

    folders = ["participant", "items", "live", "boards", "interview_screen", "diary_api", "errors"]
    found = []
    base = os.path.join(ROOT, "app", "templates")
    names = list(RESEARCHER_ONLY["globals"]) + list(RESEARCHER_ONLY["filters"])
    for folder in folders:
        for path, _dirs, files in os.walk(os.path.join(base, folder)):
            for name in files:
                if not name.endswith(".html") or name in ("editor.html", "images.html"):  # the element editor's pages
                    continue
                text = open(os.path.join(path, name), encoding="utf-8").read()
                found += [f"{name}: {n}" for n in names if re.search(r"\b" + re.escape(n) + r"\b", text)]
    assert found == []


def test_a_participants_container_answers_as_before(tmp_path):
    """Built with SIDE=participant: its own paths answer, a researchers' path is 404, the landing page moves to the
    main address, and a link to a researchers' page carries that address."""
    from flask import render_template_string

    from app import create_app
    from tests.conftest import _config

    class Participant(_config(tmp_path)):
        SIDE = "participant"
        PARTICIPANT_BASE_URL = "https://ask.example.org"
        PUBLIC_BASE_URL = "https://www.example.org"
        DEV_LOGIN = False

    app = create_app(Participant)
    assert "surveys" not in app.blueprints and "participate" in app.blueprints
    client = app.test_client()
    assert client.get("/healthz").status_code == 200
    assert client.get("/surveys/").status_code == 404
    landing = client.get("/")
    assert landing.status_code == 301 and landing.headers["Location"].startswith("https://www.example.org/")
    with app.test_request_context("/"):
        link = render_template_string("{{ url_for('dashboard.index') }}")
        assert link.startswith("https://www.example.org/")
        assert render_template_string("{{ '**a** {{x}}'|inline({'x': 'b'}) }}").startswith("<strong>a</strong>")


def update():
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        rules = researcher_rules(inventory(folder))
    with open(RULES, "w", encoding="utf-8", newline="\n") as f:  # one path per line
        f.write("{\n" + ",\n".join(f"{json.dumps(name)}: [\n" + ",\n".join(json.dumps(rule, ensure_ascii=False, sort_keys=True)
                                                                     for rule in rules[name]) + "\n]"
                                    for name in rules) + "\n}\n")
    print(f"{sum(len(r) for r in rules.values())} Pfade in {len(rules)} Blueprints der Forschenden")


if __name__ == "__main__":
    if "--update" in sys.argv:
        update()
    else:
        print(__doc__)
