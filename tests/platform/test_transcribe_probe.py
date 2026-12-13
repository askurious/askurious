"""tools/transcribe_probe.py, the check after a deploy (deploy 2026-12-12): containers, transcription status, a probe job
only while the queue is empty, logs without Traceback or 500, /healthz; exit 1 as soon as one fails."""
import json
import sys
import wave
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import transcribe_probe as probe  # noqa: E402

HEALTHY = "askurious-researcher-1\tUp 4 minutes (healthy)\naskurious-nginx-1\tUp 50 seconds\n"


def fake(ps=HEALTHY, status=None, job=None, logs="", healthz="200"):
    calls = []

    def run(target, command, stdin=None, timeout=120):
        calls.append((command, stdin))
        if command.startswith("docker ps"):
            return 0, ps, ""
        if command.startswith("docker exec"):
            lines = [json.dumps({"step": "status", "status": status or {"state": "ready", "queued": 0, "running": 0}})]
            if job:
                lines.append(json.dumps(dict(step="probe", **job)))
            return 0, "\n".join(lines) + "\n", ""
        if " logs --since " in command:
            return 0, logs, ""
        if command.startswith("curl"):
            return 0, healthz, ""
        raise AssertionError(command)

    return run, calls


def test_everything_well_is_exit_0(capsys):
    run, calls = fake(job={"state": "done", "seconds": 6, "text": ""})
    assert probe.main(["server", "--host", "askurious.de"], run=run) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "healthz askurious.de: 200" in out
    script = next(stdin for command, stdin in calls if command.startswith("docker exec"))
    compile(script, "remote", "exec")  # the script sent to the container is valid Python
    assert "PROBE = True" in script and "FORCE = False" in script and "TRANSCRIBE_TOKEN" in script


def test_each_failure_makes_exit_1(capsys):
    assert probe.main(["s"], run=fake(ps="askurious-transcribe-1\tUp 3 seconds (health: starting)\n",
                                      job={"state": "done", "seconds": 1})[0]) == 1
    assert probe.main(["s"], run=fake(job={"state": "failed", "seconds": 1})[0]) == 1
    assert probe.main(["s"], run=fake(job={"state": "done", "seconds": 1},
                                      logs="x | Traceback (most recent call last):\n")[0]) == 1
    assert probe.main(["s", "--host", "a.de"], run=fake(job={"state": "done", "seconds": 1}, healthz="502")[0]) == 1
    assert "FAIL  containers: askurious-transcribe-1" in capsys.readouterr().out


def test_a_busy_queue_skips_the_probe_without_failing(capsys):
    run, _ = fake(status={"state": "busy", "queued": 1, "running": 1},
                  job={"state": "skipped", "reason": "queue not empty"})
    assert probe.main(["s"], run=run) == 0
    assert "skip  probe job: queue not empty" in capsys.readouterr().out


def test_the_tone_is_a_short_wav():
    with wave.open(BytesIO(probe.tone(1.0)), "rb") as w:
        assert (w.getnchannels(), w.getframerate(), w.getnframes()) == (1, 16000, 16000)


def test_container_lines_and_log_errors():
    assert probe.check_containers(["a\tUp 1 minute (healthy)", "b\tExited (1) 2 minutes ago",
                                   "c\tUp 2 minutes (unhealthy)"]) == ["b (Exited (1) 2 minutes ago)",
                                                                       "c (Up 2 minutes (unhealthy))"]
    assert probe.count_errors('ok\n"GET / HTTP/1.1" 500 12\nTraceback\n') == 2
