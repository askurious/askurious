"""Founding links (konzept-gruendungslink-organisation-2026-11-06.md): a new person creates an organisation of their
own and becomes its admin.

A site admin makes a link under Administration > Organisationen: a note, how long it works (28 days unless chosen
otherwise) and the number of accounts the organisation may have. Whoever opens it names the organisation and signs in
with ORCID; account and organisation come in one step. Only for people without an account: an account that exists
already stays as it is and the link stays open ("Neue Organisation" is the way for those). The home of nobody moves.

The form comes before the sign-in, so breaking off at ORCID leaves nothing behind and the link stays open. It is used
when the organisation is created, in the database (two people cannot both use it). The iD goes on the sign-in list with
the new organisation: that lets it in while sign-in needs an invitation (being an organisation's admin alone does not),
and the first sign-in takes home, default type and "create" from there (auth._sign_in, orgs.start_new).

The new organisation starts with max_accounts of the link and "only its admins bring in people from outside"; a site
admin changes both on its page. A link rests once its maker is no site admin any more or is blocked (AU-3). Only the
hash of a token is stored; the link is shown once."""
import hashlib
import secrets
from datetime import timedelta

from flask import url_for

from app import brand, orgs
from app.extensions import db
from app.lang import de_en
from app.models import OrgFoundLink, User, utcnow

DAYS = (7, 14, 28, 56, 90)
DEFAULT_DAYS = 28
DEFAULT_ACCOUNTS = 100
MAX_ACCOUNTS = 100000       # as the field on the organisation's page
MAX_OPEN = 20
SCOPE = "admins"            # orgs.SCOPES: who brings in people from outside
SESSION_KEY = "found_link"  # token and names while the person signs in at ORCID
DRAFT_KEY = "found_draft"   # the names once more, after a name was taken in the meantime
SESSION_SECONDS = 30 * 60
SHOW_KEY = "found_link_new"  # a new link, shown once on the next page


def _hash(token):
    return hashlib.sha256((token or "").encode()).hexdigest()


def sweep():
    """Links go 30 days after they expired or were used; until then they stay listed."""
    line = utcnow() - timedelta(days=30)
    db.session.execute(db.delete(OrgFoundLink).where(db.or_(OrgFoundLink.expires_at < line, OrgFoundLink.used_at < line)))


def listed():
    sweep()
    return list(db.session.scalars(db.select(OrgFoundLink).order_by(OrgFoundLink.created_at.desc())))


def is_open(link):
    return link.used_at is None and link.expires_at >= utcnow()


def open_links():
    return list(db.session.scalars(db.select(OrgFoundLink).where(OrgFoundLink.used_at.is_(None),
                                                                 OrgFoundLink.expires_at >= utcnow())))


def _rests(link):
    from app import accounts

    maker = db.session.get(User, link.created_by_id) if link.created_by_id else None
    return maker is None or accounts.is_blocked(maker) or not orgs._site_admin(maker)


def valid(token):
    row = db.session.scalar(db.select(OrgFoundLink).filter_by(token_hash=_hash(token))) if token else None
    return row if row is not None and is_open(row) and not _rests(row) else None


def create(by, days, max_accounts, note=""):
    """A new link: (address, None) or (None, message). The token is not kept."""
    sweep()
    if len(open_links()) >= MAX_OPEN:
        return None, de_en("Mehr als {n} offene Gründungslinks sind nicht möglich; bitte zuerst einen widerrufen.",
                           "More than {n} open founding links are not possible; please revoke one first.", n=MAX_OPEN)
    token = secrets.token_urlsafe(32)
    link = OrgFoundLink(token_hash=_hash(token), note=(note or "").strip()[:200], max_accounts=max_accounts,
                        created_by_id=by.id, expires_at=utcnow() + timedelta(days=days))
    db.session.add(link)
    db.session.commit()
    from app import security_log

    security_log.event("org_found_link_created", by=by.id, target=f"link {link.id}")
    return brand.public_base() + url_for("org_links.page", token=token), None


def revoke(link_id):
    link = db.session.get(OrgFoundLink, link_id)
    if link is not None and link.used_at is None:
        # stays listed as ended; a moment before now, so that it is closed at once (signup_links.revoke)
        link.expires_at = min(link.expires_at, utcnow() - timedelta(microseconds=1))
        return link
    return None


def _have_account():
    return de_en("Sie haben schon ein Konto. Dieser Link ist für neue Konten; an Ihrem Konto ändert er nichts, und er "
                 "bleibt offen. Bitte fragen Sie die Person, die ihn Ihnen gegeben hat.",
                 "You already have an account. This link is for new accounts; it changes nothing about yours and stays "
                 "open. Please ask the person who gave it to you.")


def _name_taken(name):
    return de_en("Eine Organisation „{name}“ gibt es schon. Bitte einen anderen Namen wählen.",
                 "An organisation “{name}” exists already. Please choose another name.", name=name)


def _names(form):
    return " ".join((form.get("name") or "").split())[:orgs.MAX_NAME], " ".join((form.get("long_name") or "").split())[:200]


def _take(link):
    """The one use, in the database (two people cannot both create an organisation)."""
    done = db.session.execute(db.update(OrgFoundLink).where(
        OrgFoundLink.id == link.id, OrgFoundLink.used_at.is_(None), OrgFoundLink.expires_at >= utcnow())
        .values(used_at=utcnow()).execution_options(synchronize_session=False)).rowcount
    db.session.refresh(link)
    return done == 1


