"""What the public interface /api/v1 reads from the database and how it shapes it (app/api/; api-konzept.md E6 and
E7). No request here: the routes hand in the token, the person and the survey.

Never in an answer: contact data of participants, IP addresses, keys, tokens, deletion codes, the people of an
interviewer link. Answers are the data set the export page gives (its columns and rows), counts, and the files of the
export buttons."""
from datetime import date, datetime

from app.extensions import db
from app.models import Response, Survey


def when(value):
    return value.isoformat() + ("Z" if isinstance(value, datetime) and value.tzinfo is None else "") if value else None


def reachable(user, row):
    """Query of the survey ids the token reaches: those the person can open, within the token's list."""
    from app import access

    query = db.select(Survey.id).where(Survey.id.in_(access.survey_ids(user)))
    if row.surveys is not None:
        query = query.where(Survey.id.in_(row.surveys or [-1]))
    return query


def survey_list(user, row, position, limit):
    """(surveys as dicts, whether more follow) from `position` on, newest first."""
    from app import access

    found = list(db.session.scalars(db.select(Survey).where(Survey.id.in_(reachable(user, row)))
                                    .order_by(Survey.id.desc()).offset(position).limit(limit + 1)))
    out = [summary(s, user) for s in found[:limit] if not access.showcase_only(user, s)]
    return out, len(found) > limit


def summary(survey, user):
    return {"id": survey.id, "code": survey.code, "title": survey.title, "kind": survey.kind, "status": survey.status,
            "archived": bool(survey.archived), "role": survey.role_of(user), "languages": list(survey.languages or []),
            "default_language": survey.default_language, "created_at": when(survey.created_at),
            "updated_at": when(survey.updated_at), "opened_at": when(survey.opened_at),
            "closed_at": when(survey.closed_at)}


def detail(survey, user):
    return {**summary(survey, user), "project": survey.project or "", "description": survey.description or "",
            "research_question": survey.research_question or "", "field_end": when(survey.field_end),
            "max_responses": survey.max_responses, "counts": counts(survey)}


def counts(survey):
    """Participations per origin and state ({"real": {"completed": 12, "active": 3}, ...}); no other number."""
    out = {}
    for (source, _preview, status), n in survey.tally().items():
        out.setdefault(source or "real", {})
        out[source or "real"][status] = out[source or "real"].get(status, 0) + n
    return out


def field(survey):
    """The state of fieldwork in numbers: status, period, participations per origin and state, the target."""
    real = counts(survey).get("real", {})
    return {"status": survey.status, "opened_at": when(survey.opened_at), "closed_at": when(survey.closed_at),
            "close_reason": survey.close_reason or None, "field_end": when(survey.field_end),
            "max_responses": survey.max_responses, "completed": real.get(Response.COMPLETED, 0),
            "counts": counts(survey)}


def link(survey):
    """The participation link (the general one; never a link per person or per value)."""
    from app import links

    if survey.kind not in ("survey", "diary"):
        return None
    return links.participant_url(survey)


def plain(value):
    """A value of the data set as JSON: numbers and texts as they are, times as ISO 8601."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date)):
        return when(value)
    return str(value)


def data_page(survey, pool, position, limit):
    """The data set as the CSV export has it, one page of rows: (columns [{"name", "label"}], rows, more)."""
    from app import export

    cols, rows = export.data_table(survey, include_incomplete=pool["all"], sources=pool["sources"],
                                   speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=pool["scales"],
                                   standard=pool["standard"])
    rows = list(rows)
    chosen = rows[position:position + limit]
    return ([{"name": c, "label": label} for c, label in cols],
            [{c: plain(r.get(c)) for c, _ in cols} for r in chosen], position + limit < len(rows))


def codebook(survey, pool):
    """The codebook as a list: per column its name, label, scale level and values (as the codebook file)."""
    from app import export

    cols, _rows = export.data_table(survey, include_incomplete=pool["all"], sources=pool["sources"],
                                    speed_sources=pool["sources"], drop_speeders=pool["drop"], scales=pool["scales"],
                                    standard=pool["standard"], with_rows=False)
    return [{"name": c, "label": label} for c, label in cols]


# --- interviews ----------------------------------------------------------------------------------------------------


def interviews(survey):
    """The interviews of a guide, without anything about the persons: number, label, mode, state, dates, where the
    transcript stands, the number of recorded parts."""
    from app.interview import audio as interview_audio
    from app.interview import data as interview_data

    if survey.interview is None:
        return []
    out = []
    for r in interview_data.interviews(survey):
        m = r.interview or {}
        out.append({"id": r.id, "label": m.get("label") or str(r.id), "mode": m.get("mode") or None,
                    "source": r.source or "real", "status": r.status, "started_at": when(r.started_at),
                    "completed_at": when(r.completed_at), "transcript": interview_data.transcript_stage(r),
                    "audio_parts": len(interview_audio.parts(r))})
    return out


def interview(survey, rid):
    """One interview of the guide, or None."""
    row = db.session.get(Response, rid)
    if (survey.interview is None or row is None or row.survey_id != survey.id or row.interview is None
            or row.is_preview):
        return None
    return row


def transcript(survey, row):
    """The transcript as JSON: the text and its turns, whether it was checked."""
    from app import transcript_export
    from app.interview import transcribe as interview_transcribe

    tr = interview_transcribe.state(row)
    text = tr.get("text") or ""
    return {"id": row.id, "label": (row.interview or {}).get("label") or str(row.id), "checked": bool(tr.get("checked")),
            "text": text, "turns": [{"speaker": speaker or None, "text": words, "interviewer": asks}
                                    for speaker, words, asks in transcript_export.turns(text)]}


def codings(survey):
    """The analyses ("Interviews kodieren") of a guide: number and name."""
    from app.transcript_coding import base as transcript_coding

    if survey.interview is None:
        return []
    return [{"id": p.id, "name": p.name} for p in transcript_coding.projects(survey)]


def coding_project(survey, pid):
    from app.models import CodingProject

    project = db.session.get(CodingProject, pid)
    return project if project is not None and project.survey_id == survey.id else None


def team(user):
    """The person of a token with "Bearbeiten" on the guide works in its analyses as its team."""
    from app.transcript_coding import base as transcript_coding

    return transcript_coding._user_actor("team", user)
