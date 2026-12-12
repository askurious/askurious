"""The three figures of docs/architecture.md (Ralf 2026-12-04): how a server runs (the containers of
deploy/docker/compose.yaml behind nginx), the layers inside the app with the tests that guard them, and where work
for later is kept and who carries it out. Writes docs/architecture/operations.svg, layers.svg and background.svg;
README.md shows the first, docs/architecture.md all three.

The figures carry no numbers that change with every pull request (modules, blueprints, rest lists). What can be
read from the code is read from it: the steps of create_app (app/__init__.py), the steps of the housekeeping round
(app/housekeeping.py) and the kinds of work of the table background_job. After a change there, or to the services of
compose.yaml, change the tables here where needed and run `python tools/architecture_figures.py`;
tests/platform/test_architecture_figures.py fails while a service, a step or a guard test is missing from a figure
or the files differ from this script's output.
"""
import ast
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "architecture"

# fixed colours: GitHub shows the files as images, where the page's variables do not reach
CSS = """
text{font-family:system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;fill:#1c1c1a}
.bg{fill:#fff}
.box{fill:#fff;stroke:#b9b7ae}
.res{fill:#e3f1f1;stroke:#2f7f86}
.par{fill:#f8efd9;stroke:#b08a2e}
.int{fill:#f7e6dd;stroke:#b3623c}
.ext{fill:#fafaf7;stroke:#8d8b84;stroke-dasharray:5 4}
.frame{fill:#f6f6f2;stroke:#cfcdc5}
.t{font-size:14px;font-weight:650}
.m{font-size:12.5px;font-weight:650;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.s{font-size:12px;fill:#55554f}
.cap{font-size:12px;font-weight:650;fill:#55554f;letter-spacing:.04em}
.ln{fill:none;stroke:#6b6b66;stroke-width:1.3}
.dash{stroke-dasharray:4 4}
.tip{fill:#6b6b66}
"""


def text(x, y, words, cls="s", anchor=""):
    anchor = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text class="{cls}" x="{x:g}" y="{y:g}"{anchor}>{escape(words)}</text>'


def box(x, y, w, h, title, lines=(), cls="box", title_cls="t", centred=False):
    """A rounded box with a title and lines below it."""
    tx, anchor = (x + w / 2, "middle") if centred else (x + 12, "")
    out = [f'<rect class="{cls}" x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="7"/>',
           text(tx, y + 22, title, title_cls, anchor)]
    out += [text(tx, y + 40 + 16 * i, line, "s", anchor) for i, line in enumerate(lines)]
    return "".join(out)


def arrow(path, dashed=False):
    return f'<path class="ln{" dash" if dashed else ""}" d="{path}" marker-end="url(#tip)"/>'


def document(width, height, aria, parts):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="{escape(aria)}">',
        f"<title>{escape(aria)}</title>", f"<style>{CSS}</style>",
        '<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        'orient="auto-start-reverse"><path class="tip" d="M0 0L10 5L0 10z"/></marker></defs>',
        f'<rect class="bg" width="{width}" height="{height}"/>', *parts, "</svg>"]) + "\n"


# ---- what the code says ---------------------------------------------------------------------------------------

def factory_steps():
    """The steps create_app calls, in their order: every `<step>.install(app, ...)` of app/__init__.py."""
    tree = ast.parse((ROOT / "app" / "__init__.py").read_text(encoding="utf-8"))
    create = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "create_app")
    return [n.func.value.id for n in ast.walk(create)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "install"
            and isinstance(n.func.value, ast.Name)]


def housekeeping_steps():
    """The names of the steps of one housekeeping round (app/housekeeping.py), in their order."""
    tree = ast.parse((ROOT / "app" / "housekeeping.py").read_text(encoding="utf-8"))
    loop = next(n for n in ast.walk(tree) if isinstance(n, ast.For) and isinstance(n.iter, ast.Tuple)
                and all(isinstance(e, ast.Tuple) and len(e.elts) == 2 for e in n.iter.elts))
    return [e.elts[0].value for e in loop.iter.elts]


def compose_services():
    """The services of deploy/docker/compose.yaml, without those of a second brand (profile "brand")."""
    lines = (ROOT / "deploy" / "docker" / "compose.yaml").read_text(encoding="utf-8").splitlines()
    start = lines.index("services:")
    names = []
    for line in lines[start + 1:]:
        if line and not line.startswith((" ", "#")):
            break
        found = re.match(r"  ([a-z][a-z0-9-]*):", line)
        if found and not found.group(1).startswith("brand-"):
            names.append(found.group(1))
    return names


# ---- figure 1: how a server runs --------------------------------------------------------------------------------

# the people in front: (x, w, class, title, line, what they ask)
CLIENTS = [
    (30, 230, "res", "Researchers and admins", "browsers, programs, AI agents", "main address, /api/v1, /mcp"),
    (272, 246, "par", "Participants", "browsers, diary app", "participants' address"),
    (530, 238, "int", "Interviewers", "without an account, by link", "own address (optional)"),
    (780, 150, "box", "Status page", "open to read", "status address"),
]

# the services of compose.yaml: name -> (x, y, w, h, class, lines)
SERVICES = {
    "nginx": (30, 150, 900, 56, "box",
              ["HTTPS; routes by host name and lets through only the paths of each side"]),
    "researcher": (30, 240, 230, 74, "res", ["researchers and admins,", "API and agent interface"]),
    "participant-a": (272, 240, 120, 74, "par", ["participation"]),
    "participant-b": (398, 240, 120, 74, "par", ["participation"]),
    "interviewer-a": (530, 240, 116, 74, "int", ["interviews,", "optional"]),
    "interviewer-b": (652, 240, 116, 74, "int", ["interviews,", "optional"]),
    "status": (780, 240, 150, 74, "box", ["checks every", "service each minute"]),
    "jobs": (30, 366, 165, 74, "box", ["work left in the", "queue, alerts"]),
    "housekeeping": (205, 366, 165, 74, "box", ["by the clock:", "deadlines, deletion"]),
    "compute": (380, 366, 165, 74, "box", ["estimations,", "without the database"]),
    "transcribe": (555, 366, 165, 74, "box", ["transcription, optional,", "reached only inside"]),
    "certbot": (730, 366, 200, 74, "box", ["renews the certificates"]),
    "db": (30, 490, 440, 78, "box", ["the data and the locks between containers; separate roles",
                                     "for migrations, the app, participants and interviewers"]),
}
SERVICE_TITLES = {"db": "db · PostgreSQL"}

OUTSIDE = ["Sign-in service (ORCID)", "AI service", "Mail server", "Timestamp service", "Data repositories",
           "Signed releases", "Certificate authority", "Webhook targets", "Operator's alert channel"]

ARIA_OPERATIONS = (
    "How a server runs: researchers, participants, interviewers and the status page each reach nginx under an "
    "address of their own. Behind it run one container for researchers, two for participants and optionally two for "
    "interviewers, the status service, the containers jobs, housekeeping, compute, transcribe and certbot, the "
    "PostgreSQL database and the volume with the uploaded files. Scripts on the host make backups, maintain and "
    "update the server.")


def operations():
    parts = []
    for x, w, cls, title, line, asks in CLIENTS:
        parts.append(box(x, 20, w, 52, title, [line], cls, centred=True))
        parts.append(arrow(f"M{x + w / 2:g} 72V149"))
        parts.append(text(x + w / 2 + 8, 100, asks))
    parts.append('<rect class="frame" x="20" y="120" width="920" height="560" rx="10"/>')
    parts.append(text(32, 139, "SERVER · DOCKER COMPOSE", "cap"))
    for name, (x, y, w, h, cls, lines) in SERVICES.items():
        parts.append(box(x, y, w, h, SERVICE_TITLES.get(name, name), lines, cls, "m"))
        if y == 240:
            parts.append(arrow(f"M{x + w / 2:g} 206V239"))
    parts.append(text(520, 336, "each pair restarts one after the other; a container loads only the pages of its "
                                "side", anchor="middle"))
    parts.append(text(480, 466, "the containers of the app read and write; compute and transcribe have no database",
                      anchor="middle"))
    parts += [arrow("M250 472V489"), arrow("M710 472V489")]
    parts.append(box(490, 490, 440, 78, "volume instance",
                     ["uploads, audio and computed results;", "every access goes through app/storage.py"],
                     title_cls="m"))
    parts.append(box(30, 590, 900, 72, "On the host",
                     ["backup.sh: dumps of the database · maintenance.sh: every night · update.sh: checks the signed "
                      "releases and", "carries out an update an admin asked for; the web app has neither Docker nor a "
                      "key for it"]))
    parts.append(text(960, 139, "OUTSIDE SERVICES", "cap"))
    for i, name in enumerate(OUTSIDE):
        y = 150 + 48 * i
        parts.append(f'<rect class="ext" x="960" y="{y}" width="180" height="38" rx="7"/>')
        parts.append(text(972, y + 24, name))
    parts.append(arrow("M940 361H959"))
    return document(1160, 700, ARIA_OPERATIONS, parts)


# ---- figure 2: the layers and their guard tests -----------------------------------------------------------------

# (y, h, class, title, lines)
LAYERS = [
    (92, 76, "res", "Pages · *_page.py, pages.py",
     ["A route reads the request, asks the logic and answers. It makes no query and changes no row itself.",
      "Each container loads only the blueprints of its side: researchers, participants or the interviewers' "
      "links."]),
    (190, 60, "box", "Web layer · *_web.py",
     ["What a field needs of the request without being a page: guards, the session, the way back."]),
    (272, 76, "box", "Logic · modules without routes",
     ["All queries and changes; values arrive as arguments. Files go through storage.py, locks through locks.py,",
      "work for later into the durable queues. The logic changes the session and leaves the commit to its "
      "caller."]),
    (370, 60, "box", "Computing core",
     ["Estimations, designs, statistics, file formats, element types. Knows neither Flask nor the database; "
      "type-checked."]),
    (452, 60, "box", "Models · app/models/",
     ["One module per area. The schema changes by Alembic migrations; each says whether old code can run against "
      "it (ROLLING)."]),
]

# the tests that hold the layers: (file under tests/platform/, what it keeps)
GUARDS = [
    ("test_layers.py", "no import upwards"),
    ("test_route_content.py", "no query, no write in a route"),
    ("test_web_access.py", "request only in the web layer"),
    ("test_transactions.py", "commit only in route or job"),
    ("test_types.py", "mypy over the computing core"),
    ("test_threads.py", "no thread in a web process"),
    ("test_storage.py", "files only through storage.py"),
    ("test_rolling_restart.py", "migrations fit a rolling restart"),
]

ARIA_LAYERS = (
    "The layers inside the app: create_app calls the steps of app/factory in a fixed order. Below, pages import the "
    "web layer and the logic, the logic imports the computing core and the models, never the other way round. Tests "
    "guard each of these rules with every change.")


def layers():
    steps = factory_steps()
    parts = [text(20, 24, "START: create_app CALLS THE STEPS OF app/factory/ IN THIS ORDER", "cap")]
    width = min(92, (900 - 8 * (len(steps) - 1)) / len(steps))
    for i, step in enumerate(steps):
        x = 20 + i * (width + 8)
        parts.append(f'<rect class="box" x="{x:g}" y="36" width="{width:g}" height="32" rx="7"/>')
        parts.append(text(x + width / 2, 57, step, "m", "middle"))
        if i:
            parts.append(arrow(f"M{x - 8:g} 52H{x - 1:g}"))
    for i, (y, h, cls, title, lines) in enumerate(LAYERS):
        parts.append(box(20, y, 900, h, title, lines, cls))
        if i:
            parts.append(arrow(f"M470 {LAYERS[i - 1][0] + LAYERS[i - 1][1]}V{y - 1}"))
    parts.append(text(482, 183, "imports, never the other way round"))
    parts.append(text(940, 104, "GUARD TESTS", "cap"))
    for i, (name, keeps) in enumerate(GUARDS):
        parts.append(box(940, 114 + 54 * i, 200, 48, name, [keeps], "ext", "m"))
    parts.append(text(940, 562, "Their lists of exceptions only shrink."))
    return document(1160, 580, ARIA_LAYERS, parts)


# ---- figure 3: work in the background ---------------------------------------------------------------------------

# where work is kept and who carries it out: (store, what is kept, runner, what it does)
WAYS = [
    ("table background_job", "kind of work, survey, account; never a key or a token",
     "container jobs", "alerts, seals, uploads to repositories, webhooks, test data"),
    ("tables mail_outbox, account_job", "invitations, reminders, requests about an account",
     "mail sender", "in researcher, paced per account; participants' mails by housekeeping"),
    ("marker files *.run.json", "estimations and large reports, with a heartbeat",
     "compute, report process", "estimations in compute; large reports in a process of their own"),
    ("row of the interview", "the state of its transcription",
     "container transcribe", "a queue of its own, without the database"),
]

# what each step of the housekeeping round does (the names come from app/housekeeping.py)
HOUSEKEEPING = {
    "close_due_surveys": "planned starts, the end of the field time, reminders that are due",
    "export_tables.sweep": "clears old export tables",
    "storage_usage.reconcile": "recounts the storage of each survey",
    "interview_transcribe.resume_stale": "takes up transcriptions that got stuck",
    "security_log.sweep": "shortens the security log",
    "transcribe_jobs.drain_cancels": "hands cancelled transcriptions on to transcribe",
    "participant_cleanup.drain": "carries out the clean-up steps noted for participations",
    "tool_downloads.sweep": "removes files of MCP links whose time is over",
    "api_tokens.sweep_answers": "removes the stored first answers of repeated API calls after a day",
}

ARIA_BACKGROUND = (
    "Work in the background: a page answers at once and leaves work in a table, a marker file or the row of an "
    "interview. The containers jobs, compute and transcribe and the mail sender pick it up. The container "
    "housekeeping runs a round of steps every minute. Administration, Background work reads all of these in one "
    "place.")


def background():
    parts = [text(20, 24, "TRIGGER", "cap"), text(280, 24, "KEPT DURABLY", "cap"),
             text(700, 24, "WHO CARRIES IT OUT", "cap"),
             box(20, 104, 210, 104, "A page", ["answers at once and leaves", "the work; no thread of its",
                                               "own in the web process"], "res")]
    for i, (store, kept, runner, does) in enumerate(WAYS):
        y = 40 + 72 * i
        parts.append(box(280, y, 360, 58, store, [kept], title_cls="m"))
        parts.append(box(700, y, 440, 58, runner, [does]))
        parts.append(arrow(f"M230 156H262V{y + 29}H279"))
        parts.append(arrow(f"M640 {y + 29}H699"))
    parts.append(text(646, 60, "picks up"))
    steps = housekeeping_steps()
    rows = (len(steps) + 1) // 2
    top, height = 352, 46 + 38 * rows
    parts.append(box(20, top + 40, 210, 60, "The clock", ["one round every minute"]))
    parts.append(arrow(f"M230 {top + 70}H279"))
    parts.append(f'<rect class="frame" x="280" y="{top}" width="860" height="{height}" rx="10"/>')
    parts.append(text(292, top + 22, "container housekeeping · each step by itself, one that fails does not stop "
                                     "the others", "t"))
    for i, step in enumerate(steps):
        x, y = 292 + 430 * (i // rows), top + 48 + 38 * (i % rows)
        parts.append(text(x, y, step, "m"))
        parts.append(text(x, y + 16, HOUSEKEEPING.get(step, "")))
    parts.append(arrow(f"M460 {top}V315", dashed=True))
    parts.append(text(470, 338, "takes up what got stuck"))
    foot = top + height + 14
    parts.append(box(280, foot, 860, 56, "Administration › Background work",
                     ["reads all of these in one place (app/background.py); it starts and repairs nothing"], "ext"))
    return document(1160, foot + 72, ARIA_BACKGROUND, parts)


FIGURES = {"operations": operations, "layers": layers, "background": background}


def words(name):
    """Every text of a figure, for the test."""
    return set(re.findall(r"<text[^>]*>([^<]*)</text>", FIGURES[name]()))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, figure in FIGURES.items():
        (OUT / f"{name}.svg").write_text(figure(), encoding="utf-8", newline="\n")
        print(f"docs/architecture/{name}.svg")


if __name__ == "__main__":
    main()
