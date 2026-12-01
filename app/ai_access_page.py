"""The page "KI-Zugang" under "Konto" (blueprint "ai_access"): saving, checking and removing an own access, the
team confirmations and the switch for generative AI. What an access is, who it sends to and the guarded calls stand in
app/ai_access.py, which has no pages (architecture review 2026-11-29, E5)."""
import sys
from datetime import timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import ai_access, autosave, secrets_box
from app.extensions import db
from app.lang import de_en


bp = Blueprint("ai_access", __name__, url_prefix="/account/ai")


# --- pages ----------------------------------------------------------------------------------------------------


def _back():
    from app import account_setup

    return account_setup.back("ai") or redirect(url_for("accounts.connections") + "#ki-zugang")


def _limited():
    if ai_access.allow_save(current_user.id):
        return False
    flash(de_en("Zu viele Versuche in der letzten Stunde. Bitte später erneut.",
                "Too many attempts in the last hour. Please try again later."), "error")
    return True


@bp.route("/save", methods=["POST"])
@login_required
def save():
    """Provider, address, key and "gültig bis"; reads the models at once (E5)."""
    from app.models import AiAccess, utcnow
    from app.timeutil import to_local

    from app import accounts_web

    from app import account_setup

    again = accounts_web.need_fresh(url_for("account_setup.step", name="ai") if account_setup.due() else url_for("accounts.connections") + "#ki-zugang")
    if again:
        return again
    if ai_access._off() or _limited():
        return _back()
    provider = request.form.get("provider") or ""
    if provider not in ai_access.PROVIDERS:
        flash(de_en("Bitte einen Anbieter wählen.", "Please choose a provider."), "error")
        return _back()
    r = ai_access.row(current_user)
    key = "".join((request.form.get("key") or "").split())
    if len(key) > ai_access.MAX_KEY or (not key and r is None):
        flash(de_en("Bitte den API-Schlüssel einfügen.", "Please paste the API key."), "error")
        return _back()
    try:
        base = ai_access.PROVIDERS[provider] or ai_access.check_url(request.form.get("base_url"))
    except ai_access.AccessError as e:
        flash(str(e), "error")
        return _back()
    # the stored key only goes to the address it was given for: a new provider or address needs the key again
    use_key = key or (secrets_box.decrypt(r.key_enc) if (r.provider, r.base_url) == (provider, base) else "")
    if not use_key:
        flash(de_en("Bitte den API-Schlüssel einfügen.", "Please paste the API key."), "error")
        return _back()
    try:
        ids = ai_access.model_ids(ai_access.client(r, base_url=base, key=use_key))
    except Exception as e:  # 401/403 from /models: the key does not open the service
        current_app.logger.info("AI access: key refused on save: %s", type(e).__name__)
        flash(ai_access.error_text(ai_access.error_code(e)), "error")
        return _back()
    if r is None:
        r = AiAccess(user_id=current_user.id, text_model="")
        db.session.add(r)
    if r.provider != provider:
        r.text_model = ""
    r.provider, r.base_url = provider, base
    if key:
        ai_access.lock_key(r, key)
    r.models = ids
    if r.text_model and ids and r.text_model not in ids:
        r.text_model = ""
    if not r.text_model and len(ids) == 1:
        r.text_model = ids[0]
    until = ai_access._valid_until(request.form.get("valid_until"))
    if until is None and key and provider == "kiconnect":
        until = to_local(utcnow()).date() + timedelta(days=ai_access.KICONNECT_DAYS)
    if key or "valid_until" in request.form:
        r.valid_until = until
    r.last_error, r.checked_at = None, utcnow()
    db.session.commit()
    if ids and not r.text_model:
        flash(de_en("Gespeichert. Bitte jetzt das Modell wählen.", "Saved. Please choose the model now."), "success")
    elif not ids:
        flash(de_en("Gespeichert. Die Modellliste war nicht lesbar; bitte den Modellnamen eintragen.",
                    "Saved. The model list could not be read; please type the model name."), "success")
    else:
        flash(de_en("Gespeichert.", "Saved."), "success")
    return _back()


@bp.route("/model", methods=["POST"])
@login_required
@autosave.aware
def model():
    """The model of the own access: saved on its choice in the list, a typed one when its field is left (autosave;
    a refusal shows in the line of the form)."""
    r = ai_access.row(current_user)
    if r is None:
        return _back()
    name = " ".join((request.form.get("model") or "").split())[:120]
    # "": the platform's access (the dialog after a limit, app/ai_fetch.py); the list stays for a later choice
    if name and not ai_access.MODEL_RE.match(name):  # audit 2026-10-13, XS-4
        flash(de_en("Diesen Modellnamen kann Askurious nicht verwenden.", "Askurious cannot use this model name."), "error")
        return _back()
    if name and r.models and name not in r.models:
        flash(de_en("Bitte ein Modell aus der Liste wählen.", "Please choose a model from the list."), "error")
        return _back()
    r.text_model = name
    r.last_error = None
    db.session.commit()
    flash(de_en("Modell gespeichert.", "Model saved."), "success")
    return _back()


@bp.route("/check", methods=["POST"])
@login_required
def check():
    """"Verbindung prüfen": /models and a tiny request with a schema; reports in green or names the failure."""
    from app import ai

    r = ai_access.row(current_user)
    if r is None or ai_access._off() or _limited():
        return _back()
    try:
        c = ai_access.client(r)
        ids = ai_access.model_ids(c)
        if ids:
            r.models = ids
            db.session.commit()
        if not r.text_model:
            raise ai_access.AccessError(de_en("Bitte zuerst ein Modell wählen.", "Please choose a model first."))
        ai.ask(c, r.provider, r.text_model, "Answer as JSON.", 'Antworte mit OK: {"answer": "OK"}', "check", ai_access.CHECK_SCHEMA)
    except ai_access.AccessError as e:
        flash(str(e), "error")
        return _back()
    except Exception as e:
        code = ai_access.error_code(e)
        ai_access.note_error(r.user_id, code)
        current_app.logger.info("AI access check failed: %s", code)
        flash(ai_access.error_text(code), "error")
        return _back()
    ai_access.note_error(r.user_id, None)
    flash(de_en("Verbindung steht, Modell antwortet.", "Connected, the model answers."), "success")
    return _back()


@bp.route("/remove", methods=["POST"])
@login_required
def remove():
    """Deletes the stored key; also when the feature is off, so nobody keeps a key they cannot see."""
    r = ai_access.row(current_user)
    if r is not None:
        db.session.delete(r)
        db.session.commit()
        flash(de_en("Eigener KI-Zugang entfernt; der gespeicherte Schlüssel wurde gelöscht. Beim Anbieter bleibt er "
                    "gültig, bis er dort widerrufen wird oder abläuft.", "Own AI access removed; the stored key was "
                    "deleted. At the provider it stays valid until it is revoked there or expires."), "success")
    return _back()


@bp.route("/")
@login_required
def page():
    """The page "KI-Nutzung" (E1): the switch, the access in use, the own access, the statistics, the platform's
    models, what one may do with them."""
    r = ai_access.row(current_user)
    calls, sums = ai_access.usage(current_user)
    return render_template("accounts/ai.html", ai_access=r, ai_access_days=ai_access.days_left(r), ai_mod=sys.modules[__name__],
                           calls=calls, sums=sums, days=ai_access.DAYS, today=ai_access.today(current_user),
                           platform=ai_access.platform_models(), own_now=ai_access.active(current_user))


@bp.route("/switch", methods=["POST"])
@login_required
@autosave.aware
def switch():
    """"Generative KI nutzen" (E4): saved on the click; the page draws itself anew (what shows depends on it)."""
    current_user.ai_enabled = request.form.get("ai_enabled") == "1"
    db.session.commit()
    flash(de_en("Gespeichert.", "Saved."), "success")
    return redirect(url_for("ai_access.page"))
