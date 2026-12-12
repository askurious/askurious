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
    at = [page.index(text) for text in ("Forschende (", "Datenbank", "Webserver für die Teilnahme (", "Datensicherung")]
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
    for text in ("Interviewende (interview.askurious.de), Container A", "Webserver für die Teilnahme (ask.askurious.de)",
                 "Webserver für Interviewende (interview.askurious.de)", "Zertifikate (HTTPS, alle Adressen)"):
        assert text in page, text
    assert "nginx" not in page
    page = client.get("/", headers={"Accept-Language": "en"}).get_data(as_text=True)
    for text in ("Interviewers (interview.askurious.de), container A", "Web server for participation (ask.askurious.de)",
                 "Web server for interviewers (interview.askurious.de)", "Certificates (HTTPS, all addresses)"):
        assert text in page, text
    for de, en in status_node.NAMES.values():   # every name with a detail carries it in brackets at its end or before ", Container"
        assert ("(" in de) == ("(" in en)
