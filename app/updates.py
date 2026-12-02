"""Updates of this installation, for Administration > Server, section "Aktualisierung" (Ralf 2026-12-02).

The web app only reads here. On the Docker server deploy/docker/update_service.py (run every minute by update.sh from
the server user's crontab) writes into ~/askurious-status, the folder the researchers' container sees read-only next to
containers.json (CONTAINER_STATS, compose.yaml):

  releases.json  once a day (UPDATE_CHECK=0 in the .env: never): the platform's releases on GitHub with their signed
                 manifests, where the running code stands among them and which are offered (newer than the newest
                 one the running commit contains, and containing it themselves: never an older one).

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


def overview(stats_path, deployed, now=None):
    """What the section shows; None without CONTAINER_STATS (no Docker server). `deployed` is app._deployed_at()."""
    if not stats_path:
        return None
    folder = os.path.dirname(stats_path)
    now = now or datetime.now(timezone.utc)
    deployed = deployed or {}
    raw = _read(folder, "releases.json")
    out = {"listed": raw is not None, "off": bool(raw) and raw.get("check") is False, "release": deployed.get("release"),
           "commit": deployed.get("id") or "", "at": deployed.get("at"), "after": None, "exact": False, "known": True,
           "current": True, "time": None, "stale": False, "error": "", "signers": True, "offers": [], "newest": None,
           "path": [], "migrations": 0, "not_rolling": [], "terms": False, "whisper": False, "postgres": [],
           "held": []}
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
