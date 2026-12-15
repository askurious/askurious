"""The status page lists its services by what they are for, not in the order of STATUS_CHECKS (Ralf, 2026-12-01):
the sides people work on, what works behind them, the way in, the operation (app/status_node.py, ORDER)."""
import re
from pathlib import Path

from app import status_node
from app.status_node import ORDER, ordered

DOCKER = Path(__file__).resolve().parents[2] / "deploy" / "docker"


def _keys(text):
    block = text[text.index("STATUS_CHECKS: >-"):]
    block = block[:block.index("${BRAND_STATUS_CHECKS")]
    return re.findall(r"([a-z][a-z-]*)=(?:http|https|tcp|tls|transcribe|whisper|age|absent):", block)


def test_the_servers_checks_come_out_by_what_they_are_for():
    keys = _keys((DOCKER / "compose.yaml").read_text("utf-8"))
    assert {"researcher", "interviewer-a", "interviewer-web", "wartung"} <= set(keys)
    assert ordered(keys) == ["researcher", "participant-a", "participant-b", "interviewer-a", "interviewer-b",
                             "jobs", "compute", "transcribe", "db", "web", "interviewer-web", "cert", "backup", "wartung"]
    # the same with separate networks, which leave out the database and the maintenance switch
    separate = _keys((DOCKER / "isolation" / "networks.yaml").read_text("utf-8"))
    assert ordered(separate) == [k for k in ordered(keys) if k in separate]


def test_every_check_of_the_server_and_every_name_has_its_place():
    for file in ("compose.yaml", "isolation/networks.yaml"):
        assert set(_keys((DOCKER / file).read_text("utf-8"))) <= set(ORDER), file
    own = {k for k in status_node.NAMES if not k.startswith(status_node.STACK_PREFIX)}
    assert own == set(ORDER) and len(ORDER) == len(set(ORDER))
    # a brand's own containers stand where the main brand's do
    assert {k[len(status_node.STACK_PREFIX):] for k in status_node.NAMES if k.startswith(status_node.STACK_PREFIX)} <= set(ORDER)


def test_a_brands_checks_and_unknown_ones():
    keys = ["cert@polltergeist.de", "brand-backup", "new-thing", "web@polltergeist.de", "db", "brand-compute",
            "brand-researcher", "another", "brand-participant"]
    assert ordered(keys) == ["brand-researcher", "brand-participant", "brand-compute", "db", "web@polltergeist.de",
                             "cert@polltergeist.de", "brand-backup", "new-thing", "another"]


def test_the_page_uses_the_order(tmp_path, monkeypatch):
    monkeypatch.setenv("STATUS_CHECKS", "backup=age:/nowhere:9,web=http:http://127.0.0.1:9/healthz,"
                                         "db=tcp:127.0.0.1:9,researcher=http:http://127.0.0.1:9/healthz")
    monkeypatch.setenv("STATUS_DB", str(tmp_path / "status.db"))
    monkeypatch.setattr(status_node.threading, "Thread", lambda *a, **k: type("T", (), {"start": lambda self: None})())
    page = status_node.create().test_client().get("/", headers={"Accept-Language": "de"}).get_data(as_text=True)
    at = [page.index(text) for text in ("<h2>Forschende</h2>", "<h2>Datenbank</h2>", "<h2>Webserver für die Teilnahme</h2>",
                                        "<h2>Datensicherung</h2>")]
    assert at == sorted(at)


def test_names_follow_one_pattern(tmp_path, monkeypatch):
    """What it is for, then in brackets the address or what it does: the two web servers were called once by their
    address and once by their users (Ralf, 2026-12-01)."""
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://askurious.de")
    monkeypatch.setenv("STATUS_CHECKS", "web=https:https://ask.askurious.de/healthz,cert=tls:ask.askurious.de:443,"
                                         "interviewer-a=http:http://interviewer-a:8000/healthz,"
                                         "interviewer-web=https:https://interview.askurious.de/healthz")
    monkeypatch.setenv("STATUS_DB", str(tmp_path / "status.db"))
    monkeypatch.setattr(status_node.threading, "Thread", lambda *a, **k: type("T", (), {"start": lambda self: None})())
    client = status_node.create().test_client()
    page = client.get("/", headers={"Accept-Language": "de"}).get_data(as_text=True)
    # the part in brackets stands in small type under the name (Ralf, 2026-12-14: one row per service)
    for name, sub in (("Interviewende, Container A", "interview.askurious.de"), ("Webserver für die Teilnahme", "ask.askurious.de"),
                      ("Webserver für Interviewende", "interview.askurious.de"), ("Zertifikate", "HTTPS, alle Adressen")):
        assert f"<h2>{name}</h2>" in page and f'<span class="muted small">{sub}' in page, name
    assert "nginx" not in page
    page = client.get("/", headers={"Accept-Language": "en"}).get_data(as_text=True)
    for name, sub in (("Interviewers, container A", "interview.askurious.de"), ("Web server for participation", "ask.askurious.de"),
                      ("Web server for interviewers", "interview.askurious.de"), ("Certificates", "HTTPS, all addresses")):
        assert f"<h2>{name}</h2>" in page and f'<span class="muted small">{sub}' in page, name
    for de, en in status_node.NAMES.values():   # every name with a detail carries it in brackets at its end or before ", Container"
        assert ("(" in de) == ("(" in en)


def test_split_name():
    assert status_node.split_name("Teilnahme (ask.askurious.de), Container A") == ("Teilnahme, Container A", "ask.askurious.de")
    assert status_node.split_name("Wartungsseite (an während eines Deploys)") == ("Wartungsseite", "an während eines Deploys")
    assert status_node.split_name("Transkription") == ("Transkription", "")


def test_groups_are_parted_by_a_line():
    keys = ["researcher", "participant-a", "jobs", "db", "web", "cert", "new-thing"]
    marks = [s["group_start"] for s in status_node.grouped([{"key": k} for k in keys])]
    assert marks == [False, False, True, False, True, False, False]
    # a page without the people's sides starts without a line
    assert [s["group_start"] for s in status_node.grouped([{"key": "db"}, {"key": "cert@polltergeist.de"}])] == [False, True]


def test_one_row_per_service_with_one_axis_and_one_time(tmp_path, monkeypatch):
    """The time axis and the time of the last check stand once for the page (Ralf, 2026-12-14); a backup of one hour
    ago reads "1 Stunde"."""
    monkeypatch.setattr(status_node, "check", lambda kind, target: (True, 3, "1" if kind == "age" else ""))
    monkeypatch.setenv("STATUS_CHECKS", "researcher=http:http://127.0.0.1:9/healthz,backup=age:/nowhere:9")
    monkeypatch.setenv("STATUS_DB", str(tmp_path / "status.db"))
    monkeypatch.setattr(status_node.threading, "Thread", lambda *a, **k: type("T", (), {"start": lambda self: None})())
    app = status_node.create()
    status_node.run_checks(status_node.Store(str(tmp_path / "status.db")), status_node.parse_checks(
        status_node.os.environ["STATUS_CHECKS"]))
    page = app.test_client().get("/", headers={"Accept-Language": "de"}).get_data(as_text=True)
    assert page.count("vor 24 Std.") == 1 and page.count("jetzt") == 1
    assert "zuletzt " in page and "Letzte Prüfung" not in page
    assert "letzte vor 1 Stunde<" in page and "1 Stunden" not in page
    assert page.count('class="status-tick-tick"') >= 1 and page.count('<ol class="status-bars"') == 2


def test_axis_leaves_out_a_clock_near_either_end():
    """A clock just after "vor 24 Std." or just before "jetzt" lay over it (Ralf, 2026-12-15): it is left out, the
    others stay, and at least one clock is always shown."""
    def labels(first):
        start = 4 * 17 + first  # 17:00 plus `first` quarter hours
        bars = [{"at": f"{(start + i) // 4 % 24:02d}:{(start + i) % 4 * 15:02d}"} for i in range(96)]
        return [c["label"] for c in status_node.axis([{"bars": bars}]) if c["kind"] == "tick"]
    assert labels(2) == ["06:00", "12:00"]  # from 17:30: 18:00 after two bars is left out
    assert labels(20) == ["06:00", "12:00"]  # from 22:00: 18:00 under four hours before "jetzt" is left out
    assert labels(-28) == ["18:00"]  # from 10:00: 12:00 after two hours and 06:00 just before the end are left out
    assert labels(-20) == ["18:00", "06:00"]  # from 12:00: 12:00 itself is the start, 06:00 six hours before the end
    for first in range(96):
        assert labels(first), first
