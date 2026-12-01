"""Administration > Organisationen: what the table reads from the database. The page (app/admin/pages.py,
organisations) shows the rows."""
from app import orgs
from app.extensions import db
from app.models import Organisation, OrganisationMember, Survey, User, WorkGroup


def columns():
    """How many groups and surveys an organisation has, as parts of a query."""
    return {
        "groups": (db.select(db.func.count(WorkGroup.id)).where(orgs.column(WorkGroup.org_id) == Organisation.id)
                   .scalar_subquery()),
        "surveys": (db.select(db.func.count(Survey.id)).where(orgs.column(Survey.org_id) == Organisation.id)
                    .scalar_subquery()),
    }


def search():
    """Where the search of the table looks: the names, the description and the admins (iD or name)."""
    return [Organisation.name, Organisation.long_name, Organisation.description,
            lambda match: db.exists().where(OrganisationMember.org_id == Organisation.id, OrganisationMember.role == "admin",
                                            db.exists().where(User.id == OrganisationMember.user_id,
                                                              db.or_(match(User.orcid), match(User.name))))]


def listed(guest=None):
    """The ids of the organisations of the table, as a query: the guests are a line under it."""
    base = db.select(Organisation.id)
    return base.where(Organisation.id != guest.id) if guest is not None else base


def rows(ids):
    """The rows of one page of the table, in the order of ids."""
    known = {o.id: o for o in db.session.scalars(db.select(Organisation).where(Organisation.id.in_(ids)))}
    return [{"org": o, "counts": orgs.counts(o), "admins": [m for m in o.members if m.role == "admin" and orgs.valid(m)]}
            for o in (known[i] for i in ids)]
