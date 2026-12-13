"""Files too large for an answer through MCP (Ralf 2026-12-12: "Es sollte keinen Unterschied in den Fähigkeiten
zwischen REST und MCP geben"): instead of refusing such a file, the tool of a request (app/api/tools_page.py) keeps it
here and answers with a link. The file is the one the tool would have sent, data about persons already masked as for
an AI agent (never the unmasked file of /api/v1).

- kept in the storage area "tool-downloads" for LIFETIME, under a hash of its key (a listing of the folder does not
  give the key away), with the token that asked;
- fetched once, with the same token in the header "Authorization: Bearer …" (GET /mcp/files/<key>, app/mcp.py): a
  link alone, another token, a revoked or expired token gets nothing; after the first fetch the file is gone;
- at most PER_TOKEN files waiting per token (the oldest goes first);
- removed when its time is over: by the next keep or take, and by the housekeeping round (sweep);
- removed at once when participations of its survey are erased, deleted by the retention period or the survey is
  deleted (forget; security check 2026-12-13): a waiting link never hands out what is no longer there;
- the file of a data set computed as a job (app/agent_tools.py, start_data_job) waits READY_WAIT under the call that started it
  (keep_ready) until the agent calls again, which turns it into such a link (issue).
"""
import contextlib
import hashlib
import json
import os
import secrets
import time

from app import storage

LIFETIME = 15 * 60  # seconds a link holds
PER_TOKEN = 3       # files waiting per token
READY_WAIT = 3600   # seconds the file of a job waits for the agent's next call


def _folder():
    folder = storage.area("tool-downloads")
    storage.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def _base(key):
    return os.path.join(_folder(), hashlib.sha256(key.encode("utf-8")).hexdigest())


def _meta(path):
    try:
        with storage.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _drop(base):
    for suffix in (".body", ".json", ".taken"):
        with contextlib.suppress(FileNotFoundError):
            storage.remove(base + suffix)


def _waiting():
    """(base, meta) of every file still kept, oldest first."""
    folder = _folder()
    found = []
    for name in storage.listdir(folder):
        if name.endswith(".json"):
            base = os.path.join(folder, name[:-5])
            meta = _meta(base + ".json")
            found.append((base, meta))
    return sorted(found, key=lambda x: (x[1] or {}).get("kept", 0))


def sweep(now=None):
    """Removes every file whose time is over (and leftovers without their description). For the housekeeping round."""
    now = time.time() if now is None else now
    folder = _folder()
    for base, meta in _waiting():
        if meta is None or meta.get("expires", 0) <= now:
            _drop(base)
    for name in storage.listdir(folder):
        base = os.path.join(folder, name.rsplit(".", 1)[0])
        if not storage.exists(base + ".json"):
            # a file left without its description (a crash between the two writes, a fetch that broke off)
            with contextlib.suppress(OSError):
                if now - storage.getmtime(os.path.join(folder, name)) > LIFETIME:
                    storage.remove(os.path.join(folder, name))


def _store(base, token_id, body, name, mime, seconds, survey_id=None):
    sweep()
    mine = [b for b, meta in _waiting() if meta and meta.get("token") == token_id]
    for old in mine[:max(0, len(mine) - PER_TOKEN + 1)]:
        _drop(old)
    now = time.time()
    with storage.open_private(base + ".body", "wb") as f:
        f.write(body)
    meta = {"token": token_id, "name": name, "mime": mime, "bytes": len(body), "kept": now, "expires": now + seconds,
            "survey": survey_id}
    with storage.open_private(base + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f)
    return meta["expires"]


def keep(token_id, body, name, mime, survey_id=None):
    """Keeps `body` for the token `token_id`: (key, seconds since the epoch when the link ends). survey_id: the survey
    the file comes from (forget)."""
    key = secrets.token_urlsafe(32)
    return key, _store(_base(key), token_id, body, name, mime, LIFETIME, survey_id)


def keep_ready(token_id, ref, body, name, mime, survey_id=None):
    """The file of a job (app/agent_tools.py, start_data_job) for the token `token_id`, waiting READY_WAIT for the call that asks
    for it again (issue)."""
    _store(_base("ready:" + ref), token_id, body, name, mime, READY_WAIT, survey_id)


def forget(survey_id):
    """Removes every file still waiting that came from the survey `survey_id` (participations erased or deleted, the
    survey deleted). A file already being sent is not held back."""
    if survey_id is None:
        return
    for base, meta in _waiting():
        if meta and meta.get("survey") == survey_id:
            _drop(base)


def issue(ref, token_id):
    """The file a job kept for `ref`, now as a link of its own: (key, end) for the token `token_id`, else None."""
    ready = _base("ready:" + ref)
    meta = _meta(ready + ".json")
    if meta is None or meta.get("token") != token_id or meta.get("expires", 0) <= time.time():
        return None
    key = secrets.token_urlsafe(32)
    base = _base(key)
    try:  # one call gets it: the first rename wins
        storage.rename(ready + ".body", base + ".body")
    except FileNotFoundError:
        return None
    meta = {**meta, "kept": time.time(), "expires": time.time() + LIFETIME}
    with storage.open_private(base + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f)
    with contextlib.suppress(FileNotFoundError):
        storage.remove(ready + ".json")
    return key, meta["expires"]


def take(key, token_id):
    """The file of `key` for the token `token_id`, once: (path of the file to send, name, mime) or None. The caller
    sends the file and then calls done(path). Another token gets None and leaves the file where it is."""
    if not isinstance(key, str) or not 20 <= len(key) <= 100:
        return None
    sweep()
    base = _base(key)
    meta = _meta(base + ".json")
    if meta is None or meta.get("token") != token_id or meta.get("expires", 0) <= time.time():
        return None
    try:  # only one fetch gets it: the first rename wins, every other finds no file
        storage.rename(base + ".body", base + ".taken")
    except FileNotFoundError:
        return None
    with contextlib.suppress(FileNotFoundError):
        storage.remove(base + ".json")
    return base + ".taken", meta.get("name") or "file", meta.get("mime") or "application/octet-stream"


def open_taken(path):
    """The file of take(), open for reading."""
    return storage.open(path, "rb")


def done(path):
    """The file of take() was sent (or the sending broke off): it goes."""
    with contextlib.suppress(OSError):  # gone already, or still held open here: the sweep takes it later
        storage.remove(path)
