"""Administration > Befragungen: what the list of surveys reads from the database (the dashboard above it is
app/admin/stats.py). The page (app/admin/pages.py, surveys_page) names the period and shows the rows."""
from app import plugins
from app.admin import base as admin
from app.extensions import db, json_given
from app.models import Response, Survey, SurveyMember, User
from app.tables import by_text


def _count(column, *where):
    return db.select(db.func.count(column)).where(*where).scalar_subquery()


def _done():
    return admin._real(Response.status == Response.COMPLETED)


def columns(since):
    """The numbers and names of a survey as parts of a query: real completed participations, started ones, the last
    completion, the completed ones since `since` (the period of the dashboard), the first person involved, and the
    order of kinds and states."""
    done = _done()
    member_name = db.func.coalesce(db.func.nullif(User.name, ""), SurveyMember.name)  # the cached name: not signed in yet
    return {
        "done": _count(Response.id, Response.survey_id == Survey.id, *done),
        "started": _count(Response.id, Response.survey_id == Survey.id, *admin._real()),
        "last": db.select(db.func.max(Response.completed_at)).where(Response.survey_id == Survey.id, *done).scalar_subquery(),
        "period": _count(Response.id, Response.survey_id == Survey.id, *done, Response.completed_at >= since),
        "first_member": (db.select(by_text(member_name)).select_from(SurveyMember)
                         .outerjoin(User, User.id == SurveyMember.user_id).where(SurveyMember.survey_id == Survey.id)
                         .order_by(SurveyMember.position, SurveyMember.id).limit(1).scalar_subquery()),
        "kind": db.case((json_given(Survey.live), 1), (json_given(Survey.interview), 2),
                        (json_given(Survey.sampling), 3), else_=0),
        "status": db.case({Survey.DRAFT: 0, Survey.RUNNING: 1, Survey.CLOSED: 2}, value=Survey.status, else_=3),
    }


def search():
    """Where the search of the list looks: title, code and the names of the people involved."""
    return [Survey.title, Survey.code,
            lambda match: db.exists().where(SurveyMember.survey_id == Survey.id, match(SurveyMember.name)),
            lambda match: db.exists().where(SurveyMember.survey_id == Survey.id, SurveyMember.user_id == User.id,
                                            match(User.name))]


def listed():
    """The ids of the surveys the list shows, as a query: those whose admins asked to be left out (setting
    "admin_hidden") are not listed, and imported analyses of an add-on module are no surveys of the platform."""
    return db.select(Survey.id).where(Survey.admin_hidden.is_(False), *plugins.counted_surveys())


def rows(sids, cols):
    """The rows of one page of the list, in the order of sids."""
    by_id = {s.id: s for s in db.session.scalars(db.select(Survey).where(Survey.id.in_(sids)))}
    counts = {row[0]: row for row in db.session.execute(
        db.select(Survey.id, cols["done"], cols["started"], cols["last"], cols["period"]).where(Survey.id.in_(sids)))}
    members = {}
    for sid, cached, uid, name in db.session.execute(
            db.select(SurveyMember.survey_id, SurveyMember.name, User.id, User.name).select_from(SurveyMember)
            .outerjoin(User, User.id == SurveyMember.user_id).where(SurveyMember.survey_id.in_(sids))
            .order_by(SurveyMember.position, SurveyMember.id)):
        members.setdefault(sid, []).append((name or "ORCID user") if uid else cached)
    return [{"survey": by_id[sid], "completed": counts[sid][1], "started": counts[sid][2], "last": counts[sid][3],
             "period": counts[sid][4], "members": [m for m in members.get(sid, []) if m]} for sid in sids]


def totals():
    """The numbers above the list; they count the hidden surveys too."""
    counted = plugins.counted_surveys()
    return {"surveys": db.session.scalar(db.select(db.func.count(Survey.id)).where(*counted)),
            "running": db.session.scalar(db.select(db.func.count(Survey.id)).where(Survey.status == Survey.RUNNING,
                                                                                   *counted)),
            "completed": db.session.scalar(db.select(db.func.count(Response.id)).where(*_done())),
            "hidden": db.session.scalar(db.select(db.func.count(Survey.id)).where(Survey.admin_hidden.is_(True),
                                                                                  *counted))}
