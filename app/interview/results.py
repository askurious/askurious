"""Evaluation of the stored interviews of an interview guide ("Interviews erheben", part 2; concept
interviewleitfaden-konzept.md, version 2 section 6): case overview, coverage, notes per Leitfrage, duration per
Themenblock, and the exports (case overview as CSV, notes as Word and as text files with time marks).

The coverage describes the conversations, not their contents: which Leitfragen were asked or came up by themselves
in which interview, and how often each aspect came up. It helps to check the guide after the first interviews
(Helfferich, 2011; Kruse, 2015): an aspect that never comes up by itself may belong to the concrete questions.
Time marks are written as #hh:mm:ss-0#, the form of the transcription rules of Dresing & Pehl (2018), so that notes
and transcript can be put side by side in MAXQDA or f4analyse.

The case overview (CSV) keeps its columns and values as they are in every language (as the other data exports); the
notes as Word and text files describe in the language of the person who downloads (app.items.base.reader), the
guide's texts and answers stay in the survey's language."""
import csv
import io
import statistics
import zipfile
from collections.abc import Iterable, Sequence
from typing import Any

from app.interview import base as interview
from app.interview import data as interview_data
from app.items.base import in_lang, plain, reader
from app.units import round_half_up

DRESING_PEHL = ("Dresing, T., & Pehl, T. (2018). Praxisbuch Interview, Transkription & Analyse: Anleitungen und "
                "Regelsysteme für qualitativ Forschende (8. Aufl.). Eigenverlag. https://www.audiotranskription.de/praxisbuch")
# "filtered": "skipped" set by a filter "Nur stellen, wenn …" (answers[id]["by"] == "filter", app/interview/gate.py)
STATE_MARK = {"asked": "●", "spontaneous": "◐", "skipped": "○", "filtered": "–"}
STATE_WORD: dict[str | None, str] = {  # also the CSV's values
    "asked": "gestellt", "spontaneous": "von selbst angesprochen", "skipped": "nicht gestellt",
    "filtered": "nicht gestellt (Filter)"}
STATE_WORD_EN: dict[str | None, str] = {"asked": "asked", "spontaneous": "raised spontaneously", "skipped": "not asked",
                 "filtered": "not asked (filter)"}


def state_of(answer: Any) -> str | None:
    """The state of a Leitfrage in an interview as the results show it: "filtered" for one a filter left out."""
    answer = answer or {}
    if answer.get("state") == "skipped" and answer.get("by") == "filter":
        return "filtered"
    return answer.get("state")


def state_words(ui: str | None = None) -> dict[str | None, str]:
    """STATE_WORD in the reader's language (the page's if not given)."""
    return STATE_WORD_EN if reader(ui) == "en" else STATE_WORD


def stamp(seconds: float | None) -> str:
    """#hh:mm:ss-0# (Dresing & Pehl)."""
    s = int(seconds or 0)
    return f"#{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}-0#"


def rows(survey: Any, trials: bool = False) -> list[Any]:
    return [r for r in interview_data.interviews(survey) if trials or r.source == "real"]


def questions(survey: Any) -> list[tuple[Any, list[Any]]]:
    """[(block, [Leitfragen])] in the order of the guide."""
    return [(b, [i for i in b.items if i.type == "guide_question"]) for b in interview.guide_blocks(survey)]


def answer_text(item: Any, answer: Any, lang: str | None) -> str:
    if answer in (None, "", [], {}):
        return ""
    if item.type in interview.TASK_ITEM_TYPES:  # a ranking reads "1 Preis, 2 Qualität" (app/interview/tasks.py)
        from app.interview import tasks as interview_tasks

        return interview_tasks.result_text(item, answer, lang)
    kind = item.kind
    if kind.pipeable(item):
        return plain(kind.pipe_text(item, answer, lang)) or str(answer)
    return str(answer)


def coverage(survey: Any, interviews: Sequence[Any]) -> list[dict[str, Any]]:
    """Per Leitfrage: the state in each interview, and per aspect the share of interviews in which it came up. An
    Unterfrage is marked ("sub") to stand indented under its Leitfrage (concept unterfragen, E6)."""
    out = []
    for block, items in questions(survey):
        subs = {i.id for i, main in interview.outline(block) if main is not None}
        rows_ = []
        for item in items:
            states = [state_of((r.answers or {}).get(str(item.id))) for r in interviews]
            aspects = []
            for rid, text in item.kind.rows(item, "aspects"):
                n = sum(1 for r in interviews if rid in (((r.answers or {}).get(str(item.id)) or {}).get("aspects") or []))
                aspects.append({"text": text, "n": n, "share": n / len(interviews) if interviews else 0})
            rows_.append({"item": item, "states": states, "aspects": aspects, "sub": item.id in subs,
                          "met": sum(1 for s in states if s in ("asked", "spontaneous"))})
        out.append({"block": block, "rows": rows_})
    return out


def durations(survey: Any, interviews: Iterable[Any]) -> list[dict[str, Any]]:
    """Per Themenblock: planned minutes, median and range of the minutes spent. Interviews with a corrected duration stay out: their times per block belong to the clock as it ran (a window
    left open puts hours into the last block); "left_out" counts them."""
    interviews = list(interviews)
    measured = [r for r in interviews if interview_data.correction(r) is None]
    out = []
    for block in interview.guide_blocks(survey):
        spent: list[Any] = [((r.interview or {}).get("blocks") or {}).get(str(block.id)) for r in measured]
        spent = [s / 60 for s in spent if s]
        out.append({"block": block, "planned": interview.planned_minutes(block), "n": len(spent),
                    "median": statistics.median(spent) if spent else None,
                    "low": min(spent) if spent else None, "high": max(spent) if spent else None,
                    "left_out": len(interviews) - len(measured)})
    return out


def notes(survey: Any, interviews: Iterable[Any]) -> list[dict[str, Any]]:
    """Per Leitfrage the notes and time marks of all interviews, with the identifier."""
    out = []
    for block, items in questions(survey):
        subs = {i.id for i, main in interview.outline(block) if main is not None}
        for item in items:
            entries = []
            for r in interviews:
                note = ((r.answers or {}).get(str(item.id)) or {}).get("note")
                marks = [m for m in (r.interview or {}).get("marks") or [] if m.get("item") == str(item.id)]
                if note or marks:
                    entries.append({"label": (r.interview or {}).get("label"), "note": note or "", "marks": marks})
            out.append({"block": block, "item": item, "entries": entries, "sub": item.id in subs})
    return out


def general_notes(interviews: Iterable[Any]) -> list[tuple[Any, Any]]:
    """[(identifier, note)] of the notes on the whole interview (Ralf 2026-10-30)."""
    return [((r.interview or {}).get("label"), (r.interview or {}).get("note")) for r in interviews if (r.interview or {}).get("note")]


def _fitting(item: Any) -> list[tuple[int, dict[str, Any]]]:
    """[(n, concrete question)] of the concrete questions with the switch "trifft zu" (those with Nachfragen and those
    a condition names, concept bedingung-konkrete-frage E), n counting all concrete questions (without their
    Nachfragen) from 1."""
    return [(p["n"], p) for p in item.kind.probe_tree(item, ui="de") if p["fit"]]


def answer_items(survey: Any) -> list[Any]:
    """The elements whose answers the case overview shows as the type's export columns: the tasks of the
    Themenblöcke (app/interview/tasks.py), then the Kurzfragebogen and the Postskript."""
    from app.interview import tasks as interview_tasks

    return [i for i in interview_tasks.tasks(survey) + interview_data.form_items(survey) if i.kind.collects_answer]


def overview_columns(survey: Any, used: bool | None = None) -> list[tuple[str, str]]:
    """The columns of the case overview: meta data, per Leitfrage its state and its aspects (0/1), the tasks and the
    forms with the export columns of their types (a ranking: <code>_<option> = rank)."""
    cols = [("kennung", "Kennung"), ("probe", "Probeinterview (1 = ja)"), ("datum", "Datum"), ("form", "Interviewform"),
            ("dauer_min", "Dauer in Minuten (korrigiert, sonst gemessen)"),
            ("dauer_gemessen_min", "Dauer in Minuten, wie die Interview-Uhr sie gemessen hat"),
            ("dauer_korrigiert", "Dauer korrigiert (1 = ja)"), ("interviewt_von", "interviewt von"), ("einwilligung", "Einwilligung"),
            ("tonaufnahme", "Tonaufnahme erlaubt (1 = ja)"), ("beendet", "beendet (1 = ja)")]
    for _, items in questions(survey):
        for item in items:
            cols.append((f"{item.code}_stand", f"{plain(item.text('question'))[:80]}: Stand"))
            for n, (rid, text) in enumerate(item.kind.rows(item, "aspects"), start=1):
                cols.append((f"{item.code}_a{n}", f"Aspekt „{text}“ (1 = vorgekommen)"))
            # "trifft zu" of a concrete question with Nachfragen or named by a condition (bedingungen-leitfaden B, E)
            for n, p in _fitting(item):
                cols.append((f"{item.code}_k{n}_zu", f"Konkrete Frage „{plain(p['text'])[:60]}“ trifft zu (1 = ja, 0 = nein)"))
    for item in answer_items(survey):
        cols += item.kind.export_columns(item)
    if _screen_used(survey) if used is None else used:  # the interviewee's own screen (app/interview/screen.py): who gave each task's result (E8)
        from app.interview import tasks as interview_tasks

        for item in interview_tasks.tasks(survey):
            cols += [(f"{item.code}_quelle", f"Aufgabe {item.code}: eingegeben von (Interviewende, Teilnehmerbildschirm, "
                                             "Teilnehmerbildschirm, vom Interviewenden geändert)"),
                     (f"{item.code}_dauer_s", f"Aufgabe {item.code}: Sekunden vom Zeigen auf dem Teilnehmerbildschirm bis zum Ergebnis")]
    return cols


def _screen_used(survey: Any) -> bool:
    from app.interview import screen as interview_screen

    return interview_screen.used(survey)


def source_mark(row: Any, item: Any, ui: str | None = None) -> str:
    """"(Teilnehmerbildschirm)" or "(Teilnehmerbildschirm, vom Interviewenden geändert)" after a task's result given on
    the interviewee's own screen (app/interview/screen.py, E8); "" for one entered in the interview view."""
    from app.interview import screen as interview_screen

    which = interview_screen.source(row, item)
    if which not in ("screen", "changed"):
        return ""
    return "(" + in_lang(reader(ui), *interview_screen.SOURCE_WORDS[which]) + ")"


def overview_row(survey: Any, r: Any, used: bool | None = None) -> dict[str, Any]:
    from app.interview.base import MODES

    meta: Any = r.interview or {}  # a dict; a missing mode reads as ""
    row = {"kennung": meta.get("label", ""), "probe": int(r.source == "test"), "datum": meta.get("date", ""),
           "form": MODES.get(meta.get("mode"), ""), "dauer_min": round_half_up(interview_data.duration_seconds(r) / 60, 1),
           "dauer_gemessen_min": round_half_up(interview_data.measured_seconds(r) / 60, 1),
           "dauer_korrigiert": int(interview_data.correction(r) is not None),
           "interviewt_von": meta.get("by_name", ""), "einwilligung": (meta.get("consent") or {}).get("form", ""),
           "tonaufnahme": int(bool((meta.get("consent") or {}).get("audio"))), "beendet": int(r.status == "completed")}
    for _, items in questions(survey):
        for item in items:
            a = (r.answers or {}).get(str(item.id)) or {}
            row[f"{item.code}_stand"] = STATE_WORD.get(state_of(a), "")
            for n, (rid, _) in enumerate(item.kind.rows(item, "aspects"), start=1):
                row[f"{item.code}_a{n}"] = int(rid in (a.get("aspects") or []))
            fits = a.get("fits") or {}
            for n, p in _fitting(item):
                row[f"{item.code}_k{n}_zu"] = int(fits[p["id"]]) if p["id"] in fits else ""
    for item in answer_items(survey):
        answer = (r.answers or {}).get(str(item.id))
        if answer is not None:
            row.update(item.kind.export_values(item, answer))
    if _screen_used(survey) if used is None else used:
        from app.interview import screen as interview_screen
        from app.interview import tasks as interview_tasks

        for item in interview_tasks.tasks(survey):
            which = interview_screen.source(r, item)
            row[f"{item.code}_quelle"] = interview_screen.SOURCE_WORDS[which][0] if which else ""
            taken = interview_screen.seconds_taken(r, item)
            row[f"{item.code}_dauer_s"] = "" if taken is None else taken
    return row


def overview_csv(survey: Any, trials: bool = False) -> str:
    from app.export import safe_text

    # whether the interviewee's screen was used, once for the file: it loads every interview, and per row that was
    # K + 1 loads of all K interviews with their transcripts (performance audit 2026-11-11)
    used = _screen_used(survey)
    cols = overview_columns(survey, used)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow([c for c, _ in cols])
    for r in rows(survey, trials):
        values = overview_row(survey, r, used)
        # formula protection like the other exports: a typed answer starting with "=" is no formula in Excel
        writer.writerow(["" if values.get(c) is None else safe_text(values.get(c)) for c, _ in cols])
    return "﻿" + buf.getvalue()


def notes_text(survey: Any, r: Any, ui: str | None = None) -> str:
    """One interview as plain text: meta data, per Leitfrage stand, aspects, note and time marks, the forms. The frame
    in the reader's language `ui` (reader())."""
    ui = reader(ui)
    meta: Any  # a dict; a missing mode reads as ""
    lang, meta = survey.default_language, r.interview or {}
    modes, words = (interview.MODES_EN if ui == "en" else interview.MODES), state_words(ui)
    lines = [f"Interview {meta.get('label', '')} · {meta.get('date', '')} · {modes.get(meta.get('mode'), '')}"
             + in_lang(ui, " · Dauer ca. {n} Min. · ", " · duration approx. {n} min · ",
                       n=interview_data.minutes(interview_data.duration_seconds(r))) + f"{meta.get('by_name', '')}", ""]
    if meta.get("note"):  # the note on the whole interview (Ralf 2026-10-30)
        lines += [in_lang(ui, "== Notizen zum ganzen Interview ==", "== Notes on the whole interview =="), meta["note"], ""]
    for block, items in questions(survey):
        lines.append(f"== {block.title()} ==")
        for item in items:
            a = (r.answers or {}).get(str(item.id)) or {}
            lines.append(f"[{item.code}] {plain(item.text('question'))}")
            if a.get("state"):
                lines.append(in_lang(ui, "Stand: {s}", "Status: {s}", s=words.get(state_of(a), a["state"])))
            names = dict(item.kind.rows(item, "aspects"))
            if a.get("aspects"):
                lines.append(in_lang(ui, "Aspekte: ", "Aspects: ") + "; ".join(names.get(x, x) for x in a["aspects"]))
            if a.get("note"):
                lines.append(in_lang(ui, "Notiz: ", "Note: ") + a["note"])
            for m in [m for m in meta.get("marks") or [] if m.get("item") == str(item.id)]:
                lines.append(f"{stamp(m['t'])} {m.get('text', '')}".rstrip())
            lines.append("")
        for task in [i for i in block.items if i.type in interview.TASK_ITEM_TYPES]:  # app/interview/tasks.py
            text = answer_text(task, (r.answers or {}).get(str(task.id)), lang)
            if text:
                mark = source_mark(r, task, ui)  # given on the interviewee's own screen (app/interview/screen.py)
                lines += [in_lang(ui, "[{code}] Aufgabe „{q}“: {text}", "[{code}] Task “{q}”: {text}", code=task.code,
                                  q=plain(task.text("question")), text=text) + (" " + mark if mark else ""), ""]
    loose = [m for m in meta.get("marks") or [] if not m.get("item")]
    if loose:
        lines += [in_lang(ui, "== Weitere Zeitmarken ==", "== Further time marks ==")] + [f"{stamp(m['t'])} {m.get('text', '')}".rstrip() for m in loose] + [""]
    for which in ("short", "post"):
        block = interview.shown_form(survey, which)
        if block is None:
            continue
        lines.append(f"== {(interview.PARTS_EN if ui == 'en' else interview.PARTS)[which]} ==")
        for item in block.items:
            if item.kind.collects_answer:
                text = answer_text(item, (r.answers or {}).get(str(item.id)), lang)
                lines.append(f"{plain(item.text('question'))}: {text}")
        lines.append("")
    return "\n".join(lines)


def notes_zip(survey: Any, trials: bool = False, ui: str | None = None) -> bytes:
    ui = reader(ui)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rows(survey, trials):
            label = "".join(ch for ch in (r.interview or {}).get("label", str(r.id)) if ch.isalnum()) or str(r.id)
            z.writestr(f"{label}.txt", notes_text(survey, r, ui).replace("\n", "\r\n").encode("utf-8"))
            transcript = ((r.interview or {}).get("transcript") or {}).get("text")
            if transcript:  # the checked or draft transcript beside the notes (app/interview/transcribe.py)
                z.writestr(f"{label}-transkript.txt", transcript.replace("\n", "\r\n").encode("utf-8"))
    return buf.getvalue()


def notes_docx(survey: Any, trials: bool = False, ui: str | None = None) -> bytes:
    from app.interview.docx import _document, _head, _note

    ui = reader(ui)
    doc = _document()
    _head(doc, survey, in_lang(ui, "Notizen und Postskripte", "Notes and postscripts"), ui)
    for r in rows(survey, trials):
        doc.add_heading(f"Interview {(r.interview or {}).get('label', '')}", level=1)
        for line in notes_text(survey, r, ui).split("\n")[1:]:
            if line.startswith("== "):
                doc.add_heading(line.strip("= "), level=2)
            elif line:
                doc.add_paragraph(line)
    _note(doc, in_lang(ui, "Zeitmarken im Format #hh:mm:ss-0# nach ", "Time marks in the format #hh:mm:ss-0# after ") + DRESING_PEHL)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def short_results(survey: Any, trials: bool = False) -> dict[str, Any] | None:
    """The Kurzfragebogen over all interviews, counted as the results of a questionnaire (results.compute, shown with
    surveys/_result_item.html): frequencies of the answers, the most frequent first and "keine Angabe" last, numbers
    with M, median and range. Every interview of the case overview counts, also one not yet ended; None without a
    Kurzfragebogen or without an interview."""
    from app import results as res

    ids = {i.id for i in interview_data.form_items(survey, "short") if i.kind.collects_answer}
    if not ids or not rows(survey, trials):
        return None
    data = res.compute(survey, sources=("real", "test") if trials else ("real",), include_incomplete=True, only=ids)
    return data if data.get("items") else None


# --- the pages ---------------------------------------------------------------------------------------------------


def _survey(code: str) -> Any:
    return interview_data.survey_of(code, need="editor")  # notes and data: not for "Ansehen" (concept 5)
