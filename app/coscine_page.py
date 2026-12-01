"""The pages of app/coscine.py (the blueprint "coscine"). Its logic stays in app/coscine.py, which has no pages, so that modules without pages
can import it (architecture review 2026-11-29, E5)."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import autosave, background_jobs, coscine, secrets_box
from app.extensions import db
from app.lang import de_en, english
from app.models import CoscineConnection


bp = Blueprint("coscine", __name__, url_prefix="/coscine")


# --- pages ---------------------------------------------------------------------------------------------------


def _back(survey):
    if survey.interview is not None:
        return url_for("interview.export", code=survey.code) + "#coscine"
    return url_for("surveys.data", survey_id=survey.id) + "#coscine"


@bp.route("/connect", methods=["POST"])
@login_required
def connect():
    from app import accounts_web

    again = accounts_web.need_fresh(url_for("accounts.connections") + "#coscine")
    if again:
        return again

    back = redirect(url_for("accounts.connections") + "#coscine")
    token = "".join((request.form.get("token") or "").split())
    if not token or len(token) > 8000:
        flash(de_en("Bitte das Zugriffstoken aus Coscine einfügen.", "Please paste the access token from Coscine."), "error")
        return back
    try:
        me = coscine.Client(token).me()
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return back
    conn = coscine.connection(current_user) or CoscineConnection(user_id=current_user.id)
    conn.token, conn.expires_at = secrets_box.encrypt(token), coscine.token_expiry(token)
    conn.name = " ".join(str(me.get("displayName") or "").split())[:300]
    db.session.add(conn)
    coscine.clear_token_warnings(current_user.id)
    db.session.commit()
    flash(de_en("Mit Coscine verbunden als {name}.", "Connected with Coscine as {name}.", name=conn.name) if conn.name
          else de_en("Mit Coscine verbunden.", "Connected with Coscine."), "success")
    return back


@bp.route("/disconnect", methods=["POST"])
@login_required
def disconnect():
    """Deletes the stored token; also when the feature is off, so nobody keeps a token they cannot see."""
    conn = coscine.connection(current_user)
    coscine._checked.pop(current_user.id, None)
    if conn is not None:
        db.session.delete(conn)
        db.session.commit()
        flash(de_en("Coscine-Verbindung getrennt; das gespeicherte Token wurde gelöscht. In Coscine bleibt es gültig, "
                    "bis es dort widerrufen wird oder abläuft.",
                    "Coscine connection removed; the stored token was deleted. In Coscine it stays valid until it is "
                    "revoked there or expires."), "success")
    return redirect(url_for("accounts.connections") + "#coscine")


@bp.route("/survey/<sid:survey_id>", methods=["GET", "POST"])
@login_required
def store(survey_id):
    """In Coscine ablegen: first the target (project and resource), then what goes along and the metadata."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    if survey.live is not None:
        abort(404)
    if coscine.connection(current_user) is None:
        flash(de_en("Bitte zuerst unter „Konto › Verbindungen“ ein Coscine-Token hinterlegen.",
                    "Please first add a Coscine token under “Account › Connections”."), "error")
        return redirect(url_for("accounts.connections") + "#coscine")
    state = survey.coscine or {}
    target = request.values.get("ziel") or ""
    try:
        client = coscine.client_for(current_user)
        if not target:
            return render_template("coscine/store.html", survey=survey, step="target", targets=coscine.targets(client),
                                   chosen=f"{state.get('project', '')}:{state.get('resource', '')}", back=_back(survey), kind_label=coscine.kind_label,
                                   conn=coscine.connection(current_user), days=coscine.days_left(coscine.connection(current_user)))
        project_id, _, resource_id = target.partition(":")
        if not project_id or not resource_id or not client.may_write(project_id):
            raise coscine.CoscineError(de_en("In diese Ressource darf das Coscine-Konto nicht schreiben.",
                                     "The Coscine account may not write to this resource."))
        project, resource = client.project(project_id), client.resource(project_id, resource_id)
        if not resource.get("id") or not coscine.writable(resource):
            raise coscine.CoscineError(de_en("Diese Ressource nimmt keine Dateien über Askurious an (schreibgeschützt, in Wartung oder ein Typ ohne Ablage).",
                                     "This resource does not accept files from Askurious (read-only, in maintenance or a type without storage)."))
        uri = (resource.get("applicationProfile") or {}).get("uri") or ""
        profile = coscine.load_profile(client, uri)
        room = coscine.space(client, project_id, resource_id)
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return redirect(url_for("coscine.store", survey_id=survey.id) if target else _back(survey))
    consent = survey.consent_item if survey.interview is None else None
    public = ((resource.get("visibility") or {}).get("displayName") or "").lower() == "public"
    view = dict(survey=survey, step="content", target=target, project=project, resource=resource, profile=profile,
                missing=profile.missing(), choices=coscine.choices(survey), handle=coscine.handle_url(resource.get("pid")),
                worm=coscine.is_worm(resource), kind=coscine.kind_label(resource), room=room, space_warn=coscine.SPACE_WARN, size_text=coscine.size_text,
                warn_public=public and consent is not None and not consent.config.get("open_data"),
                back=_back(survey), conn=coscine.connection(current_user), days=coscine.days_left(coscine.connection(current_user)))
    if request.method == "GET":
        return render_template("coscine/store.html", fields=coscine.form_fields(profile, survey, project, current_user),
                               ticked={k for k, _, _, on in view["choices"] if on}, **view)
    ticked = {k for k, _, _, _ in view["choices"] if request.form.get(k)}
    values, problems = coscine.read_values(profile, request.form)
    if view["missing"]:
        problems.append(de_en("Das Metadatenprofil dieser Ressource verlangt Angaben, die Askurious nicht ausfüllen kann.",
                              "The metadata profile of this resource asks for details Askurious cannot fill in."))
    if not {k for k in ticked if k not in ("offen", "abbrueche")}:
        problems.append(de_en("Bitte mindestens einen Teil zum Ablegen ankreuzen.", "Please tick at least one part to store."))
    shown = [(f, values.get(f["path"], "")) for f in profile.fields if profile.offered(f)]
    if problems:
        for p in problems:
            flash(p, "error")
        return render_template("coscine/store.html", fields=shown, ticked=ticked, **view), 400
    try:
        entry = coscine.upload(survey, client, project, resource, profile, values, ticked, current_user.name or "", room=room)
    except coscine.CoscineError as e:
        if isinstance(e, coscine.PartialUpload):  # noted, so the block "Coscine" names the incomplete folder
            survey.coscine = {**state, "uploads": ([e.entry] + list(state.get("uploads") or []))[:coscine.MAX_UPLOADS]}
            db.session.commit()
            current_app.logger.warning("coscine: upload of survey %s broke off in %s", survey.id, e.entry["folder"])
        flash(str(e), "error")
        return render_template("coscine/store.html", fields=shown, ticked=ticked, **view), 502
    kept = dict(state.get("values") or {})
    kept[profile.uri] = values
    auto, auto_off = coscine._auto_after_target(state, project_id, resource_id, current_user.id)
    survey.coscine = {**state, "project": project_id, "resource": resource_id, "values": kept, **auto,
                      "uploads": ([entry] + list(state.get("uploads") or []))[:coscine.MAX_UPLOADS], **coscine._space_state(entry)}
    db.session.commit()
    flash(de_en("{n} Dateien in Coscine abgelegt ({resource}, Ordner {folder}).", "{n} files stored in Coscine ({resource}, folder {folder}).",
                n=len(entry["files"]), resource=entry["resource"], folder=entry["folder"]), "success")
    if auto_off:
        flash(de_en("Die automatische Ablage ist ausgeschaltet: Sie lief mit dem Coscine-Token einer anderen Person in "
                    "das bisherige Ziel. Wer sie für das neue Ziel möchte, schaltet sie mit dem eigenen Token wieder ein.",
                    "The automatic upload is switched off: it ran with another person's Coscine token into the previous "
                    "target. Anyone who wants it for the new target switches it on again with their own token."), "warning")
    return redirect(_back(survey))


@bp.route("/survey/<sid:survey_id>/automatic", methods=["POST"])
@login_required
@autosave.aware
def auto(survey_id):
    """The tick "automatisch ablegen" in the block "Coscine": off unless ticked; it uses the token of whoever ticks it."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    state = dict(survey.coscine or {})
    on = bool(request.form.get("auto"))
    if on and (coscine.connection(current_user) is None or not state.get("resource")):
        flash(de_en("Die automatische Ablage braucht ein hinterlegtes Coscine-Token und eine erste Ablage von Hand.",
                    "The automatic upload needs a stored Coscine token and a first upload by hand."), "error")
    else:
        # the target goes along: the token of this person writes only where they switched it on (Abgleich 2026-10-15 H2)
        survey.coscine = {**state, "auto": {"on": True, "user_id": current_user.id, "name": current_user.name or "",
                                            "project": state.get("project"), "resource": state.get("resource")}
                          if on else {"on": False}}
        db.session.commit()
        flash(de_en("Automatische Ablage in Coscine {when} eingeschaltet.", "Automatic upload to Coscine {when} switched on.",
                    when=coscine.auto_label(survey)) if on
              else de_en("Automatische Ablage in Coscine ausgeschaltet.", "Automatic upload to Coscine switched off."), "success")
    return redirect(_back(survey))


def _upload_view(survey_id):
    """The survey (role "Verwalten"), its Coscine state and a client with the person's token; or a redirect."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="admin")
    if survey.live is not None:
        abort(404)
    if coscine.connection(current_user) is None:
        flash(de_en("Bitte zuerst unter „Konto › Verbindungen“ ein Coscine-Token hinterlegen.",
                    "Please first add a Coscine token under “Account › Connections”."), "error")
        return survey, None, redirect(url_for("accounts.connections") + "#coscine")
    return survey, coscine.client_for(current_user), None


@bp.route("/survey/<sid:survey_id>/check", methods=["POST"])
@login_required
def check_page(survey_id):
    """"In Coscine prüfen" at an upload in the block "Coscine": its folder in Coscine against what Askurious noted at
    the upload; with "gründlich" also the SHA-256 of each file (K2, E3: only on request, E4: up to DEEP_LIMIT)."""
    survey, client, away = _upload_view(survey_id)
    if away:
        return away
    state = dict(survey.coscine or {})
    uploads = list(state.get("uploads") or [])
    folder = request.form.get("ordner") or ""
    index = next((i for i, u in enumerate(uploads) if u.get("folder") == folder), None)
    if index is None:
        abort(404)
    entry = uploads[index]
    project_id, resource_id = coscine.where(state, entry)
    try:
        if not resource_id:
            raise coscine.CoscineError(de_en("Für diese Ablage ist kein Ziel bekannt.", "No target is known for this upload."))
        rows, deep = coscine.check_upload(client, project_id, resource_id, entry, deep=bool(request.form.get("gruendlich")))
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return redirect(_back(survey))
    bad = [r for r in rows if r["state"] in ("missing", "changed")]
    uploads[index] = {**entry, "check": {"at": coscine._now_shown(), "ok": not bad, "deep": deep,
                                         "extra": sum(1 for r in rows if r["state"] == "extra")}}
    survey.coscine = {**state, "uploads": uploads}
    db.session.commit()
    total = sum(int(f.get("size") or 0) for f in entry.get("files") or [])
    return render_template("coscine/check.html", survey=survey, entry=uploads[index], rows=rows, deep=deep,
                           deep_possible=total <= coscine.DEEP_LIMIT, deep_limit=coscine.DEEP_LIMIT, total=total, back=_back(survey),
                           size_text=coscine.size_text)


@bp.route("/survey/<sid:survey_id>/resource")
@login_required
def resource_page(survey_id):
    """"Alles in dieser Ressource": every upload folder of the survey in the resource of the last upload, also those of
    other persons or older than the list in Askurious (K2)."""
    survey, client, away = _upload_view(survey_id)
    if away:
        return away
    state = survey.coscine or {}
    if not state.get("resource"):
        flash(de_en("Noch keine Ablage in Coscine.", "No upload to Coscine yet."), "error")
        return redirect(_back(survey))
    try:
        found = coscine.folders(client, state["project"], state["resource"], survey.uid)
        resource = client.resource(state["project"], state["resource"])
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return redirect(_back(survey))
    known = {u.get("folder") for u in state.get("uploads") or []}
    return render_template("coscine/resource.html", survey=survey, found=found, known=known, back=_back(survey),
                           resource=resource, size_text=coscine.size_text, kind=coscine.kind_label(resource))


@bp.route("/survey/<sid:survey_id>/new", methods=["GET", "POST"])
@login_required
def new_page(survey_id):
    """"Neues Projekt in Coscine": a project (or sub-project) with a first resource, or a resource in a project of the
    person, created from Askurious; afterwards it is the chosen target of "In Coscine ablegen" (K1, E1, E2). Askurious
    creates nothing without this form and deletes nothing in Coscine."""
    survey, client, away = _upload_view(survey_id)
    if away:
        return away
    try:
        options = coscine.new_options(client, survey)
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return redirect(url_for("coscine.store", survey_id=survey.id))
    view = dict(survey=survey, back=url_for("coscine.store", survey_id=survey.id), risk=coscine.RISK_PROFILE, base=coscine.BASE_PROFILE,
                kind_label=coscine.kind_label, english=english(), **options)
    if request.method == "GET":
        return render_template("coscine/new.html", form=options["defaults"], **view)
    try:
        project_id, resource_id, note = coscine.create_target(client, request.form, options)
    except coscine.CoscineError as e:
        flash(str(e), "error")
        form = {**options["defaults"], **{k: request.form.get(k, "") for k in request.form}}
        return render_template("coscine/new.html", form=form, **view), 400
    flash(de_en("In Coscine angelegt. Jetzt wählen, was in die neue Ressource geht.",
                "Created in Coscine. Now choose what goes into the new resource."), "success")
    if note:
        flash(note, "info")
    return redirect(url_for("coscine.store", survey_id=survey.id, ziel=f"{project_id}:{resource_id}"))


@bp.route("/survey/<sid:survey_id>/people", methods=["GET", "POST"])
@login_required
def people_page(survey_id):
    """"Wer sieht die Dateien": the members of the Coscine project of the last upload next to the people with a right
    on the survey; who is missing can be invited, each ticked on its own (or a whole group, E6), with a role after
    E5. Coscine sends the mail. The e-mail address goes to Coscine only on this click (privacy concept)."""
    survey, client, away = _upload_view(survey_id)
    if away:
        return away
    state = survey.coscine or {}
    if not state.get("project"):
        flash(de_en("Erst ein Ziel in Coscine wählen und einmal ablegen.", "First choose a target in Coscine and store once."),
              "error")
        return redirect(_back(survey))
    project_id = state["project"]
    try:
        project = client.project(project_id)
        members, invited = coscine.coscine_people(client, project_id)
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return redirect(_back(survey))
    people = coscine.team(survey)
    if request.method == "POST":
        groups = {g for g in request.form.getlist("gruppe")}
        ticked = set(request.form.getlist("person"))
        chosen = [p for p in people if p["email"] and p["email"] not in members and p["email"] not in invited
                  and (str(p["user"].id) in ticked or any(str(g) in groups for g, _ in p["groups"]))]
        if not chosen:
            flash(de_en("Niemand zum Einladen ausgewählt.", "Nobody selected to invite."), "error")
            return redirect(url_for("coscine.people_page", survey_id=survey.id))
        try:
            ids = coscine.role_ids(client)
            sent = []
            for p in chosen:
                role_id = ids[coscine.COSCINE_ROLE.get(p["role"], "guest")]
                if not role_id:
                    raise coscine.CoscineError(de_en("Coscine nennt die Rolle „Member“ nicht.", "Coscine does not name the role “Member”."))
                client.invite(project_id, p["email"], role_id)
                sent.append(p["user"].display_name)
        except coscine.CoscineError as e:
            flash(str(e), "error")
            return redirect(url_for("coscine.people_page", survey_id=survey.id))
        flash(de_en("In Coscine eingeladen: {names}. Coscine schickt die Einladung per Mail.",
                    "Invited in Coscine: {names}. Coscine sends the invitation by mail.", names=", ".join(sent)), "success")
        return redirect(url_for("coscine.people_page", survey_id=survey.id))
    return render_template("coscine/people.html", survey=survey, project=project, people=people, members=members,
                           invited=invited, coscine_role=coscine.COSCINE_ROLE, back=_back(survey))


@bp.route("/survey/<sid:survey_id>/people/withdraw", methods=["POST"])
@login_required
def withdraw_page(survey_id):
    """Takes back an open invitation into the project of the last upload."""
    survey, client, away = _upload_view(survey_id)
    if away:
        return away
    project_id = (survey.coscine or {}).get("project")
    if not project_id:
        abort(404)
    try:
        _, invited = coscine.coscine_people(client, project_id)
        found = next((i for i in invited.values() if i.get("id") == request.form.get("einladung")), None)
        if found is None:
            abort(404)
        client.withdraw(project_id, found["id"])
    except coscine.CoscineError as e:
        flash(str(e), "error")
    else:
        flash(de_en("Einladung zurückgenommen.", "Invitation withdrawn."), "success")
    return redirect(url_for("coscine.people_page", survey_id=survey.id))


@bp.route("/survey/<sid:survey_id>/publish", methods=["GET", "POST"])
@login_required
def publish_page(survey_id):
    """"Veröffentlichung beantragen": a request to the publication service of the person's organisation for the
    resource of the last upload; the service answers by mail and publishes with a DOI (K5). Not where the uploads may
    hold wording or images without clearance for the public."""
    survey, client, away = _upload_view(survey_id)
    if away:
        return away
    state = dict(survey.coscine or {})
    entry = next((u for u in state.get("uploads") or [] if not u.get("partial")), None)
    if entry is None or not state.get("resource"):
        flash(de_en("Erst einmal vollständig in Coscine ablegen.", "First store completely in Coscine once."), "error")
        return redirect(_back(survey))
    project_id, resource_id = coscine.where(state, entry)
    blocked = coscine.publication_blocked(survey)
    try:
        services = [s_ for s_ in client.publication_services() if s_.get("organizationRor")]
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return redirect(_back(survey))
    view = dict(survey=survey, entry=entry, services=services, blocked=blocked, back=_back(survey),
                requests=state.get("publications") or [])
    if request.method == "GET":
        return render_template("coscine/publish.html", message=coscine.publication_message(survey, entry), **view)
    message = (request.form.get("nachricht") or "").strip()[:4000]
    service = next((s_ for s_ in services if s_["organizationRor"] == request.form.get("dienst")), None)
    if blocked or service is None or not message:
        flash(blocked or de_en("Bitte einen Dienst wählen und eine Nachricht schreiben.",
                               "Please choose a service and write a message."), "error")
        return render_template("coscine/publish.html", message=message, **view), 400
    try:
        client.request_publication(project_id, service["organizationRor"], [resource_id], message)
    except coscine.CoscineError as e:
        flash(str(e), "error")
        return render_template("coscine/publish.html", message=message, **view), 502
    note = {"at": coscine._now_shown(), "by": current_user.name or "", "by_id": current_user.id, "service": service.get("displayName") or "",
            "resource": entry.get("resource") or ""}
    survey.coscine = {**state, "publications": ([note] + list(state.get("publications") or []))[:coscine.MAX_UPLOADS]}
    db.session.commit()
    flash(de_en("Veröffentlichung bei {s} beantragt. Der Dienst meldet sich per Mail.",
                "Publication requested from {s}. The service will reply by mail.", s=note["service"]), "success")
    return redirect(_back(survey))


@bp.route("/pick")
@login_required
def pick_list_plain():
    """The resources and survey files of Coscine for "Aus einer Datei anlegen", where there is no survey yet
    (JSON, package G); the same as pick_list without a survey."""
    if coscine.connection(current_user) is None:
        abort(404)
    client = coscine.client_for(current_user)
    try:
        if not request.args.get("ziel"):
            return {"targets": [{"value": f"{p['id']}:{r['id']}", "label": f"{p.get('displayName') or p.get('name') or ''} › "
                                                                         f"{r.get('displayName') or r.get('name') or ''}"}
                                for p, resources in coscine.targets(client) for r in resources]}
        project_id, resource_id = coscine._pick_target(client, request.args.get("ziel"))
        files = [f for f in client.listing(project_id, resource_id, "", depth=4)
                 if f["path"].lower().endswith(coscine.PICK_KINDS["survey"])][:coscine.PICK_MAX_FILES]
        return {"files": [{"path": f["path"], "size": f.get("size")} for f in files]}
    except coscine.CoscineError as e:
        return {"error": str(e)}, 502


def _pick_view(survey_id):
    """The survey (role "Bearbeiten") and a client with the person's token; JSON 404 else."""
    from app.surveys import get_survey

    survey = get_survey(survey_id, need="editor")
    if coscine.connection(current_user) is None:
        abort(404)
    return survey, coscine.client_for(current_user)


@bp.route("/survey/<sid:survey_id>/pick")
@login_required
def pick_list(survey_id):
    """For "aus Coscine wählen": without `ziel` the resources the person's token sees, with it the files of that
    resource that fit `art` (JSON, K6)."""
    survey, client = _pick_view(survey_id)
    kind = request.args.get("art") if request.args.get("art") in coscine.PICK_KINDS else "image"
    if kind == "media":
        coscine._media_feature()
    try:
        if not request.args.get("ziel"):
            found = [{"value": f"{p['id']}:{r['id']}", "label": f"{p.get('displayName') or p.get('name') or ''} › "
                                                                f"{r.get('displayName') or r.get('name') or ''}"}
                     for p, resources in coscine.targets(client) for r in resources]
            preferred = f"{(survey.coscine or {}).get('project')}:{(survey.coscine or {}).get('resource')}"
            found.sort(key=lambda t: t["value"] != preferred)  # the resource of the last upload first
            return {"targets": found}
        project_id, resource_id = coscine._pick_target(client, request.args.get("ziel"))
        files = [f for f in client.listing(project_id, resource_id, "", depth=4)
                 if f["path"].lower().endswith(coscine.PICK_KINDS[kind])][:coscine.PICK_MAX_FILES]
        return {"files": [{"path": f["path"], "size": f.get("size")} for f in files]}
    except coscine.CoscineError as e:
        return {"error": str(e)}, 502


@bp.route("/survey/<sid:survey_id>/pick/text")
@login_required
def pick_text(survey_id):
    """The text of a table file from Coscine for a table field of the editor (JSON, K6); the field saves itself."""
    _, client = _pick_view(survey_id)
    try:
        return {"text": coscine.as_text(coscine.fetch(client, request.args.get("ziel"), request.args.get("pfad"), "table"))}
    except coscine.CoscineError as e:
        return {"error": str(e)}, 502


@bp.route("/survey/<sid:survey_id>/pick/image/<int:item_id>", methods=["POST"])
@login_required
def pick_image(survey_id, item_id):
    """An image from Coscine as the image of an element, the same way as an upload (checks, size, history). It is
    copied, not linked (E9): the element keeps where it came from and "neu holen" takes the file anew."""
    from app import media, undo
    from app.editor.base import _get_item, _lang, _require_draft
    from app.models import Asset

    survey, client = _pick_view(survey_id)
    item = _get_item(survey, item_id)
    lang = _lang(survey)
    page = redirect(url_for("editor.edit_item", survey_id=survey.id, item_id=item.id, lang=lang) + "#assets")
    if not _require_draft(survey) or not item.kind.has_image:
        return page
    value, path = request.form.get("ziel") or "", request.form.get("pfad") or ""
    try:
        name = media.save_bytes(survey, media.participant_upload(coscine.fetch(client, value, path, "image")))
    except (coscine.CoscineError, ValueError) as e:
        flash(str(e), "error")
        return page
    step = undo.begin(survey)
    media.replace_item_asset(survey, item, Asset(key="", filename=name, source="upload", status=Asset.APPROVED))
    item.config = {**item.config, "source": "upload",
                   "coscine": {"ziel": value, "pfad": path, "at": coscine._now_shown()}}
    step.done(undo.both("Bild von „{code}“ aus Coscine übernommen", "Image of “{code}” taken from Coscine", code=item.code),
              page="item", item=item.id)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    flash(de_en("Bild aus Coscine übernommen.", "Image taken from Coscine."), "success")
    return page


@bp.route("/survey/<sid:survey_id>/pick/media/<int:item_id>", methods=["POST"])
@login_required
def pick_media(survey_id, item_id):
    """A video or audio file from Coscine for a stimulus (value `key` of its loop, "" for one file): loaded in the
    background, then the same way as an upload; copied, not linked (E9). Answers JSON; the editor asks pick_media_state
    until it is done."""
    from app.editor.base import _get_item

    survey, _ = _pick_view(survey_id)
    coscine._media_feature()
    item = _get_item(survey, item_id)
    if item.type != "media":
        abort(404)
    if not survey.is_editable:
        return {"error": de_en("Nur im Entwurf möglich.", "Only possible in a draft.")}, 400
    key = request.form.get("key", "")
    if key not in dict(item.kind.required_keys(item)):
        return {"error": de_en("Unbekannter Wert der Schleife.", "Unknown value of the loop.")}, 400
    value, path = request.form.get("ziel") or "", request.form.get("pfad") or ""
    if not str(path).lower().endswith(coscine.PICK_KINDS["media"]) or ".." in str(path).split("/"):
        return {"error": de_en("Diese Datei passt hier nicht.", "This file does not fit here.")}, 400
    coscine._media_state(item, key, state="running", pfad=path)
    db.session.commit()
    # the file is loaded by the container "jobs" (tests: within the request), which reads the person's token again
    background_jobs.enqueue("coscine_media", survey_id=survey.id, user_id=current_user.id, ref=f"{item.id}:{key}",
                            payload={"item": item.id, "key": key, "value": value, "path": path,
                                     "lang": "en" if english() else "de"})
    return {"ok": True}


@bp.route("/survey/<sid:survey_id>/pick/media/<int:item_id>/state")
@login_required
def pick_media_state(survey_id, item_id):
    """Where the files from Coscine of a stimulus stand: {key: {"state", "error"?, "pfad", "at"}} (JSON)."""
    from app.editor.base import _get_item

    survey, _ = _pick_view(survey_id)
    coscine._media_feature()
    item = _get_item(survey, item_id)
    return {"states": (item.config or {}).get("coscine_media") or {}}
