"""No new thread in a web process, kept by a ratchet (architecture review 2026-11-29, E7).

A thread started in a request lives in the web process that answered it. That process ends with a deploy and is
renewed after about a thousand requests; the thread ends with it, without a trace. So work that has to be finished
keeps its state outside the process and is taken up again by someone: the markers of the estimations (app/jobs.py),
the tables mail_outbox and account_job with the housekeeping, the row of a transcription.

Read from the syntax tree of every module under app/: each `threading.Thread(...)`.

- KEPT names the modules whose threads are part of such a way or run in a process of their own, with the number of
  threads each has today and why it is fine. One more there, or a thread in a module not named, fails here.
- The threads without a rescue stand in tests/threads_rest.json, as a count per module. The list only shrinks:
  after moving such work to a way that is rescued

      python tests/platform/test_threads.py --update

  lowers the count. Never raise a count or add a module by hand.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:  # run as a script
    sys.path.insert(0, ROOT)

from tests.platform.test_layers import modules  # noqa: E402

REST = os.path.join(ROOT, "tests", "threads_rest.json")

# module: (threads, why a thread there is fine)
KEPT = {
    "app.jobs": (1, "the last way of an estimation when neither the Rechenknecht nor a process of its own takes it; "
                    "its marker has a sign of life, and jobs.settle computes a run that broke off once more"),
    "app.background_jobs": (1, "the second worker of the container \"jobs\": a process of its own that only carries out "
                               "the jobs of the table background_job"),
    "app.estimate": (1, "runs in the estimation process, not in a web process"),
    "app.estimate_store": (1, "the sign of life of a running estimation"),
    "app.compute": (1, "the estimation on this server when the Rechenknecht cannot be reached; rescued as in app.jobs"),
    "app.compute_node": (1, "the Rechenknecht: a process of its own that only computes"),
    "app.status_node": (1, "the status page: a process of its own that only checks"),
    "app.mailqueue": (1, "sends from the table mail_outbox; the housekeeping goes on where it stopped"),
    "app.account_jobs": (1, "works off the table account_job; the housekeeping goes on where it stopped"),
    "app.report_jobs": (1, "only waits for the child process that makes the report"),
    "app.paper_worker": (1, "only waits for the child process that reads the scans"),
    "app.interview.transcribe": (2, "the state stands in the row of the interview; the housekeeping takes a "
                                    "transcription that broke off up again (resume_stale)"),
}


def threads(source, path="<source>"):
    """The lines of every threading.Thread(...) or Thread(...) of a module."""
    found = []
    for node in ast.walk(ast.parse(source, path)):
        func = node.func if isinstance(node, ast.Call) else None
        if (isinstance(func, ast.Attribute) and func.attr == "Thread" and isinstance(func.value, ast.Name)
                and func.value.id == "threading") or (isinstance(func, ast.Name) and func.id == "Thread"):
            found.append(node.lineno)
    return sorted(found)


def now():
    """{module: number of threads it starts}, only modules that start one."""
    counts = {}
    for name, path in modules().items():
        with open(path, encoding="utf-8") as f:
            count = len(threads(f.read(), path))
        if count:
            counts[name] = count
    return counts


def rest():
    with open(REST, encoding="utf-8") as f:
        return json.load(f)


def test_no_new_thread_in_a_web_process():
    loose = rest()
    assert not set(loose) & set(KEPT)
    more = [f"{name}: {count} statt {KEPT[name][0] if name in KEPT else loose.get(name, 0)}"
            for name, count in sorted(now().items())
            if count > (KEPT[name][0] if name in KEPT else loose.get(name, 0))]
    assert not more, ("Ein Thread im Web-Prozess endet mit dem Prozess: Arbeit, die fertig werden muss, braucht einen "
                      "Zustand außerhalb und eine Rettung (tests/platform/test_threads.py): " + "; ".join(more))


def test_the_rest_list_only_shrinks():
    counts = now()
    fewer = [f"{name}: {counts.get(name, 0)} statt {count}" for name, count in sorted(rest().items())
             if counts.get(name, 0) < count]
    assert not fewer, ("Weniger Threads ohne Rettung als in tests/threads_rest.json notiert, bitte die Liste senken: "
                       "python tests/platform/test_threads.py --update (" + "; ".join(fewer[:5]) + ")")


def test_the_kept_modules_still_have_their_threads():
    counts = now()
    gone = [name for name, (count, _) in sorted(KEPT.items()) if counts.get(name, 0) < count]
    assert not gone, "KEPT in tests/platform/test_threads.py nennt mehr Threads, als es gibt: " + ", ".join(gone)


def test_the_rule_sees_what_it_should():
    source = ("import threading\nfrom threading import Thread\n\n\n"
              "def a():\n    threading.Thread(target=a, daemon=True).start()\n\n\n"
              "def b():\n    t = Thread(target=a)\n    lock = threading.Lock()\n    pool.Thread()\n")
    assert threads(source) == [6, 10]


def update():
    """Lower the counts of tests/threads_rest.json to what the code has now; never raises one."""
    counts, old = now(), rest()
    new = {name: min(count, counts.get(name, 0)) for name, count in old.items() if counts.get(name, 0)}
    with open(REST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(new, f, indent=1, sort_keys=True)
        f.write("\n")
    return old, new


if __name__ == "__main__":
    if "--update" in sys.argv:
        before, after = update()
        print(f"tests/threads_rest.json: {sum(before.values())} -> {sum(after.values())} threads without a rescue")
    else:
        print(json.dumps(now(), indent=1, sort_keys=True))
