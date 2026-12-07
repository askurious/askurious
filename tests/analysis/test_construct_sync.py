"""Sync with the construct catalogue (app/construct_sync.py, Administration > Konstrukte > Katalog): a signed manifest
is shown first and then taken; it becomes the active catalogue (construct_catalog.active()), the toolbox follows it,
going back pins the release before. Signed here with a key of the test's own (never the catalogue's)."""
import base64
import copy
import hashlib
import json
from datetime import datetime

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app import construct_catalog as catalog
from app import construct_sync, construct_sync_web, constructs
from app.extensions import db
from app.models import Construct, ConstructSync


@pytest.fixture
def signer(monkeypatch):
    """sign(manifest) -> (bytes, signature text), with a key the catalogue's verification is set to for the test."""
    secret = Ed25519PrivateKey.generate()
    key_id = b"\x11" * 8
    raw = secret.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    monkeypatch.setattr(catalog, "PUBLIC_KEY", base64.b64encode(b"Ed" + key_id + raw).decode())
    monkeypatch.setattr(catalog, "PQ_PUBLIC_KEY", "")  # Ed25519 alone; pq_signer sets an ML-DSA key of its own

    def sign(manifest, comment=None):
        data = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
        comment = comment or f"askurious-constructs {manifest['release']}"
        sig = secret.sign(hashlib.blake2b(data, digest_size=64).digest())
        glob = secret.sign(sig + comment.encode())
        text = (f"untrusted comment: test\n{base64.b64encode(b'ED' + key_id + sig).decode()}\n"
                f"trusted comment: {comment}\n{base64.b64encode(glob).decode()}\n")
        return data, text

    yield sign
    catalog.invalidate()


def _next_release():
    """The snapshot with: kamb's question corrected (2.1), a new open construct, aub withdrawn, a new licensed one."""
    m = copy.deepcopy(catalog.manifest())
    m["release"], m["commit"] = "2026.12.0", "a" * 40
    kamb = next(c for c in m["constructs"] if c["key"] == "kamb")
    kamb["version"] = "2.1"
    kamb["versions"].insert(0, {"version": "2.1"})
    kamb["wording"]["de"]["question"] = "Bewerten Sie den Beitrag mithilfe der folgenden Begriffspaare."
    kamb["hash"]["wording"]["de"] = catalog.wording_hash(kamb["wording"]["de"])
    age = next(c for c in m["constructs"] if c["key"] == "age")
    new = copy.deepcopy(age)
    new.update(key="alter2", id="ask:alter2", version="1.0", versions=[{"version": "1.0"}])
    new["name"] = {"de": "Alter, zweite Fassung", "en": "Age, second version"}
    m["constructs"].append(new)
    aub = next(c for c in m["constructs"] if c["key"] == "aub")
    aub["status"] = "retired"
    asku = next(c for c in m["constructs"] if c["key"] == "asku")
    lic = copy.deepcopy(asku)
    lic.update(key="lizenz2", id="ask:lizenz2", licence={**asku["licence"], "permission_required": True})
    m["constructs"].append(lic)
    return m


def test_preview_then_take_a_newer_release(app, signer):
    with app.app_context():
        data, sig = signer(_next_release())
        row = construct_sync.prepare(data, sig, "upload", "test")
        assert row.status == ConstructSync.PREVIEW
        kinds = {c["key"]: c["kind"] for c in row.changes}
        assert kinds == {"kamb": "wording", "alter2": "new", "aub": "retired", "lizenz2": "new"}
        assert catalog.release()[0] == "2026.11.0"  # a preview changes nothing yet
        assert "lizenz2" not in constructs.NOT_SHARED
        construct_sync.apply(row)
        assert catalog.release()[0] == "2026.12.0"
        assert "lizenz2" in constructs.NOT_SHARED and "lizenz2" in constructs.INSTRUMENTS
        kamb = constructs.get("kamb")
        assert kamb.version == "2.1" and kamb.catalog_release == "2026.12.0" and kamb.source == "catalog"
        assert kamb.spec["texts"]["de"]["question"].startswith("Bewerten Sie den Beitrag")
        assert constructs.get("alter2") is not None
        aub = db.session.scalar(db.select(Construct).filter_by(key="aub"))
        assert aub.visibility == "retired" and constructs.get("aub") is None  # kept for surveys, out of the toolbox
        assert constructs.find("aub") is not None
        assert "aub" not in [c.key for c in constructs.search()]


def test_a_construct_missing_from_a_release_is_kept_as_withdrawn(app, signer):
    with app.app_context():
        m = copy.deepcopy(catalog.manifest())
        m["release"] = "2026.12.0"
        m["constructs"] = [c for c in m["constructs"] if c["key"] != "kamb"]
        row = construct_sync.prepare(*signer(m), "upload")
        assert {c["key"]: c["kind"] for c in row.changes} == {"kamb": "retired"}
        assert next(c for c in row.manifest["constructs"] if c["key"] == "kamb")["status"] == "retired"


def test_a_bad_signature_takes_nothing(app, signer):
    with app.app_context():
        data, sig = signer(_next_release())
        with pytest.raises(construct_sync.SyncError, match="Signatur ungültig"):
            construct_sync.prepare(data + b" ", sig, "upload")
        with pytest.raises(construct_sync.SyncError):
            construct_sync.prepare(data, "", "upload")
        assert catalog.release()[0] == "2026.11.0"
        rows = db.session.scalars(db.select(ConstructSync)).all()
        assert [r.status for r in rows] == ["failed", "failed"] and all(r.manifest is None for r in rows)


def test_licensed_wording_in_a_manifest_is_refused(app, signer):
    with app.app_context():
        m = _next_release()
        next(c for c in m["constructs"] if c["key"] == "asku")["wording"] = {"de": {"question": "x"}}
        with pytest.raises(construct_sync.SyncError, match="asku"):
            construct_sync.prepare(*signer(m), "upload")


def test_going_back_pins_the_release_before(app, signer):
    with app.app_context():
        first = {**copy.deepcopy(catalog.manifest()), "release": "2026.11.1"}  # the same constructs, a new release
        construct_sync.apply(construct_sync.prepare(*signer(first), "upload"))
        construct_sync.apply(construct_sync.prepare(*signer(_next_release()), "upload"))
        assert constructs.get("kamb").version == "2.1"
        row = construct_sync.undo()
        assert row.release == "2026.11.1" and catalog.release()[0] == "2026.11.1"
        assert construct_sync.pin() == "2026.11.1" and construct_sync.pinned_by_setting()
        kamb = constructs.get("kamb")
        assert kamb.version == "2.0" and kamb.spec["texts"]["de"]["question"].startswith("Bewerten Sie den Artikel")
        aub = db.session.scalar(db.select(Construct).filter_by(key="aub"))
        assert aub.visibility == "public"  # back in the toolbox
        construct_sync.unpin()
        db.session.commit()  # the page commits (unpin leaves it to its caller)
        assert construct_sync.pin() is None


def test_fetching_from_a_folder_respects_the_pin(app, signer, tmp_path):
    with app.app_context():
        data, sig = signer(_next_release())
        (tmp_path / "manifest.json").write_bytes(data)
        (tmp_path / "manifest.json.sig").write_text(sig, encoding="utf-8")
        app.config.update(CONSTRUCTS_SOURCE=str(tmp_path), CONSTRUCTS_PIN="2026.11.0")
        try:
            with pytest.raises(construct_sync.SyncError, match="2026.11.0"):
                construct_sync.check()
            app.config["CONSTRUCTS_PIN"] = ""
            row = construct_sync.check()
            assert row.status == ConstructSync.PREVIEW and row.source.endswith("manifest.json")
        finally:
            app.config.update(CONSTRUCTS_SOURCE="off", CONSTRUCTS_PIN="")


def test_the_same_release_again_changes_nothing(app, signer):
    with app.app_context():
        row = construct_sync.prepare(*signer(copy.deepcopy(catalog.manifest())), "upload")
        assert row.status == ConstructSync.UNCHANGED and row.release == "2026.11.0" and row.manifest is None


def test_off_fetches_nothing(app):
    with app.app_context():
        with pytest.raises(construct_sync.SyncError, match="abgeschaltet"):
            construct_sync.check()


def test_redirects_are_followed_and_each_checked(app, monkeypatch):
    from app import webservice

    calls = []

    def fake(method, url, body=None, headers=None, timeout=None, max_bytes=None):
        calls.append(url)
        if "github.com" in url:
            return 302, {"location": "https://objects.example/file"}, b""
        return 200, {}, b"content"

    monkeypatch.setattr(webservice, "fetch_full", fake)
    with app.app_context():
        assert construct_sync._get("https://github.com/x/manifest.json", 100) == b"content"
        assert calls == ["https://github.com/x/manifest.json", "https://objects.example/file"]
    monkeypatch.setattr(webservice, "fetch_full", lambda *a, **k: (302, {"location": "https://github.com/again"}, b""))
    with app.app_context(), pytest.raises(construct_sync.SyncError, match="Weiterleitungen"):
        construct_sync._get("https://github.com/x", 100)


def test_nightly_once_a_night_and_only_outside_requests(app, signer, tmp_path):
    with app.app_context():
        data, sig = signer(_next_release())
        (tmp_path / "manifest.json").write_bytes(data)
        (tmp_path / "manifest.json.sig").write_text(sig, encoding="utf-8")
        app.config["CONSTRUCTS_SOURCE"] = str(tmp_path)
        try:
            noon = datetime(2026, 11, 10, 11, 0)   # 12:00 in Berlin
            night = datetime(2026, 11, 10, 2, 0)   # 03:00 in Berlin
            assert construct_sync_web.nightly(noon) is None
            before = catalog.release()
            row = construct_sync_web.nightly(night)
            # fetched and laid out for a site admin, never taken by the night itself (audit 2026-11-20)
            assert row.status == ConstructSync.PREVIEW and row.trigger == "auto"
            assert catalog.release() == before and construct_sync.waiting().id == row.id
            assert construct_sync_web.nightly(night) is None  # once a night
            row.created_at = night  # as if fetched that night (the row carries the real time)
            db.session.commit()
            # the next night finds the same release: still one preview waiting, the one of the night before goes
            again = construct_sync_web.nightly(datetime(2026, 11, 11, 2, 0))
            assert again.status == ConstructSync.PREVIEW and again.id != row.id
            assert [r.id for r in db.session.scalars(db.select(ConstructSync).filter_by(status=ConstructSync.PREVIEW))] == [again.id]
            construct_sync.apply(again)  # the site admin takes it
            assert catalog.release() != before and construct_sync.waiting() is None
        finally:
            app.config["CONSTRUCTS_SOURCE"] = "off"
    with app.test_request_context("/surveys/1"):
        assert construct_sync_web.nightly(datetime(2026, 11, 11, 2, 0)) is None  # never in someone's request


def test_admin_page_and_preview(app, client, signer):
    page = client.get("/admin/constructs").data.decode()
    assert 'id="katalog"' in page and "2026.11.0" in page and "im Programm enthalten" in page
    assert "Manifest-Datei hochladen" in page and "Jetzt abgleichen" not in page  # CONSTRUCTS_SOURCE=off in the tests
    with app.app_context():
        data, sig = signer(_next_release())
    from io import BytesIO

    answer = client.post("/admin/constructs/catalog", data={"action": "upload", "manifest": (BytesIO(data), "manifest.json"),
                                                             "signature": (BytesIO(sig.encode()), "manifest.json.sig")},
                         content_type="multipart/form-data")
    assert answer.status_code == 302 and "/admin/constructs/catalog/" in answer.headers["Location"]
    preview = client.get(answer.headers["Location"]).data.decode()
    assert "Release 2026.12.0 übernehmen?" in preview and "zurückgezogen" in preview and "Wortlaut" in preview
    taken = client.post(answer.headers["Location"])
    assert taken.status_code == 302
    page = client.get("/admin/constructs").data.decode()
    assert "Geändert mit 2026.12.0" in page and "Signatur geprüft" in page and "Rückgängig auf" not in page
    bad = client.post("/admin/constructs/catalog", data={"action": "upload", "manifest": (BytesIO(data + b" "), "m.json"),
                                                          "signature": (BytesIO(sig.encode()), "m.json.sig")},
                      content_type="multipart/form-data", follow_redirects=True).data.decode()
    assert "Signatur ungültig" in bad


def test_the_active_catalogue_is_looked_up_once_per_window(app, signer):
    """CONSTRUCT_CATALOG_SECONDS: within the window a process asks the database no second time (a page that counts
    its queries, tests/editor/test_item_page_queries.py, saw one more when the 30 s ran out between two calls); a sync
    in this process looks anew at once."""
    from sqlalchemy import event

    with app.app_context():
        catalog.invalidate()
        catalog.active()
        seen = []
        listener = lambda *args: seen.append(args[2])  # noqa: E731
        event.listen(db.engine, "before_cursor_execute", listener)
        try:
            catalog.active()
            catalog.active()
        finally:
            event.remove(db.engine, "before_cursor_execute", listener)
        assert not [s for s in seen if "construct_sync" in s]
        construct_sync.apply(construct_sync.prepare(*signer(_next_release()), "upload"))
        assert catalog.release()[0] == "2026.12.0"


def test_the_operators_are_told_once_per_waiting_release(app, signer, tmp_path, monkeypatch):
    """The note about a release that waits for a site admin goes out once per release, from the housekeeping process
    (no request), with the address of its preview."""
    from app import notify

    told = []
    monkeypatch.setattr(notify, "slack", lambda text, blocks=None: told.append((text, blocks)))
    with app.app_context():
        data, sig = signer(_next_release())
        (tmp_path / "manifest.json").write_bytes(data)
        (tmp_path / "manifest.json.sig").write_text(sig, encoding="utf-8")
        app.config["CONSTRUCTS_SOURCE"] = str(tmp_path)
        try:
            first = construct_sync.sync("auto")
            second = construct_sync.sync("auto")
        finally:
            app.config["CONSTRUCTS_SOURCE"] = "off"
        assert first.status == second.status == ConstructSync.PREVIEW
        assert len(told) == 1 and "wartet auf Freigabe" in told[0][0]
        assert f"/admin/constructs/catalog/{first.id}" in json.dumps(told[0][1])


@pytest.fixture
def pq_signer(monkeypatch):
    """pq_sign(data) -> text of manifest.json.mldsa, with an ML-DSA-65 key the catalogue is set to for the test."""
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

    secret = MLDSA65PrivateKey.generate()
    raw = secret.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    monkeypatch.setattr(catalog, "PQ_PUBLIC_KEY", base64.b64encode(raw).decode())
    return lambda data, context=catalog.PQ_CONTEXT: base64.b64encode(secret.sign(data, context)).decode() + "\n"


def test_without_a_post_quantum_key_the_ed25519_signature_suffices(app, signer, monkeypatch):
    monkeypatch.setattr(catalog, "PQ_PUBLIC_KEY", "")
    assert catalog.verify_pq_signature(b"", "", "") is False
    with app.app_context():
        assert construct_sync.prepare(*signer(_next_release()), "upload").status == ConstructSync.PREVIEW


def test_the_catalogue_carries_the_post_quantum_key_of_askurious_constructs():
    """The ML-DSA-65 key of the catalogue's releases (mldsa.pub in askurious-constructs, 2026-12-07)."""
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey

    MLDSA65PublicKey.from_public_bytes(base64.b64decode(catalog.PQ_PUBLIC_KEY, validate=True))
    assert catalog.PQ_PUBLIC_KEY.startswith("i5Cgz9ucl1NH") and catalog.PQ_PUBLIC_KEY.endswith("AsAsm/Xl/bGy3c6IW1/AXRaxA=")


def test_with_a_post_quantum_key_both_signatures_must_hold(app, signer, pq_signer):
    """Once the catalogue's ML-DSA-65 key is set, a release counts only with both signatures (2026-12-07): a missing,
    foreign or changed post-quantum signature takes nothing, nor does one made for another context."""
    with app.app_context():
        data, sig = signer(_next_release())
        for pq, why in (("", "fehlt|missing"), (pq_signer(data + b" "), "stimmt nicht|does not match"),
                        (pq_signer(data, b"other"), "does not match"), ("not base64!", "unreadable")):
            with pytest.raises(construct_sync.SyncError, match=why):
                construct_sync.prepare(data, sig, "upload", "", pq)
        row = construct_sync.prepare(data, sig, "upload", "", pq_signer(data))
        assert row.status == ConstructSync.PREVIEW
        with pytest.raises(construct_sync.SyncError, match="Signatur ungültig"):
            construct_sync.prepare(data + b" ", sig, "upload", "", pq_signer(data + b" "))  # Ed25519 still counts


def test_fetching_with_a_post_quantum_key_reads_its_signature(app, signer, pq_signer, tmp_path):
    with app.app_context():
        data, sig = signer(_next_release())
        (tmp_path / "manifest.json").write_bytes(data)
        (tmp_path / "manifest.json.sig").write_text(sig, encoding="utf-8")
        app.config.update(CONSTRUCTS_SOURCE=str(tmp_path), CONSTRUCTS_PIN="")
        try:
            with pytest.raises(construct_sync.SyncError, match="nicht lesbar|not readable"):
                construct_sync.check()
            (tmp_path / "manifest.json.mldsa").write_text(pq_signer(data), encoding="utf-8")
            assert construct_sync.check().status == ConstructSync.PREVIEW
        finally:
            app.config.update(CONSTRUCTS_SOURCE="off", CONSTRUCTS_PIN="")


def test_upload_asks_for_the_post_quantum_signature_once_its_key_is_set(app, client, signer, pq_signer):
    from io import BytesIO

    page = client.get("/admin/constructs").data.decode()
    assert 'name="pq_signature"' in page
    with app.app_context():
        data, sig = signer(_next_release())
    answer = client.post("/admin/constructs/catalog", data={
        "action": "upload", "manifest": (BytesIO(data), "manifest.json"),
        "signature": (BytesIO(sig.encode()), "manifest.json.sig"),
        "pq_signature": (BytesIO(pq_signer(data).encode()), "manifest.json.mldsa")}, content_type="multipart/form-data")
    assert answer.status_code == 302 and "/admin/constructs/catalog/" in answer.headers["Location"]
