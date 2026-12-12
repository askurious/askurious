"""Administration > Hintergrundarbeiten (architecture review 2026-11-29, E7, step 1): what runs in the background
right now, in one place and only to read (app/background.py). The check whether this server lets a process of its
own live came here from the tab "Server" with the block of the estimations."""
from flask import current_app, flash, redirect, render_template, request, url_for

from app.admin.pages import bp
from app.lang import de_en


@bp.route("/background", methods=["GET", "POST"])
def background():
    from app import background as work
    from app import compute, estimate, transcribe_jobs
    from app.interview import transcribe

    app = current_app._get_current_object()
    if request.method == "POST":
        if request.form.get("action") == "probe":
            # may this server run an estimation in a process of its own? (app/estimate.py)
            failed = estimate.start_probe(app)
            if failed:
                flash(de_en("Der Prüfprozess ließ sich nicht starten: {e}", "The test process could not be started: {e}",
                            e=failed), "error")
        return redirect(url_for("admin.background") + "#prozess")
    jobs_on = app.config.get("TRANSCRIBE_JOBS") and app.config.get("TRANSCRIBE_URL")
    return render_template("admin/background.html", bg=work.overview(transcribe), compute_status=compute.status(app),
                           probe=estimate.probe_state(app), estimate_on=bool(app.config.get("ESTIMATE_PROCESS")),
                           transcribe_status=transcribe_jobs.status()[0] if jobs_on else None,
                           transcribe_model=transcribe_jobs.model_label(transcribe_jobs.default_model(app.config)))
