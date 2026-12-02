"""Updates of this installation, for Administration > Server, section "Aktualisierung" (Ralf 2026-12-02).

The web app only reads here. On the Docker server deploy/docker/update_service.py (run every minute by update.sh from
the server user's crontab) writes into ~/askurious-status, the folder the researchers' container sees read-only next to
containers.json (CONTAINER_STATS, compose.yaml):

  releases.json  once a day (UPDATE_CHECK=0 in the .env: never): the platform's releases on GitHub with their signed
                 manifests, where the running code stands among them and which are offered (newer than the newest
                 one the running commit contains, and containing it themselves: never an older one).
  update.json    the state of the last request: the checks before an update ("Prüfen"), each with its result.

The page writes only a request into the table update_request (request_check), and only for a platform admin from
ADMIN_ORCIDS with UPDATE_FROM_WEB=1 in the configuration and a fresh sign-in (the route asks for it); the service takes
it within a minute. One request at a time.

Without the file (a server without Docker, a laptop) the section says that updates go by deploy there. No personal data
is in either file.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from app.lang import de_en

STALE = timedelta(days=2)           # the list comes once a day: older means the service stopped
VERSION = re.compile(r"^(\d{4})\.(\d{2})\.(\d+)$")


def version_key(version):
    m = VERSION.match(version or "")
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def _when(text):
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def _read(folder, name):
    try:
        with open(os.path.join(folder, name), encoding="utf-8") as f:  # storage: local (what the update service on this server writes)
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def error_text(code):
    """The service's short code of a failed request to GitHub, for the page."""
    if not code:
        return ""
    if code == "unreachable":
        return de_en("GitHub war nicht erreichbar", "GitHub could not be reached")
    if code.startswith("http_"):
        return de_en("GitHub antwortete mit {c}", "GitHub answered {c}", c=code[5:])
    return de_en("Antwort von GitHub nicht lesbar ({c})", "Answer from GitHub not readable ({c})", c=code)


def problem_text(code):
    """Why a release is not offered."""
    return {
        "no_manifest": de_en("ohne Manifest", "without manifest"),
        "unsigned": de_en("nicht signiert", "not signed"),
        "no_signers": de_en("keine Datei release-signers auf dem Server", "no file release-signers on the server"),
        "bad_signature": de_en("Signatur passt nicht", "signature does not match"),
        "bad_manifest": de_en("Manifest unbrauchbar", "manifest unusable"),
        "unknown_commit": de_en("Stand unbekannt", "state unknown"),
        "not_after_running": de_en("enthält den laufenden Stand nicht", "does not contain the running state"),
    }.get(code or "", code or "")


def may_request(config, user):
    """Whether `user` may leave requests: UPDATE_FROM_WEB on, and a platform admin of the configuration."""
    from app import accounts

    return bool(config.get("UPDATE_FROM_WEB")) and bool(user and user.orcid) and accounts.managed_by_config(user)


def pending():
    """The request not finished yet (open or taken), or None."""
    from app.extensions import db
    from app.models import UpdateRequest

    return db.session.scalars(db.select(UpdateRequest).where(
        UpdateRequest.state.in_((UpdateRequest.OPEN, UpdateRequest.TAKEN))).order_by(UpdateRequest.id)).first()


def request_check(user, version=None):
    """A request "check" for `version` (None: the newest offered); the caller commits. An error text when one is
    open already, else None."""
    from app.extensions import db
    from app.models import UpdateRequest

    if pending() is not None:
        return de_en("Ein Auftrag läuft schon; bitte warten, bis er fertig ist.",
                     "A request is already under way; please wait until it is done.")
    if version is not None and not VERSION.match(version):
        version = None
    db.session.add(UpdateRequest(kind=UpdateRequest.CHECK, version=version, user_id=user.id))
    db.session.flush()
    return None


def last_runs(limit=10):
    """The protocol, newest first: (run, name of the account or "")."""
    from app.extensions import db
    from app.models import UpdateRun, User

    rows = db.session.execute(db.select(UpdateRun, User.name).outerjoin(User, User.id == UpdateRun.user_id)
                              .order_by(UpdateRun.id.desc()).limit(limit)).all()
    return [(run, name or "") for run, name in rows]


def item_text(item):
    """One line of the checks of update.json, for the page."""
    key, d = item.get("key"), item.get("detail") or {}
    ok = item.get("ok")
    if key == "offered":
        return de_en("Version {v} wird angeboten", "Version {v} is offered", v=d.get("version") or "?") if ok else \
            de_en("Version {v} wird nicht angeboten", "Version {v} is not offered", v=d.get("version") or "?")
    if key == "package":
        return de_en("{v}: Signatur und Prüfsumme stimmen", "{v}: signature and checksum match", v=d.get("version")) \
            if ok else de_en("{v}: Signatur oder Prüfsumme stimmen nicht", "{v}: signature or checksum do not match",
                             v=d.get("version"))
    if key == "newer":
        return de_en("Neuer als der laufende Stand und enthält ihn", "Newer than the running state and contains it") \
            if ok else de_en("Enthält den laufenden Stand nicht", "Does not contain the running state")
    if key == "space":
        return de_en("Platz: {f} GB frei, nötig {n} GB", "Space: {f} GB free, {n} GB needed", f=d.get("free_gb"),
                     n=d.get("need_gb"))
    if key == "migrations":
        if not ok:
            return de_en("Migrationen: von {c} nicht rollend einzuspielen", "Migrations: cannot roll from {c}",
                         c=d.get("current") or "?")
        return de_en("Migrationen: {n}, rollend (bis {h})", "Migrations: {n}, rolling (up to {h})", n=d.get("pending"),
                     h=d.get("head") or "–") if d.get("pending") else de_en("Keine Migration", "No migration")
    if key == "postgres":
        tested = ", ".join(str(t) for t in d.get("tested") or [])
        return de_en("PostgreSQL {m}, vom Release getestet: {t}", "PostgreSQL {m}, tested by the release: {t}",
                     m=d.get("major") or "?", t=tested or "–")
    if key == "modules":
        mods = d.get("modules") or []
        if not mods:
            return de_en("Keine Zusatzmodule", "No add-on modules")
        names = ", ".join(f"{m.get('name')} ({m.get('api') or '?'})" for m in mods)
        if not d.get("hashed"):
            return de_en("Zusatzmodule ohne passende Prüfsumme in requirements.txt: {m}",
                         "Add-on modules without a matching checksum in requirements.txt: {m}", m=names)
        return de_en("Zusatzmodule passen zur Schnittstelle {a}: {m}", "Add-on modules fit interface {a}: {m}",
                     a=d.get("api"), m=names) if ok else \
            de_en("Zusatzmodule passen nicht zur Schnittstelle {a}: {m}", "Add-on modules do not fit interface {a}: {m}",
                  a=d.get("api"), m=names)
    if key == "overlay":
        if not d.get("needed"):
            return de_en("Einrichtungsdateien nicht verlangt", "Installation files not required")
        return de_en("Einrichtungsdateien vorhanden", "Installation files present") if ok else \
            de_en("Einrichtungsdateien fehlen (~/askurious-env/overlay)", "Installation files missing "
                  "(~/askurious-env/overlay)")
    if key == "lock":
        return de_en("Kein anderer Neustart läuft", "No other restart is running") if ok else \
            de_en("restart.lock ist gesetzt: Ein Neustart läuft oder die Sperre muss geprüft werden",
                  "restart.lock is set: a restart is running or the lock needs checking")
    if key == "jobs":
        return de_en("{n} Hintergrundarbeiten laufen; sie laufen danach weiter", "{n} background jobs running; they "
                     "carry on afterwards", n=d.get("n") or 0)
    if key == "terms":
        return de_en("Neue Nutzungsbedingungen ({v}): Forschende stimmen neu zu", "New terms of use ({v}): researchers "
                     "accept again", v=d.get("version"))
    if key == "whisper":
        return de_en("WhisperX-Image geändert: danach von Hand neu bauen", "WhisperX image changed: rebuild by hand "
                     "afterwards")
    if key == "from_web":
        return de_en("Abgelehnt: UPDATE_FROM_WEB=1 fehlt in der .env des Servers", "Refused: UPDATE_FROM_WEB=1 is "
                     "missing in the server's .env")
    return de_en("Prüfung unterbrochen ({w})", "Check interrupted ({w})", w=d.get("what") or key)


def _state(raw):
    """update.json for the page: the checks with their texts."""
    if not raw:
        return None
    items = [{"ok": i.get("ok"), "text": item_text(i)} for i in raw.get("items") or [] if isinstance(i, dict)]
    return {"kind": raw.get("kind"), "version": raw.get("version"), "running": raw.get("state") == "running",
            "ok": bool(raw.get("ok")), "time": _when(raw.get("time")), "checks": items,
            "path": [p for p in raw.get("path") or [] if VERSION.match(str(p))]}


def overview(stats_path, deployed, now=None):
    """What the section shows; None without CONTAINER_STATS (no Docker server). `deployed` is app._deployed_at()."""
    if not stats_path:
        return None
    folder = os.path.dirname(stats_path)
    now = now or datetime.now(timezone.utc)
    deployed = deployed or {}
    raw = _read(folder, "releases.json")
    state = _state(_read(folder, "update.json"))
    out = {"listed": raw is not None, "off": bool(raw) and raw.get("check") is False, "release": deployed.get("release"),
           "commit": deployed.get("id") or "", "at": deployed.get("at"), "after": None, "exact": False, "known": True,
           "current": True, "time": None, "stale": False, "error": "", "signers": True, "offers": [], "newest": None,
           "path": [], "migrations": 0, "not_rolling": [], "terms": False, "whisper": False, "postgres": [],
           "held": [], "state": state}
    if not raw or out["off"]:
        return out
    running = raw.get("running") or {}
    out["time"] = _when(raw.get("time"))
    out["stale"] = out["time"] is None or now - out["time"] > STALE
    out["error"] = error_text(raw.get("error"))
    out["signers"] = bool(raw.get("signers"))
    # worked out for another commit (a deploy since the last check): nothing offered until the service ran again
    out["current"] = bool(running) and (running.get("commit") or "") == out["commit"]
    if not out["current"]:
        return out
    out.update(after=running.get("after"), exact=bool(running.get("exact")), known=bool(running.get("known")))
    releases = [r for r in raw.get("releases") or [] if isinstance(r, dict) and VERSION.match(str(r.get("version")))]
    floor = version_key(out["after"]) if out["after"] else (0, 0, 0)
    offers = sorted((r for r in releases if r.get("offered") and r.get("verified")), key=lambda r: version_key(r["version"]))
    out["offers"] = offers
    out["held"] = [{"version": r["version"], "why": problem_text(r.get("problem"))} for r in releases
                   if not r.get("offered") and version_key(r["version"]) > floor]
    if offers:
        newest = offers[-1]
        out["newest"] = newest
        out["path"] = [out["release"] or out["after"] or out["commit"]] + [r["version"] for r in offers]
        out["migrations"] = sum(int(r.get("migrations") or 0) for r in offers)
        out["not_rolling"] = [m for r in offers for m in r.get("not_rolling") or []]
        from app import terms

        out["terms"] = any(r.get("terms_version") and r.get("terms_version") != terms.version() for r in offers)
        out["whisper"] = any(r.get("whisper_image_changed") for r in offers)
        out["postgres"] = newest.get("postgres") or []
    return out


def actions(config, user):
    """What the section offers this person beyond reading: {"may": bool, "off": bool (UPDATE_FROM_WEB not set),
    "pending": the open request or None, "runs": the protocol}."""
    from app.extensions import db

    url = db.engine.url
    if url.get_backend_name() == "postgresql" and url.database not in (None, "askurious"):
        # a brand with a database of its own: the service on the server reads the platform's database only
        return {"may": False, "off": True, "pending": None, "runs": []}
    may = may_request(config, user)
    return {"may": may, "off": not config.get("UPDATE_FROM_WEB"), "pending": pending(), "runs": last_runs()}
