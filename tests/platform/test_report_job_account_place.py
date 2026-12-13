"""A report written in the background keeps the account's own place of the page that started it (security check
2026-12-13): the place of the computer and the account's place both go to the child, so one account cannot start one
report after the other while the first still runs."""
import io
import json
import os

import pytest
from flask import g

from app import heavy, report_jobs


@pytest.mark.skipif(os.name == "nt", reason="file descriptors are passed on only on POSIX")
def test_both_places_go_to_the_child(app, tmp_path, monkeypatch):
    seen = {}

    class Child:
        stdin = io.BytesIO()

        def wait(self):
            return 0

    def popen(args, **options):
        seen["fds"] = options.get("pass_fds")
        child = Child()
        child.stdin = type("In", (io.BytesIO,), {"close": lambda self: seen.update(body=self.getvalue())})()
        return child

    monkeypatch.setattr(report_jobs.subprocess, "Popen", popen)
    with open(tmp_path / "slot", "a+b") as slot, open(tmp_path / "account", "a+b") as account:  # storage: local
        with app.test_request_context("/"):
            g._heavy_place = heavy._Place(None, slot, account)
            report_jobs._spawn({})
        payload = json.loads(seen["body"])
        assert payload["account_fd"] == account.fileno() and set(seen["fds"]) == {slot.fileno(), account.fileno()}
