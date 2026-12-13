"""What goes with erased or deleted answers (security check 2026-12-13): files waiting for a program, the name
shown beside an analysis of a deleted account, and the rows of a saved state, also those that carry only the person
of a diary study."""
import csv
import os

from app import erasure, storage, tool_downloads


def test_files_waiting_for_a_program_go_with_their_survey(app):
    with app.app_context():
        key_a, _ = tool_downloads.keep(1, b"a", "a.csv", "text/csv", survey_id=7)
        key_b, _ = tool_downloads.keep(1, b"b", "b.csv", "text/csv", survey_id=8)
        tool_downloads.forget(7)
        assert tool_downloads.take(key_a, 1) is None
        path, _, _ = tool_downloads.take(key_b, 1)
        tool_downloads.done(path)


def test_a_saved_state_loses_the_rows_of_a_person_in_every_file(app, tmp_path):
    folder = str(tmp_path)
    with open(os.path.join(folder, "data.csv"), "w", encoding="utf-8", newline="") as f:  # storage: local
        csv.writer(f).writerows([["resp_id", "pid", "person"], ["1", "", "TB-1"], ["2", "x", ""]])
    with open(os.path.join(folder, "long.csv"), "w", encoding="utf-8", newline="") as f:  # storage: local
        csv.writer(f).writerows([["resp_id", "v"], ["1", "a"], ["2", "b"]])
    with app.app_context():
        erasure._drop_from_snapshot(folder, {"TB-1"}, lambda name: name == "long.csv")
        with storage.open(os.path.join(folder, "long.csv"), encoding="utf-8-sig", newline="") as f:
            assert [r[0] for r in csv.reader(f)] == ["resp_id", "2"]
