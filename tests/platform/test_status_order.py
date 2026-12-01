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
    return re.findall(r"([a-z][a-z-]*)=(?:http|https|tcp|tls|whisper|age|absent):", block)


def test_the_servers_checks_come_out_by_what_they_are_for():
    keys = _keys((DOCKER / "compose.yaml").read_text("utf-8"))
    assert {"researcher", "interviewer-a", "interviewer-web", "wartung"} <= set(keys)
    assert ordered(keys) == ["researcher", "participant-a", "participant-b", "interviewer-a", "interviewer-b",
                             "jobs", "compute", "whisper", "db", "web", "interviewer-web", "cert", "backup", "wartung"]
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
    at = [page.index(text) for text in ("Forschende (", "Datenbank", "Webserver (nginx)", "Datensicherung")]
    assert at == sorted(at)
