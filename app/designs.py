"""Designs: themes a researcher keeps under a name, to use them in other surveys and to share them.

A design is a copy of a survey's theme (app/theme.py), logo files included. Using it copies it into the survey
again: a survey always carries its own theme, so editing, unsharing or deleting a design never changes a
survey, and a running survey keeps the look its answers were given under. Shared designs can be used and
duplicated by the people they are shared with, not changed, unless the owner gave that person the right to edit
(may_edit); a group never carries that right, also not for its leads. A design that is a copy of an organisation design
(app/org_designs.py) keeps everything of it, its fixed tokens too.

A design is shared with single researchers (by ORCID iD) or with a group (app/groups.py): then every member can
use it, also those who join later, and who leaves the group no longer can. The owner shares only with groups
they are a member of; leaving a group ends what they shared with it.
"""
import os
import secrets
import types

from app import storage, theme
from app.extensions import db
from app.lang import de_en
from app.media import upload_folder
from app.models import Design, DesignEditor, DesignGroupShare, DesignShare

MAX_NAME = 80
MAX_DESIGNS = 100  # per researcher


def folder_uid(design):
    return f"_design_{design.id}"


def copy_logo(logo, from_uid, to_uid):
    """The logo part of a theme with its files copied into another upload folder (new random names)."""
    if not logo:
        return None
    out = dict(logo)
    storage.makedirs(upload_folder(to_uid), exist_ok=True)
    for key in ("file", "file_dark", "icon"):
        name = logo.get(key)
        if not name:
            continue
        if key == "icon" and name == logo.get("file"):  # an SVG logo is its own icon
            out["icon"] = out["file"]
            continue
        source = os.path.join(upload_folder(from_uid), name)
        if not storage.isfile(source):
            if key == "file":
                return None  # the file is gone: a design or survey without a logo, not one with a broken image
            for k in {"file_dark": ("file_dark", "w_dark", "h_dark"), "icon": ("icon",)}[key]:
                out.pop(k, None)
            continue
        out[key] = f"{secrets.token_urlsafe(12)}{os.path.splitext(name)[1]}"
        from app import media

        media.copy_file(source, os.path.join(upload_folder(to_uid), out[key]), to_uid)
    return out


def copy_partners(partners, from_uid, to_uid):
    """The partner logos of a theme with their files copied into another upload folder."""
    out = []
    storage.makedirs(upload_folder(to_uid), exist_ok=True)
    for p in partners or []:
        source = os.path.join(upload_folder(from_uid), p["file"])
        if storage.isfile(source):
            name = f"{secrets.token_urlsafe(12)}{os.path.splitext(p['file'])[1]}"
            from app import media

            media.copy_file(source, os.path.join(upload_folder(to_uid), name), to_uid)
            out.append({**p, "file": name})
    return out


def mine(user):
    return list(db.session.scalars(db.select(Design).filter_by(owner_id=user.id).order_by(Design.name)))


def shared_with(user):
    """Designs of others this researcher can reach: shared with them in person or with one of their groups."""
    from app import groups, orgs

    personal = db.select(DesignShare.design_id).filter(DesignShare.user_id == user.id)
    by_group = db.select(DesignGroupShare.design_id).filter(DesignGroupShare.group_id.in_(groups.ids_of(user)))
    # shared with the whole organisation it belongs to (app/orgs.py, A13)
    by_org = db.and_(Design.org_shared.is_(True), orgs.column(Design.org_id).in_(orgs.searchable_ids(user)))
    return list(db.session.scalars(
        db.select(Design).filter(Design.owner_id != user.id, db.or_(Design.id.in_(personal), Design.id.in_(by_group),
                                                                    by_org))
        .order_by(Design.name)))


def via_groups(user, design):
    """The groups of this researcher the design is shared with (for "über Gruppe ..." next to a shared design)."""
    return [s.group for s in design.group_shares if s.group.member_of(user) is not None]


def available(user):
    """The designs this researcher can apply: own ones and shared ones (without those of a reserved theme)."""
    return [d for d in mine(user) + shared_with(user) if usable(user, d)]


def usable(user, design):
    """May this researcher apply the design? Own or shared (Ralf 2026-10-19: no theme is reserved any more)."""
    if design is None:
        return False
    return (design.owner_id == user.id or any(s.user_id == user.id for s in design.shares)
            or bool(via_groups(user, design)))


def look(design):
    return theme.clean(design.data) or theme.standard()


def create(user, name, data, from_uid=None):
    """A new design of `user` from a theme; logo files are copied from the folder `from_uid`."""
    design = Design(owner_id=user.id, name=_name(name), data={})
    db.session.add(design)
    db.session.flush()  # the id names the folder
    cleaned = theme.clean(data) or theme.standard()
    logo = copy_logo(cleaned.get("logo"), from_uid, folder_uid(design)) if from_uid else None
    partners = copy_partners(cleaned.get("partners"), from_uid, folder_uid(design)) if from_uid else []
    design.data = {**{k: v for k, v in cleaned.items() if k not in ("logo", "partners")},
                   **({"logo": logo} if logo else {}), **({"partners": partners} if partners else {})}
    if from_uid:
        from app import asset_rights

        design.data = asset_rights.copied_theme(cleaned, from_uid, design.data, folder_uid(design)) or theme.standard()
    return design


def apply_to(survey, design):
    """Copy the design into the survey (replacing its theme and logo files). The old files go once the change
    is committed: a failed commit keeps the survey with the files its theme names."""
    from app import asset_rights, media

    before = theme.clean(survey.theme) or {}
    old = before.get("logo") or {}
    data = look(design)
    logo = copy_logo(data.get("logo"), folder_uid(design), survey.uid)
    partners = copy_partners(data.get("partners"), folder_uid(design), survey.uid)
    survey.theme = asset_rights.copied_theme(data, folder_uid(design),
                                            {**{k: v for k, v in data.items() if k not in ("logo", "partners")},
                                             "logo": logo, "partners": partners}, survey.uid)
    for key in ("file", "file_dark", "icon"):
        if old.get(key):
            media.delete_after_commit(survey, old[key])
    for p in before.get("partners", []):
        media.delete_after_commit(survey, p["file"])


def _name(name):
    return " ".join(str(name or "").split())[:MAX_NAME] or "Design"


def may_edit(user, design):
    """May this researcher change the design's look? Its owner, and those the owner shared it with in person and
    gave the right to edit. A group carries no such right: its members, the leads too, use and duplicate.
    Ownership stays with the person: renaming, sharing and deleting are the owner's."""
    if design is None:
        return False
    if design.owner_id == user.id:
        return True
    return (any(s.user_id == user.id for s in design.shares) and any(e.user_id == user.id for e in design.editors)
            and usable(user, design))


# what an account that may not start surveys reads where a new design would be made (H9 of the security audit
# 2026-10-03): a design is an own project of its kind, with uploaded logo files, as a survey is
NOT_ALLOWED = ("Ihr Konto ist für die Mitarbeit in Befragungen und Gruppen freigeschaltet, zu denen Sie eingeladen wurden. "
               "Eigene Designs legt an, wer eigene Befragungen anlegen darf; dafür schreiben Sie über „Rückmeldung geben“ "
               "(🐞 oben) an die Admins der Plattform. Designs, die mit Ihnen geteilt sind, verwenden und bearbeiten Sie "
               "wie bisher.")
NOT_ALLOWED_EN = ("Your account is enabled for working on surveys and groups you were invited to. Designs of your own "
                  "are made by those who may create surveys of their own; for that, write to the platform admins via "
                  "“Give feedback” (🐞 at the top). Designs shared with you, you use and edit as before.")


def not_allowed():
    """NOT_ALLOWED in the language of the page."""
    return de_en(NOT_ALLOWED, NOT_ALLOWED_EN)


def may_create(user):
    """May this researcher make designs of their own (new, duplicate, a survey's look kept as a design)? Who may
    create surveys (auth.may_create_surveys). Using designs shared with them, and editing those whose owner allowed
    it, needs no such right."""
    from app.auth import may_create_surveys

    return may_create_surveys(user)


class Holder:
    """A design as app.theme_edit sees it: `.theme`, `.uid` (upload folder), `.languages`; and what the sample page
    asks of a survey."""

    def __init__(self, design):
        data = theme.clean(design.data) or theme.standard()
        self.design, self.theme, self.uid = design, design.data, folder_uid(design)
        alt = (data.get("logo") or {}).get("alt", {})
        self.languages = sorted({"de", "en"} | set(alt))
        self.default_language, self.title, self.id = "de", design.name, None


def _store(design, new):
    """A design always holds a complete theme (the standard look is a design like any other)."""
    design.data = new or theme.standard()


def rights():
    """What a person a design is shared with may do: use it (apply and duplicate) or also edit it (DesignEditor)."""
    return {"use": (de_en("Anwenden", "Use"), de_en("anwenden und duplizieren, nicht ändern", "apply and duplicate, not change")),
            "edit": (de_en("Bearbeiten", "Edit"), de_en("auch ändern; Umbenennen, Teilen und Löschen bleiben bei Ihnen",
                                                        "also change it; renaming, sharing and deleting stay with you"))}


def holder(uid):
    """For app.media, which stores by the folder name of a survey."""
    return types.SimpleNamespace(uid=uid)


# What the owner changes on the page "Designs" (tests/platform/test_route_content.py). The caller commits.

def rename(design, name):
    design.name = _name(name)


def delete(design):
    """The design goes; surveys that used it keep their look. The caller removes its folder after the commit."""
    db.session.delete(design)


def unshare(design, user_id):
    """The share with a person ends, and with it the right to edit."""
    design.shares = [s for s in design.shares if s.user_id != user_id]
    design.editors = [e for e in design.editors if e.user_id != user_id]


def set_editor(design, user_id, allow):
    """A person the design is shared with may change it (allow) or not any more."""
    if not allow:
        design.editors = [e for e in design.editors if e.user_id != user_id]
    elif not any(e.user_id == user_id for e in design.editors):
        design.editors.append(DesignEditor(user_id=user_id))


def share_with_org(design, on):
    design.org_shared = on


def unshare_group(design, group_id):
    design.group_shares = [s for s in design.group_shares if s.group_id != group_id]
