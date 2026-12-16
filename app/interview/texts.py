"""Texts uploaded to an interview guide without an interview in Askurious (concept textauswertung-konzept.md,
Ralf 2026-12-16): transcripts or other texts from an earlier project, many files at once, each one an interview of
the guide with its transcript, ready to code.

Each file becomes a Response of the guide like an interview begun under "Interviews" (interview_data.begin), ended
at once, with the file's text as its transcript, checked by the person who uploads (E7: what someone uploads is what
they want to code; it stays correctable). Instead of the consent tick of an interview the person confirms once per
upload that there is a legal basis for analysing the texts and that they are pseudonymised (E8); the confirmation is
kept with each text (`consent`: {"form": "hochgeladen", "basis": ISO time, "by": user id}), so that it can always be
traced who confirmed it and when.

No routes and no request: the page (app/interview/data_page.py) hands over the files and commits."""
import os
import re

from app import study_plan
from app.extensions import db, json_given
from app.interview import base as interview
from app.interview import data as interview_data
from app.interview import material as interview_material
from app.interview import offline as interview_offline
from app.interview import transcribe as interview_transcribe
from app.lang import de_en
from app.models import CodingProject, Survey, SurveyMember, utcnow
from app.transcript_coding import base as transcript_coding
from app.transcript_coding import qdc_import as transcript_coding_qdc

MAX_FILES = 50
LABEL_MAX = 20
UPLOAD_FORM = "hochgeladen"  # Response.interview["consent"]["form"] of an uploaded text


def label_from(filename, taken):
    """An identifier for the text from its file name ("Interview_PK03.pdf" -> "Interview_PK03"), at most LABEL_MAX
    characters, unique among `taken` (which it extends): a second "PK03" becomes "PK03-2"."""
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    stem = re.sub(r"\s+", "_", re.sub(r"[^\w\s.-]", "", stem)).strip("._-")[:LABEL_MAX] or "T"
    label, n = stem, 2
    while label.casefold() in {t.casefold() for t in taken}:
        tail = f"-{n}"
        label, n = stem[:LABEL_MAX - len(tail)] + tail, n + 1
    taken.add(label)
    return label


def taken_labels(survey):
    """The identifiers of the guide's interviews and of those reserved for a field pack."""
    return {(r.interview or {}).get("label") or "" for r in interview_data.interviews(survey)} | set(
        interview_offline.reserved_labels(survey))


def add(survey, user, files, basis):
    """New interviews of `survey` from `files` ([(file name, bytes)]): each with its text as a checked transcript.
    `basis`: the person confirmed the legal basis and the pseudonymisation (without it nothing is added). Returns
    (added rows, [(file name, reason)] of the files left out). The caller commits."""
    if not basis:
        return [], [("", de_en("Bitte bestätigen, dass eine Rechtsgrundlage vorliegt und die Texte pseudonymisiert sind.",
                               "Please confirm that there is a legal basis and that the texts are pseudonymised."))]
    files = [(name, data) for name, data in files if name]
    if not files:
        return [], [("", de_en("Bitte mindestens eine Datei wählen.", "Please choose at least one file."))]
    if len(files) > MAX_FILES:
        return [], [("", de_en("Höchstens {n} Dateien auf einmal.", "At most {n} files at once.", n=MAX_FILES))]
    taken, added, refused = taken_labels(survey), [], []
    now = utcnow().isoformat(timespec="seconds")
    for name, data in files:
        try:
            text = interview_transcribe.read_upload(name, data)
        except ValueError as e:
            refused.append((name, str(e)))
            continue
        if not text.strip():
            refused.append((name, de_en("Die Datei enthält keinen Text.", "The file contains no text.")))
            continue
        row = interview_data.begin(survey, {"label": label_from(name, taken), "by": user.id, "by_name": user.name or "",
                                            "date": "", "mode": "", "origin": "upload",
                                            "consent": {"form": UPLOAD_FORM, "audio": False, "basis": now, "by": user.id}})
        row.interview = {**row.interview, "transcript": transcript(name, text, now)}
        interview_data.complete(row)
        added.append(row)
    db.session.flush()
    return added, refused


def transcript(filename, text, now):
    """The transcript state of an uploaded text: done, checked at the upload (interview_transcribe.state)."""
    return {"state": "done", "text": text[:interview_transcribe.MAX_TEXT], "edited": True, "checked": now,
            "checked_parts": {}, "source": "upload", "error": "", "model": "", "covers": {},
            "filename": os.path.basename(filename or "")[:120], "finished": now}


# --- the steps of the setup wizard of "Vorhandene Texte auswerten" (app/wizard.py, TEXT_KEYS) ---------------------


def analyses(survey):
    """The guide's analyses, the first one first."""
    return transcript_coding.projects(survey)


def save_step(survey, key, form, user, files=None):
    """"material" saves what the texts are (and the target group); "kategorien" makes the first analysis, only with
    "Weiter" (not while the page saves by itself); "texte" saves nothing here (the files go to add). Returns an error
    or None. The caller commits."""
    if key == "material":
        interview.set_material(survey, form)
        study_plan.apply_who(survey, form)  # population and country for the research plan and data archives
    elif key == "kategorien" and form.get("wizard") == "next":
        return first_analysis(survey, form, user, files)
    return None


def copy_sources(user):
    """The analyses whose category system a person may copy into a new one: those of the interview guides they edit,
    newest first, as [(project id, "guide title › analysis name")]."""
    rows = db.session.execute(
        db.select(CodingProject, Survey).join(Survey, Survey.id == CodingProject.survey_id)
        .join(SurveyMember, SurveyMember.survey_id == Survey.id)
        .filter(SurveyMember.user_id == user.id, json_given(Survey.interview))
        .order_by(CodingProject.id.desc())).all()
    return [(p.id, f"{s.title} › {p.name}") for p, s in rows if s.can(user, "editor")]


def first_analysis(survey, form, user, files=None):
    """The step "Kategorien": the first analysis of the guide, empty or with a copy of the category system of another
    analysis the person may edit (copy_sources). Nothing when the guide has one already. Returns an error or None.
    The caller commits."""
    if transcript_coding.projects(survey):
        return None
    if form.get("start") == "qdc":  # a REFI-QDA codebook from another program
        file = (files or {}).get("qdc")
        _project, problem = transcript_coding_qdc.create_from(survey, form.get("name", ""), survey.research_question or "",
                                                             file.read() if file else b"", user)
        return problem
    source = None
    if form.get("start") == "copy":
        wanted = form.get("copy_of", type=int)
        if wanted not in {pid for pid, _name in copy_sources(user)}:
            return de_en("Bitte die Auswertung wählen, deren Kategoriensystem übernommen wird.",
                         "Please choose the analysis whose category system is taken.")
        source = db.session.get(CodingProject, wanted)
    project, problem = transcript_coding.create_project(survey, form.get("name", ""), survey.research_question or "",
                                                        start="empty", by=user)
    if problem:
        return problem
    if source is not None:
        transcript_coding.copy_categories(source, project, transcript_coding.team_actor(user))
    return None


def step_values(survey, key, user):
    """What the steps of "Vorhandene Texte auswerten" show besides the fields of the survey."""
    if key == "material":
        return {"material_groups": interview_material.groups(), "material": interview.state(survey)["material"],
                "lead_targets": interview.targets(), "who_target": (survey.interview or {}).get("target") or "",
                "who": study_plan.plan_of(survey).get("sample") or {}}
    if key == "texte":
        return {"texts_now": [r for r in interview_data.interviews(survey, source="real")
                              if (r.interview or {}).get("origin") == "upload"]}
    if key == "kategorien":
        return {"analyses": transcript_coding.projects(survey), "copy_sources": copy_sources(user)}
    if key == "fertig":
        return {"material_summary": interview_material.summary(interview.state(survey)["material"]),
                "texts_count": len(interview_data.interviews(survey, source="real")),
                "analyses": transcript_coding.projects(survey)}
    return {}
