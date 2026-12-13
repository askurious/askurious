"""The check after a deploy, over SSH from the machine that deployed (deploy 2026-12-12, until then by hand):

    python tools/transcribe_probe.py <ssh-target> [--audio file.wav] [--language de] [--host askurious.de ...]

1. every container of the stack runs, and every one with a health check is healthy;
2. the transcription service answers its status (/v1/status, with the token of its own container);
3. a probe job goes through the whole pipeline: a short recording (--audio, a recording free to use, never an
   interview; without it a generated tone, whose transcript may stay empty), polled until it ends, then deleted;
   only while the queue is empty, unless --force;
4. no Traceback and no answer 500 in the logs of the last minutes (--since);
5. /healthz of every --host answers 200 (curl on the server, to its own nginx).

Exit 0 when all hold, 1 otherwise, each step on a line of its own. Reads nothing of the .env and changes nothing but
its own probe job."""
import argparse
import base64
import io
import json
import math
import shlex
import struct
import subprocess
import sys
import wave
from pathlib import Path

COMPOSE = "cd ~/askurious/deploy/docker && . ./compose-env.sh >/dev/null 2>&1; docker compose"

# runs inside the transcription container (python -): the token comes from the container's own environment
REMOTE = r'''
import json, os, time, urllib.request, uuid
TOKEN = (os.environ.get("TRANSCRIBE_TOKEN") or os.environ.get("WHISPER_TOKEN") or "").strip()
BASE = "http://127.0.0.1:8091"


def call(method, path, data=None, ctype=None):
    headers = {"Authorization": "Bearer " + TOKEN}
    if ctype:
        headers["Content-Type"] = ctype
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=60) as answer:
        body = answer.read()
        return json.loads(body) if body else None


def report(**values):
    print(json.dumps(values), flush=True)


status = call("GET", "/v1/status")
report(step="status", status=status)
if PROBE and (FORCE or (status.get("queued", 0) == 0 and status.get("running", 0) == 0)):
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in (("model", MODEL), ("language", LANGUAGE), ("align", "false"), ("diarize", "false"))]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="probe.wav"\r\n'
                 'Content-Type: audio/wav\r\n\r\n'.encode() + AUDIO + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    started = time.time()
    job = call("POST", "/v1/jobs", b"".join(parts), "multipart/form-data; boundary=" + boundary)["id"]
    state = {}
    try:
        while time.time() - started < LIMIT:
            state = call("GET", "/v1/jobs/" + job)
            if state.get("state") not in ("queued", "running"):
                break
            time.sleep(2)
    finally:
        call("DELETE", "/v1/jobs/" + job)
    result = state.get("result") or {}
    text = result.get("text", "") if isinstance(result, dict) else ""
    report(step="probe", state=state.get("state"), seconds=round(time.time() - started), text=text[:200])
elif PROBE:
    report(step="probe", state="skipped", reason="queue not empty")
'''


def tone(seconds=3.0, rate=16000):
    """A short WAV of a 440 Hz tone: a recording nobody spoke, for a probe without --audio."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
                               for i in range(int(seconds * rate))))
    return out.getvalue()


def remote_script(audio, *, probe=True, force=False, model="cohere-nano", language="de", limit=600):
    head = (f"AUDIO = __import__('base64').b64decode({base64.b64encode(audio).decode()!r})\n"
            f"PROBE = {probe!r}\nFORCE = {force!r}\nMODEL = {model!r}\nLANGUAGE = {language!r}\nLIMIT = {limit!r}\n")
    return head + REMOTE


def ssh(target, command, stdin=None, timeout=120):
    run = subprocess.run(["ssh", target, command], input=stdin, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=timeout)
    return run.returncode, run.stdout, run.stderr


def check_containers(lines):
    """`docker ps -a` lines "name<TAB>status": the names that do not run or are not healthy."""
    bad = []
    for line in lines:
        if "\t" not in line:
            continue
        name, status = line.split("\t", 1)
        if not status.startswith("Up") or "unhealthy" in status or "health: starting" in status:
            bad.append(f"{name} ({status})")
    return bad


def count_errors(log):
    return sum(1 for line in log.splitlines() if "Traceback" in line or " 500 " in line)


def main(argv=None, run=ssh):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", help="SSH alias or user@host of the server")
    parser.add_argument("--audio", help="a short WAV free to use (never an interview); default a generated tone")
    parser.add_argument("--language", default="de")
    parser.add_argument("--model", default="cohere-nano")
    parser.add_argument("--container", default="askurious-transcribe-1")
    parser.add_argument("--since", default="15m", help="how far back the logs are read (docker compose logs --since)")
    parser.add_argument("--host", action="append", default=[], help="a public name whose /healthz must answer 200")
    parser.add_argument("--force", action="store_true", help="probe even while the queue has jobs")
    parser.add_argument("--no-probe", action="store_true", help="status only, no probe job")
    args = parser.parse_args(argv)
    failed = False

    def say(ok, text):
        nonlocal failed
        failed = failed or not ok
        print(("ok    " if ok else "FAIL  ") + text)

    code, out, err = run(args.target, "docker ps -a --format '{{.Names}}\t{{.Status}}'")
    bad = check_containers(out.splitlines()) if code == 0 else [err.strip() or "docker ps failed"]
    say(not bad, "containers: " + (", ".join(bad) if bad else f"{len(out.splitlines())} running and healthy"))

    audio = Path(args.audio).read_bytes() if args.audio else tone()
    script = remote_script(audio, probe=not args.no_probe, force=args.force, model=args.model, language=args.language)
    code, out, err = run(args.target, f"docker exec -i {shlex.quote(args.container)} python -", stdin=script, timeout=720)
    steps = {}
    for line in out.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        steps[item.get("step")] = item
    status = steps.get("status", {}).get("status")
    say(code == 0 and bool(status) and status.get("state") in ("ready", "busy"),
        f"transcription status: {status or err.strip()[-200:]}")
    probe = steps.get("probe")
    if probe and probe.get("state") == "skipped":
        print(f"skip  probe job: {probe.get('reason')}")
    elif not args.no_probe:
        done = bool(probe) and probe.get("state") == "done"
        say(done, f"probe job: {probe.get('state') if probe else 'no answer'}"
                  + (f" after {probe['seconds']} s, text: {probe.get('text')!r}" if probe else ""))

    code, out, err = run(args.target, f"{COMPOSE} logs --since {shlex.quote(args.since)} 2>&1", timeout=180)
    errors = count_errors(out) if code == 0 else -1
    say(errors == 0, f"logs since {args.since}: " + (f"{errors} Tracebacks/500" if errors >= 0 else err.strip()[-200:]))

    for host in args.host:
        q = shlex.quote(host)
        code, out, _ = run(args.target, f"curl -sk -o /dev/null -w '%{{http_code}}' --resolve {q}:443:127.0.0.1 https://{q}/healthz")
        say(out.strip() == "200", f"healthz {host}: {out.strip() or 'no answer'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
