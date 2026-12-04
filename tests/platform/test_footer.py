"""The footer of the app: three links (imprint and privacy, accessibility, terms) and the status apart with a dot in
the colour of the whole, served by the status page (Ralf, 2026-10-17)."""
from app import status_node


def _footer(page):
    return page[page.index("<footer"):page.index("</footer>")]


def test_three_links_then_the_status(app, client):
    app.config["STATUS_URL"] = "https://status.example.org/"
    footer = _footer(client.get("/").data.decode())
    legal = footer[footer.index('class="footer-legal"'):]
    assert legal.index("/imprint") < legal.index("/accessibility") < legal.index("/terms/")
    assert 'href="/sources"' not in footer and "Lizenzen" not in footer
    assert '<a class="footer-status" href="https://status.example.org/"><img src="https://status.example.org/dot.svg"' in footer


def test_no_status_without_a_status_page(app, client):
    app.config["STATUS_URL"] = ""
    assert "footer-status" not in _footer(client.get("/").data.decode())


def test_dot_has_the_colour_of_the_whole(monkeypatch, tmp_path):
    monkeypatch.setenv("STATUS_CHECKS", "web=http:http://127.0.0.1:9/healthz")
    monkeypatch.setenv("STATUS_DB", str(tmp_path / "status.db"))
    monkeypatch.setattr(status_node.threading, "Thread", lambda *a, **k: type("T", (), {"start": lambda self: None})())
    node = status_node.create()
    c = node.test_client()
    r = c.get("/dot.svg")
    assert r.status_code == 200 and r.mimetype == "image/svg+xml" and "max-age=60" in r.headers["Cache-Control"]
    assert 'fill="#9e9e9e"' in r.get_data(as_text=True)          # no measurement yet
    store = status_node.Store(str(tmp_path / "status.db"))
    store.add([(int(status_node.time.time()), "web", 0, 0, "unreachable")])
    assert 'fill="#9e9e9e"' in c.get("/dot.svg").get_data(as_text=True)  # kept 30 s
    monkeypatch.setattr(status_node.time, "time", lambda real=status_node.time.time: real() + 31)
    assert 'fill="#c62828"' in c.get("/dot.svg").get_data(as_text=True)


def test_dot_takes_the_installations_colours(monkeypatch, tmp_path):
    """INSTANCE_OVERLAY/status_dot.json (instance_overlay/README.md): the main brand's dot in the installation's
    colours (RWTH Grün, Rot and Schwarz 50 % for askurious.de, Ralf 2026-12-04); anything but #rrggbb is left out."""
    import json

    (tmp_path / "overlay").mkdir()
    (tmp_path / "overlay" / "status_dot.json").write_text(json.dumps(
        {"ok": "#57AB27", "down": "#CC071E", "none": "#9C9E9F", "warn": "#F6A800", "extra": "red;"}), encoding="utf-8")
    monkeypatch.setenv("INSTANCE_OVERLAY", str(tmp_path / "overlay"))
    assert status_node.dot_colours() == {"ok": "#57AB27", "down": "#CC071E", "none": "#9C9E9F"}
    monkeypatch.setenv("STATUS_CHECKS", "web=http:http://127.0.0.1:9/healthz")
    monkeypatch.setenv("STATUS_DB", str(tmp_path / "status.db"))
    monkeypatch.setattr(status_node.threading, "Thread", lambda *a, **k: type("T", (), {"start": lambda self: None})())
    c = status_node.create().test_client()
    assert 'fill="#9C9E9F"' in c.get("/dot.svg").get_data(as_text=True)  # no measurement yet
    store = status_node.Store(str(tmp_path / "status.db"))
    store.add([(int(status_node.time.time()), "web", 0, 0, "unreachable")])
    monkeypatch.setattr(status_node.time, "time", lambda real=status_node.time.time: real() + 31)
    assert 'fill="#CC071E"' in c.get("/dot.svg").get_data(as_text=True)


def test_dot_keeps_the_codes_colours_without_or_with_a_broken_file(monkeypatch, tmp_path):
    monkeypatch.setenv("INSTANCE_OVERLAY", str(tmp_path))
    assert status_node.dot_colours() == {}
    (tmp_path / "status_dot.json").write_text("not json", encoding="utf-8")
    assert status_node.dot_colours() == {}
    (tmp_path / "status_dot.json").write_text('["#57AB27"]', encoding="utf-8")
    assert status_node.dot_colours() == {}
