"""The address book of a researcher for "Mit Personen teilen" (table contact) and the names of the people something
is shared with: what the pages that share a construct or a design ask the database. No pages."""
from app.extensions import db
from app.models import Contact, User


def contacts_of(user):
    """The contacts of `user`, the last used first."""
    return list(db.session.scalars(db.select(Contact).filter_by(owner_id=user.id).order_by(Contact.last_used_at.desc())))


def names(user_ids, contacts=()):
    """{user id: name} of the people shared with: the name of the account, else the one in the address book."""
    ids = {i for i in user_ids if i}
    out = {u.id: u.name for u in db.session.scalars(db.select(User).filter(User.id.in_(ids))) if u.name} if ids else {}
    out.update({k.user_id: k.name for k in contacts if k.name and k.user_id and k.user_id not in out})
    return out
