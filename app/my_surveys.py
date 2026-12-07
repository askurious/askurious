"""The surveys of one person, as the start page lists them: one's own, the archive, what one took out of the list
("Ausgeblendet", SurveyHide) and the example surveys (Survey.showcase; demo-befragungen-konzept.md). Only the
questions to the database; the page (app/dashboard.py) decides what it shows."""
from sqlalchemy.orm import selectinload

from app import access
from app.extensions import db, get_or_create, json_given, json_missing
from app.models import Survey, SurveyGroup, SurveyHide, SurveyPin

KINDS = ("fragebogen", "leitfaden", "live", "tagebuch")  # the filter "Art"


def of_kind(query, kind):
    """The query narrowed to one kind of survey (the filter "Art"); "" keeps all."""
    if kind == "live":
        return query.filter(json_given(Survey.live))
    if kind == "leitfaden":
        return query.filter(json_given(Survey.interview))
    if kind == "tagebuch":
        return query.filter(json_given(Survey.sampling))
    if kind == "fragebogen":
        return query.filter(json_missing(Survey.live), json_missing(Survey.interview), json_missing(Survey.sampling))
    return query


def _hidden(user):
    return db.select(SurveyHide.survey_id).filter(SurveyHide.user_id == user.id)


def _cards(query, kind, pinned):
    """The surveys of the query, pinned first, otherwise last changed first; the members and group links of every card
    in one query each, not one per card (audit 2026-10-06, P8)."""
    found = db.session.scalars(of_kind(query, kind).order_by(Survey.updated_at.desc())
                               .options(selectinload(Survey.members), selectinload(Survey.group_links))).all()
    return sorted(found, key=lambda s: s.id not in pinned)


def groups_with_surveys(groups):
    """Those of the groups that have surveys: a filter above the list."""
    shared = set(db.session.scalars(db.select(SurveyGroup.group_id).distinct()))
    return [g for g in groups if g.id in shared]


def kinds_present(user):
    """(live votes, interview guides, diary studies): whether the person has one of each, for the filter "Art"."""
    mine = access.survey_ids(user)
    return tuple(bool(db.session.scalar(db.select(Survey.id).filter(Survey.id.in_(mine), json_given(column)).limit(1)))
                 for column in (Survey.live, Survey.interview, Survey.sampling))


def pinned(user):
    return set(db.session.scalars(db.select(SurveyPin.survey_id).filter_by(user_id=user.id)))


def listed(user, pins, kind="", group=None, archived=False, hidden=False, examples_apart=False):
    """The person's surveys for the list. hidden: only what they took out of it (one's own and the example surveys
    alike); archived: only the archive; group: only its surveys; examples_apart: without the example surveys, which
    then stand in their own section (examples)."""
    mine = access.survey_ids(user)
    if hidden:
        query = db.select(Survey).filter(Survey.id.in_(_hidden(user)), Survey.archived.is_(False),
                                         db.or_(Survey.id.in_(mine), Survey.id.in_(access.showcase_ids(user))))
    else:
        query = db.select(Survey).filter(Survey.id.in_(mine), Survey.archived.is_(archived))
        if not archived:
            query = query.filter(Survey.id.not_in(_hidden(user)))
    if group is not None:
        query = query.filter(Survey.id.in_(db.select(SurveyGroup.survey_id).filter_by(group_id=group.id)))
    if examples_apart:
        query = query.filter(Survey.id.not_in(access.showcase_query(user)))
    return _cards(query, kind, pins)


def findable(user):
    """The query of the function search (app/find.py) for the surveys of the list (listed, without the archive and
    what the person took out of it), the last changed first: only id, title, code, status and the kind as three
    flags (live, interview guide, diary study), not whole rows."""
    mine = access.survey_ids(user)
    return (db.select(Survey.id, Survey.title, Survey.code, Survey.status, json_given(Survey.live),
                      json_given(Survey.interview), json_given(Survey.sampling))
            .filter(Survey.id.in_(mine), Survey.archived.is_(False), Survey.id.not_in(_hidden(user)))
            .order_by(Survey.updated_at.desc(), Survey.id.desc()))


def examples(user, pins, kind=""):
    """(the example surveys the person has not hidden, whether one of them is not their own): the second says what
    "Alle für mich ausblenden" takes away."""
    found = _cards(db.select(Survey).filter(Survey.id.in_(access.showcase_ids(user)), Survey.id.not_in(_hidden(user))),
                   kind, pins)
    own = set(db.session.scalars(db.select(Survey.id).filter(
        Survey.id.in_([s.id for s in found]), Survey.id.in_(access.survey_ids(user))))) if found else set()
    return found, any(s.id not in own for s in found)


def has_own(user):
    """Whether the person has a survey besides the examples."""
    return bool(db.session.scalar(db.select(Survey.id).filter(
        Survey.id.in_(access.survey_ids(user)), Survey.id.not_in(access.showcase_query(user))).limit(1)))


def archived_count(user):
    return db.session.scalar(db.select(db.func.count(Survey.id)).filter(
        Survey.id.in_(access.survey_ids(user)), Survey.archived.is_(True)))


def hidden_count(user):
    return db.session.scalar(db.select(db.func.count(Survey.id)).filter(
        Survey.id.in_(_hidden(user)), Survey.archived.is_(False),
        db.or_(Survey.id.in_(access.survey_ids(user)), Survey.id.in_(access.showcase_ids(user)))))


def hide_examples(user):
    """Hide every example survey `user` sees only as one ("Alle ausblenden"). Returns how many; the caller commits."""
    shown = db.session.scalars(db.select(Survey.id).filter(
        Survey.id.in_(access.showcase_ids(user)), Survey.id.not_in(access.survey_ids(user)),
        Survey.id.not_in(db.select(SurveyHide.survey_id).filter(SurveyHide.user_id == user.id)))).all()
    for survey_id in shown:
        get_or_create(SurveyHide, user_id=user.id, survey_id=survey_id)
    return len(shown)


def toggle_pin(user, survey):
    """Pin or unpin (star) `survey` for `user`; a double click pins once (audit 2026-10-10, C4). The caller commits."""
    row = db.session.scalar(db.select(SurveyPin).filter_by(user_id=user.id, survey_id=survey.id))
    if row:
        db.session.delete(row)
    else:
        get_or_create(SurveyPin, user_id=user.id, survey_id=survey.id)


def set_hidden(user, survey, hidden):
    """Take `survey` out of `user`'s own list or bring it back; a double click hides once. The caller commits."""
    if hidden:
        get_or_create(SurveyHide, user_id=user.id, survey_id=survey.id)
        return
    row = db.session.scalar(db.select(SurveyHide).filter_by(user_id=user.id, survey_id=survey.id))
    if row is not None:
        db.session.delete(row)


def copyable(user):
    """Every survey `user` may take out as a file (access.may_copy_out), archived ones last."""
    return [s for s in db.session.scalars(db.select(Survey).filter(Survey.id.in_(access.survey_ids(user)))
                                          .order_by(Survey.archived, Survey.updated_at.desc()))
            if access.may_copy_out(user, s)]
