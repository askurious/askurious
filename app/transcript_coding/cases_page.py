"""The routes of the case comparison from codings, on the blueprint of app/interview/summaries.py (register). What a
cell, its history and the tables are stands in app/transcript_coding/cases.py, which has no pages (architecture
review 2026-11-29, E5)."""
import csv
import io
import json

from flask import jsonify, request, send_file

from app.extensions import db
from app.lang import de_en
from app.transcript_coding import cases


def register(bp, survey_of):
    """The routes of this module on the blueprint of app/interview/summaries.py."""

    from flask_login import login_required

    @bp.route("/<code>/interviews/summaries/types.csv")
    @login_required
    def types_csv(code):
        survey = survey_of(code)
        project = cases.chosen(survey, request.args.get("auswertung", type=int))
        if project is None:
            from flask import abort

            abort(404)
        from app.export import safe_text
        from app.interview.summaries import rows as interview_rows

        rows = interview_rows(survey)
        pairs, counts = cases.types(project, rows)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow([safe_text(x) for x in ["kennung"] + [f"{m.name} / {s.name}" for m, s in pairs]])
        for r in rows:
            w.writerow([safe_text((r.interview or {}).get("label", ""))] + [counts.get((r.id, s.id), 0) for _m, s in pairs])
        return send_file(io.BytesIO(("﻿" + buf.getvalue()).encode("utf-8")), as_attachment=True, mimetype="text/csv",
                         download_name=f"faelle-unterkategorien-{survey.code}-{project.id}.csv")

    @bp.route("/<code>/interviews/<int:rid>/summary/suggest", methods=["POST"])
    @login_required
    def suggest_summary(code, rid):
        from app import ai
        from app.interview import data_web as interview_data_web
        from app.models import CodingCategory
        from app.transcript_coding import ai as transcript_coding_ai

        survey = survey_of(code)
        row = interview_data_web.interview_row(survey, rid)
        key = request.form.get("key", "")
        if not cases.valid_key(survey, key):
            return jsonify(ok=False, error=de_en("Diese Zelle gibt es nicht.", "This cell does not exist.")), 400
        pid, cid = (int(x) for x in cases.KEY.match(key).groups())
        project = cases.chosen(survey, pid)
        if transcript_coding_ai.state(project, cases.team_actor()) != "on":
            return jsonify(ok=False, error=de_en("KI-Vorschläge laufen nur über einen eigenen KI-Zugang und nur, wenn die "
                                                 "Auswertung sie erlaubt.", "AI suggestions run only over an own AI access and "
                                                 "only when the analysis allows them.")), 400
        if not transcript_coding_ai.checked(row):
            # as "Stellen vorschlagen": nothing of a transcript goes to an AI before it is checked (audit 2026-11-20:
            # the quotes of a draft went with this button)
            return jsonify(ok=False, error=de_en("KI-Vorschläge gibt es erst, wenn das Transkript geprüft ist.",
                                                 "AI suggestions come only once the transcript is checked.")), 409
        items = cases.cells(project, [row]).get((row.id, cid)) or []
        if not items:
            return jsonify(ok=False, error=de_en("In dieser Zelle gibt es noch keine Stellen.", "There are no passages in this cell yet.")), 400
        cat = db.session.get(CodingCategory, cid)
        prompt = {"category": cat.name, "definition": cat.definition,
                  "quotes": [{"subcategory": it["sub"], "quote": transcript_coding_ai.mask(project, row, it["quote"][:600])}
                             for it in items[:40]]}
        schema = {"type": "object", "additionalProperties": False, "required": ["summary"],
                  "properties": {"summary": {"type": "string"}}}
        try:
            data = ai.json_answer(ai.generate_text(
                cases.SUMMARY_INSTRUCTIONS.format(language="German" if survey.default_language == "de" else "English"),
                json.dumps(prompt, ensure_ascii=False), purpose="transcript_coding_summary", item_type="transcript", schema=schema))
        except ai.AIError as e:
            return jsonify(ok=False, error=str(e)), 400
        return jsonify(ok=True, text=transcript_coding_ai.mask(project, row, str(data.get("summary") or ""))[:4000])

    return types_csv, suggest_summary
