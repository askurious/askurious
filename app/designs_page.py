"""The pages of app/designs.py (the blueprint "designs"). Its logic stays in app/designs.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import autosave, designs, people_keys, theme
from app.auth import ORCID_RE
from app.extensions import db
from app.ids import db_id
from app.lang import de_en
from app.media import upload_folder
from app.models import Contact, Design, DesignEditor, DesignGroupShare, DesignShare, User, WorkGroup
from app import storage


bp = Blueprint("designs", __name__, url_prefix="/designs")


def _own(design_id):
    design = db.session.get(Design, design_id)
    if design is None or design.owner_id != current_user.id:
        abort(404)
    return design


def _editable(design_id):
    design = db.session.get(Design, design_id)
    if not designs.may_edit(current_user, design):
        abort(404)
    return design


def _back():
    return redirect(url_for("designs.index"))


def _edit_urls(design):
    return {name: url_for(f"designs.{endpoint}", design_id=design.id) for name, endpoint in (
        ("save", "save"), ("sample", "sample"), ("check", "check"), ("logo", "upload_logo"),
        ("logo_remove", "remove_logo"), ("partner", "partner_logo"), ("colours", "logo_colours"))}


@bp.route("/<int:design_id>")
@login_required
def edit(design_id):
    """The page "Erscheinungsbild" for a design: colours, font, logo and partner logos, with the live preview."""
    design = _editable(design_id)
    holder = designs.Holder(design)
    current = theme.clean(design.data) or theme.standard()
    return render_template("surveys/design.html", survey=None, design=design, current=current, u=_edit_urls(design),
                           uid=holder.uid, langs=holder.languages, presets=theme.presets_for(current_user, current["preset"]),
                           can_edit=True, locked=False, designs=[], can_save=False)


@bp.route("/<int:design_id>", methods=["POST"])
@login_required
@autosave.aware
def save(design_id):
    from app import theme_edit

    design = _editable(design_id)
    before = theme.clean(design.data) or theme.standard()
    back = redirect(url_for("designs.edit", design_id=design.id))
    if request.form.get("reset"):  # colours, font and corners; logo and partner logos stay
        new = theme.clean({"logo": before.get("logo"), "partners": before.get("partners"),
                           "image_rights": before.get("image_rights")})
    else:
        new = theme_edit.from_form(request.form, designs.Holder(design))
    designs._store(design, new)
    db.session.commit()
    flash(de_en("Design gespeichert. Befragungen, die es schon verwenden, behalten ihre Kopie.",
                "Design saved. Surveys that already use it keep their copy.")
          + ("" if design.owner_id == current_user.id else de_en(" Es gehört {owner}; Sie haben das Recht, es zu bearbeiten.",
                                                                 " It belongs to {owner}; you have the right to edit it.",
                                                                 owner=design.owner.display_name)),
          "success")
    saved = theme.clean(design.data) or theme.standard()
    ignored = [] if request.form.get("reset") else theme_edit.ignored_by_template(saved, request.form)
    if ignored:
        flash(de_en("Nicht übernommen: {what}. Beim Farbschema „{name}“ sind sie durch das Corporate Design festgelegt.",
                    "Not applied: {what}. The colour scheme “{name}” fixes them by its corporate design.",
                    what=de_en(" und ", " and ").join(ignored), name=theme.name(saved)), "warning")
    return back


@bp.route("/<int:design_id>/sample")
@login_required
def sample(design_id):
    from app import theme_edit

    holder = designs.Holder(_editable(design_id))
    return theme_edit.sample_page(holder, request.args, request.args.get("lang") if request.args.get("lang") in holder.languages else "de")


@bp.route("/<int:design_id>/look")
@login_required
def look_page(design_id):
    """The sample page in the stored look of a design, for the small view on its tile (page "Designs"): for the
    owner and for those the design is shared with. Nothing of a query is taken."""
    from app import theme_edit

    design = db.session.get(Design, design_id)
    if design is None or (design.owner_id != current_user.id and design not in designs.shared_with(current_user)):
        abort(404)
    return theme_edit.sample_page(designs.Holder(design), {}, "de", short=True)


@bp.route("/<int:design_id>/check")
@login_required
def check(design_id):
    from app import theme_edit

    return theme_edit.check(designs.Holder(_editable(design_id)), request.args)


def _files_step(design_id, step, anchor):
    from app import media, theme_edit

    design = _editable(design_id)
    holder = designs.Holder(design)
    back = redirect(url_for("designs.edit", design_id=design.id) + anchor)
    try:
        new, message, gone = step(holder)
    except theme_edit.Refused as e:
        if str(e):
            flash(str(e), "error")
        return back
    designs._store(design, new)
    db.session.commit()
    for name in gone:
        media.delete(holder, name)
    flash(message.replace(de_en(" der Befragung", " of the survey"), ""), "success")
    return back


@bp.route("/<int:design_id>/logo", methods=["POST"])
@login_required
def upload_logo(design_id):
    from app import theme_edit

    return _files_step(design_id, lambda holder: theme_edit.upload_logo(holder, request.form, request.files), "#logo")


@bp.route("/<int:design_id>/logo/remove", methods=["POST"])
@login_required
def remove_logo(design_id):
    from app import theme_edit

    return _files_step(design_id, lambda holder: theme_edit.remove_logo(holder, request.form), "#logo")


@bp.route("/<int:design_id>/partner", methods=["POST"])
@login_required
def partner_logo(design_id):
    from app import theme_edit

    return _files_step(design_id, lambda holder: theme_edit.partner_logo(holder, request.form, request.files), "#partner")


@bp.route("/<int:design_id>/logo/colours")
@login_required
def logo_colours(design_id):
    from app import theme_edit

    return theme_edit.logo_colours(designs.Holder(_editable(design_id)))


@bp.route("/new", methods=["POST"])
@login_required
def new():
    """A design from scratch (the standard look), to be shaped in the editor."""
    if not designs.may_create(current_user):
        flash(designs.not_allowed(), "error")
        return _back()
    if len(designs.mine(current_user)) >= designs.MAX_DESIGNS:
        flash(de_en("Mehr als {n} Designs lassen sich nicht anlegen.", "You cannot create more than {n} designs.", n=designs.MAX_DESIGNS), "error")
        return _back()
    design = designs.create(current_user, request.form.get("name") or de_en("Neues Design", "New design"), None)
    db.session.commit()
    return redirect(url_for("designs.edit", design_id=design.id))


@bp.route("/")
@login_required
def index():
    contacts = list(db.session.scalars(db.select(Contact).filter_by(owner_id=current_user.id).order_by(Contact.last_used_at.desc())))
    own = designs.mine(current_user)
    shared_to = {s.user_id for d in own for s in d.shares if s.user_id}  # the names of these people only
    names = {u.id: u.name for u in db.session.scalars(db.select(User).filter(User.id.in_(shared_to))) if u.name} \
        if shared_to else {}
    names.update({c.user_id: c.name for c in contacts if c.name and c.user_id and c.user_id not in names})
    from app import groups

    # "Person hinzufügen" of one tile (_people.html, S8): the search for the design in ?share=
    share_for, q, results = request.args.get("share", type=int), request.args.get("q", "").strip(), None
    target = next((d for d in own if d.id == share_for), None)
    if target is not None and q:
        from app.surveys import search_to_share

        from app.surveys import people_keys_of

        results = search_to_share(q, people_keys_of(target.shares) | {current_user.orcid})
    return render_template("designs/index.html", own=own, shared=designs.shared_with(current_user),
                           share_for=target.id if target else None, q=q, results=results, rights=designs.rights(),
                           contacts=contacts, names=names, look=designs.look, folder_uid=designs.folder_uid, usable=designs.usable,
                           builtin=theme.presets_for(current_user), my_groups=groups.of(current_user),
                           via_groups=designs.via_groups, may_edit=designs.may_edit, may_create=designs.may_create(current_user),
                           not_allowed=designs.not_allowed())


@bp.route("/<int:design_id>/rename", methods=["POST"])
@login_required
@autosave.aware
def rename(design_id):
    design = _own(design_id)
    design.name = designs._name(request.form.get("name"))
    db.session.commit()
    flash(de_en("Name gespeichert.", "Name saved."), "success")
    return _back()


@bp.route("/<int:design_id>/delete", methods=["POST"])
@login_required
def delete(design_id):
    design = _own(design_id)
    uid = designs.folder_uid(design)
    db.session.delete(design)
    db.session.commit()
    storage.rmtree(upload_folder(uid), ignore_errors=True)
    flash(de_en("Design gelöscht. Befragungen, die es verwendet haben, behalten ihr Erscheinungsbild.",
                "Design deleted. Surveys that used it keep their look."), "success")
    return _back()


@bp.route("/<int:design_id>/duplicate", methods=["POST"])
@login_required
def duplicate(design_id):
    """An own, changeable copy of an own or a shared design."""
    source = db.session.get(Design, design_id)
    if not designs.usable(current_user, source):
        abort(404)
    if not designs.may_create(current_user):
        flash(designs.not_allowed(), "error")
        return _back()
    if len(designs.mine(current_user)) >= designs.MAX_DESIGNS:
        flash(de_en("Mehr als {n} Designs lassen sich nicht anlegen.", "You cannot create more than {n} designs.", n=designs.MAX_DESIGNS), "error")
        return _back()
    suffix = de_en(" (Kopie)", " (copy)")
    designs.create(current_user, source.name[:designs.MAX_NAME - len(suffix)] + suffix, source.data, designs.folder_uid(source))
    db.session.commit()
    flash(de_en("Design dupliziert.", "Design duplicated."), "success")
    return _back()


@bp.route("/<int:design_id>/share", methods=["POST"])
@login_required
def share(design_id):
    """Share with a person, found by "Person hinzufügen" (or an ORCID iD); right=edit also gives the right to edit,
    as "Bearbeiten erlauben" afterwards would."""
    design = _own(design_id)
    from app import accounts, orgs
    from app.surveys import _remember_contact

    orcid = (request.form.get("orcid") or "").strip()
    known = people_keys.account(orcid, create=False)
    if not ORCID_RE.match(orcid) and accounts.local_account(orcid) is None:
        flash(de_en("Bitte eine ORCID iD angeben (0000-0000-0000-0000) oder eine Person aus den Kontakten wählen.",
                    "Please give an ORCID iD (0000-0000-0000-0000) or choose a person from your contacts."), "error")
    elif known is not None and known.id == current_user.id:
        flash(de_en("Das Design gehört Ihnen bereits.", "The design already belongs to you."), "error")
    elif known is not None and any(s.user_id == known.id for s in design.shares):
        flash(de_en("Mit dieser Person ist das Design schon geteilt.", "The design is already shared with this person."), "error")
    elif orgs.sharing_refused(current_user, design, orcid):
        flash(orgs.sharing_refused(current_user, design, orcid), "error")
    else:
        name = (request.form.get("name") or "").strip()[:200]
        user = people_keys.account(orcid, name)  # a pending account for an iD that never signed in
        design.shares.append(DesignShare(user=user))
        _remember_contact(user, name)  # the name stays next to the account
        if request.form.get("right") == "edit":
            design.editors.append(DesignEditor(user=user))
            flash(de_en("Design geteilt. Die Person kann es anwenden, duplizieren und bearbeiten; Umbenennen, Teilen und "
                        "Löschen bleiben bei Ihnen.",
                        "Design shared. The person can apply, duplicate and edit it; renaming, sharing and deleting stay "
                        "with you."), "success")
        else:
            flash(de_en("Design geteilt. Die Person kann es anwenden und duplizieren, aber nicht ändern.",
                        "Design shared. The person can apply and duplicate it, but not change it."), "success")
        db.session.commit()
    return redirect(url_for("designs.index") + f"#design-{design.id}")


def _person_id():
    """The account a form names: its id (field "user"), from a page of before its key (field "orcid")."""
    uid = request.form.get("user", type=int)
    if uid is not None:
        return uid
    user = people_keys.account(request.form.get("orcid"), create=False)
    return user.id if user is not None else None


@bp.route("/<int:design_id>/unshare", methods=["POST"])
@login_required
def unshare(design_id):
    design = _own(design_id)
    uid = _person_id()
    design.shares = [s for s in design.shares if s.user_id != uid]
    design.editors = [e for e in design.editors if e.user_id != uid]  # the right to edit ends with the share
    db.session.commit()
    flash(de_en("Freigabe beendet. Befragungen, die das Design schon verwenden, behalten ihr Erscheinungsbild.",
                "Sharing ended. Surveys that already use the design keep their look."), "success")
    return _back()


@bp.route("/<int:design_id>/editor", methods=["POST"])
@login_required
def editor(design_id):
    """The owner gives a person the design is shared with the right to change it (allow=1), or takes it."""
    design = _own(design_id)
    uid = _person_id()
    if uid is None or not any(s.user_id == uid for s in design.shares):
        abort(404)
    has = any(e.user_id == uid for e in design.editors)
    if request.form.get("allow"):
        if not has:
            design.editors.append(DesignEditor(user_id=uid))
        flash(de_en("Die Person kann das Design jetzt auch bearbeiten. Umbenennen, Teilen und Löschen bleiben bei Ihnen.",
                    "The person can now also edit the design. Renaming, sharing and deleting stay with you."), "success")
    else:
        design.editors = [e for e in design.editors if e.user_id != uid]
        flash(de_en("Die Person kann das Design weiter anwenden und duplizieren, aber nicht mehr bearbeiten.",
                    "The person can still apply and duplicate the design, but no longer edit it."), "success")
    db.session.commit()
    return _back()


@bp.route("/<int:design_id>/share-group", methods=["POST"])
@login_required
def share_group(design_id):
    """Share with one of the own groups: all its members, also future ones, can use and duplicate the design."""
    design = _own(design_id)
    group = db.session.get(WorkGroup, request.form.get("group", type=db_id) or 0)
    from app import orgs

    if group is None or group.member_of(current_user) is None:
        flash(de_en("Bitte eine Ihrer Gruppen wählen.", "Please choose one of your groups."), "error")
    elif not orgs.same(group, design):  # only within the design's organisation (app/orgs.py, A8)
        flash(orgs.fenced_out(), "error")
    elif any(s.group_id == group.id for s in design.group_shares):
        flash(de_en("Mit dieser Gruppe ist das Design schon geteilt.", "The design is already shared with this group."), "error")
    else:
        design.group_shares.append(DesignGroupShare(group_id=group.id))
        db.session.commit()
        flash(de_en("Design mit der Gruppe „{name}“ geteilt. Alle Mitglieder, auch künftige, können es anwenden und "
                    "duplizieren, aber nicht ändern.",
                    "Design shared with the group “{name}”. All members, future ones too, can apply and duplicate it, "
                    "but not change it.", name=group.name), "success")
    return _back()


@bp.route("/<int:design_id>/share-org", methods=["POST"])
@login_required
def share_org(design_id):
    """Share with the whole organisation the design belongs to, or stop (app/orgs.py, A13): every member, also future
    ones, can apply and duplicate it, not change it."""
    from app import orgs

    design = _own(design_id)
    design.org_shared = request.form.get("state") == "on"
    db.session.commit()
    name = orgs.label(orgs.get(orgs.of(design)))
    flash(de_en("Design mit der ganzen Organisation „{o}“ geteilt.", "Design shared with the whole organisation “{o}”.",
                o=name) if design.org_shared else
          de_en("Das Design ist nicht mehr mit der ganzen Organisation geteilt.",
                "The design is no longer shared with the whole organisation."), "success")
    return _back()


@bp.route("/<int:design_id>/unshare-group", methods=["POST"])
@login_required
def unshare_group(design_id):
    design = _own(design_id)
    group_id = request.form.get("group", type=int)
    design.group_shares = [s for s in design.group_shares if s.group_id != group_id]
    db.session.commit()
    flash(de_en("Freigabe beendet. Befragungen, die das Design schon verwenden, behalten ihr Erscheinungsbild.",
                "Sharing ended. Surveys that already use the design keep their look."), "success")
    return _back()
