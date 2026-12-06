"""Isolation between the containers (security review 2026-12-06): the own addresses of the installation stay known
when a name server is slow, the interviewers' containers share no network with the participants', a further brand's
container never reaches into the uploads of the main one, and the Rechenknecht reads no body without a fitting
signature header."""
import io
import socket
import time
from pathlib import Path

import pytest

from app import compute_node, webservice

ROOT = Path(__file__).parents[2]


@pytest.fixture
def fresh_own(monkeypatch):
    monkeypatch.setitem(webservice._own, "key", None)
    monkeypatch.setitem(webservice._own, "good", None)
    monkeypatch.setitem(webservice._own, "ttl", 0)


def _dns(table, slow=()):
    def getaddrinfo(host, port, *a, **k):
        if host in slow:
            time.sleep(1)
        if host not in table:
            raise socket.gaierror(socket.EAI_NONAME, "unknown")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (table[host], port))]
    return getaddrinfo


def test_a_slow_own_name_keeps_the_last_good_addresses(app, monkeypatch, fresh_own):
    monkeypatch.setattr(webservice, "OWN_TIMEOUT", 0.3)
    with app.test_request_context():
        app.config.update(PARTICIPANT_BASE_URL="https://ask.example.org", INTERVIEWER_BASE_URL="https://iv.example.org")
        assert {"ask.example.org", "iv.example.org"} <= webservice.own_hosts()
        monkeypatch.setattr(socket, "getaddrinfo", _dns({"ask.example.org": "198.51.100.7", "iv.example.org": "198.51.100.8"}))
        good = webservice._own_ips()
        assert {str(ip) for ip in good} >= {"198.51.100.7", "198.51.100.8"}
        monkeypatch.setitem(webservice._own, "ttl", 0)  # due again
        monkeypatch.setattr(socket, "getaddrinfo", _dns({"ask.example.org": "198.51.100.7"}, slow={"iv.example.org"}))
        assert webservice._own_ips() >= good  # never emptied by a name that did not answer


def test_without_any_known_own_address_a_slow_name_refuses_the_call(app, monkeypatch, fresh_own):
    monkeypatch.setattr(webservice, "OWN_TIMEOUT", 0.3)
    with app.test_request_context():
        app.config.update(PARTICIPANT_BASE_URL="https://ask.example.org")
        monkeypatch.setattr(socket, "getaddrinfo", _dns({}, slow={"ask.example.org"}))
        with pytest.raises(webservice.Unreachable):
            webservice._own_ips()


def test_the_interviewers_have_networks_of_their_own():
    text = (ROOT / "deploy/docker/isolation/networks.yaml").read_text(encoding="utf-8")
    for service in ("interviewer-a", "interviewer-b"):
        line = text[text.index(f"  {service}:\n"):].splitlines()[1]
        assert "frontend: {}" not in line.replace("interviewer-front", "") and "backend: {}" not in line.replace("interviewer-back", "")
    for service in ("participant-a", "participant-b"):
        line = text[text.index(f"  {service}:\n"):].splitlines()[1]
        assert "interviewer" not in line
    assert "  interviewer-back: {internal: true}" in text


def test_a_brand_never_reaches_the_main_uploads():
    for name, guard in (("participant", "if ($participant_pool != participant) { return 404; }"),
                        ("researcher", "if ($researcher_pool != researcher) { return 404; }")):
        conf = (ROOT / f"deploy/docker/nginx/locations/{name}.conf").read_text(encoding="utf-8")
        block = conf[conf.index("location ^~ /_protected_media/ {"):]
        assert guard in block[:block.index("\n    }")]


def test_the_rechenknecht_reads_no_body_without_a_signature_header():
    node = compute_node.create(secret="s" * 32, callback="", inline=True)
    read = []
    client = node.test_client()

    class Body(io.BytesIO):
        def read(self, *a):
            read.append(1)
            return b""

    r = client.post("/auftrag", input_stream=Body(), headers={"Content-Length": "1000000"})
    assert r.status_code == 403 and read == []
