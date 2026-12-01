"""The bootstrap of a structural equation model, computed in the estimation process (app/sem/model.py)."""
import os

from app import storage
from app.sem import base as sem

from app.sem.model import BOOT_DRAWS


# --- the bootstrap (estimation process) -------------------------------------------------------------------------

def _paths(survey, app=None):
    folder = storage.results(survey.uid, app=app)  # removed with the survey
    return os.path.join(folder, "sem.json"), os.path.join(folder, "sem.run.json")


def fit_paths(survey, app=None):
    """Result and marker of the job "sem_fit" (the estimate of the results page, app/sem/fit_job.py)."""

    folder = storage.results(survey.uid, app=app)  # removed with the survey
    return os.path.join(folder, "sem_fit.json"), os.path.join(folder, "sem_fit.run.json")


def fit_state(survey, key):
    """{"state": "none" | "running" | "error", "progress", "queued", "message"} of the job "sem_fit" for the
    fingerprint key; a run for another one (the weighted page, an older plan) counts as running, queued before it."""
    from app import jobs

    paths = fit_paths(survey)
    marker = jobs.read(paths)
    if marker and marker.get("state") == "running":
        marker = jobs.settle(paths, marker) or marker
    if not marker:
        return {"state": "none"}
    if marker.get("state") == "running":
        mine = marker.get("key") == key
        return {"state": "running", "progress": (marker.get("progress") or 0.0) if mine else 0.0,
                "queued": bool(marker.get("queued")) or not mine}
    if marker.get("key") == key and marker.get("state") in ("error", "aborted"):
        return {"state": "error", "message": marker.get("message", "")}
    return {"state": "none"}


BOOT_UNSURE = 0.05  # Festlegung von Askurious (audit 2026-10-06, SEM-7): from this share of draws without a solution or
# with an inadmissible one the page calls the interval unsure


def unsure(stored):
    """Do so many draws of a stored bootstrap fail or end inadmissible that its intervals are unsure?"""
    draws = stored.get("draws") or 0
    return bool(draws) and ((stored.get("failed") or 0) + (stored.get("inadmissible") or 0)) / draws >= BOOT_UNSURE


def boot_state(survey, result):
    """{"state": "none" | "running" | "error" | "done", "progress", "queued", "result": {"paths": {(a, b): {"ci",
    "se"}}, "indirect": {(x, m, y): ...}, "cov", "modmed", "draws", "failed"} | None} of the bootstrap that belongs to
    this estimate (its boot_key); a stored one of other data counts as none."""
    from app import jobs, maxdiff_hb

    if not result or not result.get("boot_key"):
        return None
    paths = _paths(survey)
    marker = jobs.read(paths)  # also on the Rechenknecht (C7: was not followed there)
    stored = maxdiff_hb._read(paths[0])
    if marker and marker.get("key") == result["boot_key"]:
        if marker.get("state") == "running":
            marker = jobs.settle(paths, marker) or marker
        if marker.get("state") == "running":
            return {"state": "running", "progress": marker.get("progress") or 0.0, "queued": bool(marker.get("queued"))}
        if marker.get("state") in ("error", "aborted"):
            return {"state": "error", "message": marker.get("message", "")}
    if stored and stored.get("key") == result["boot_key"]:
        return {"state": "done", "result": {
            "draws": stored["draws"], "failed": stored["failed"], "created": stored.get("created"),
            "inadmissible": stored.get("inadmissible"), "unsure": unsure(stored),
            "paths": {(a, b): {"ci": (lo, hi), "se": se} for a, b, lo, hi, se in stored["paths"] if lo is not None},
            "indirect": {(x, m, y): {"ci": (lo, hi), "se": se} for x, m, y, lo, hi, se in stored["indirect"]
                         if lo is not None},
            "cov": {(a, b): {"ci": (lo, hi), "se": se} for a, b, lo, hi, se in stored.get("cov") or [] if lo is not None},
            "modmed": {tuple(t): {"ci": (lo, hi), "se": se} for *t, lo, hi, se in stored.get("modmed") or []
                       if lo is not None},
            # formative weights (point 9) and HTMT with its one-sided 95 % bound (point 13)
            "weights": {(lv, i): {"ci": (lo, hi), "se": se} for lv, i, lo, hi, se in stored.get("weights") or []
                        if lo is not None},
            "htmt": {(a, b): {"ci": (lo, hi), "upper95": up} for a, b, lo, hi, up in stored.get("htmt") or []
                     if lo is not None},
            # loadings of formative statements and redundancy paths (formative check 2026-10-26)
            "loadings": {(lv, i): {"ci": (lo, hi), "se": se} for lv, i, lo, hi, se in stored.get("loadings") or []
                         if lo is not None},
            "redundancy": {lv: {"ci": (lo, hi), "se": se} for lv, lo, hi, se in stored.get("redundancy") or []
                           if lo is not None},
            # total effects (two-step check 2026-10-26)
            "total": {(a, b): {"ci": (lo, hi), "se": se} for a, b, lo, hi, se in stored.get("total") or []
                      if lo is not None}}}
    return {"state": "none"}


def start_bootstrap(survey, result, pool, background=True, draws=BOOT_DRAWS):
    """Start the bootstrap of the estimate: "started", "running", "current" or "nodata". draws: BOOT_DRAWS to look at,
    BOOT_DRAWS_FINAL for the final version (formative check 2026-10-26, E5); a stored one with fewer draws is
    replaced."""
    from flask import current_app

    from app import jobs

    if not result or not result.get("_rows") or not result.get("spec"):
        return "nodata"
    state = boot_state(survey, result)
    if state and state["state"] == "done" and (state["result"].get("draws") or 0) >= draws:
        return "current"
    spec = result["spec"]
    inp = {"key": result["boot_key"], "rows": result["_rows"], "cols": result["cols"], "method": result["method"],
           "draws": draws, "seed": 1,
           **({"redundancy": [{"lv": e["lv"], "spec": e["spec"], "rows": e["rows"], "cols": e["cols"]}
                              for e in result["_red"]]} if result.get("_red") else {}), **({"weights": result["_weights"]} if result.get("_weights") else {}),
           "spec": {"latent": spec["latent"], "observed": spec["observed"], "paths": [list(p) for p in spec["paths"]],
                    "indirect": [list(t) for t in spec["indirect"]], "cov": [list(p) for p in spec.get("cov", ())],
                    **({"products": spec["products"]} if spec.get("products") else {}),
                    **({"modmed": [list(t) for t in spec["modmed"]]} if spec.get("modmed") else {}),
                    **({"single": spec["single"]} if spec.get("single") else {}),
                    **({"formative": spec["formative"]} if spec.get("formative") else {}),
                    **({"missing": "fiml"} if spec.get("missing") == "fiml" else {}),
                    **({"ordinal": True} if spec.get("ordinal") else {}),
                    **({"higher": spec["higher"]} if spec.get("higher") else {})}}
    app = current_app._get_current_object()
    paths = _paths(survey, app)
    if not jobs.start(app, "sem", paths, inp, pool, background, name=f"sem-{survey.id}"):
        return "running"
    return "started"


def joint_test(result, pairs, boot=None):
    """The test of several paths of one hypothesis together (subscales, more than two groups, stage 3):
    covariance-based the joint Wald test (χ², df), PLS Bonferroni over the paths' bootstrap p (Festlegung von
    Askurious). {"p", "text"} or None."""
    from app.sem.verdicts import path_row
    fit = result.get("fit") or {}
    if result.get("method") == "pls":
        ps = [(path_row(result, a, b, boot) or {}).get("p") for a, b in pairs]
        if any(p is None for p in ps):
            return None
        p = min(1.0, min(ps) * len(ps))
        return {"p": p, "text": "Bonferroni"}
    found = sem.wald(fit, pairs)
    if found is None:
        return None
    chi2, df, p = found
    return {"p": p, "chi2": chi2, "df": df}


def modmed_index(result, entry, boot=None):
    """The index of moderated mediation of a moderation on a leg of a mediation (Hayes, 2015): the product of the
    standardised interaction path and the other leg, with the bootstrap's interval and p; the conditional indirect
    effects where w lies one SD below and above its mean, or in each group of a 0/1 moderator (simple_slopes). {"value",
    "ci", "p", "conditional": [(key, label, effect)]} or None."""
    from app.sem.verdicts import path_row, simple_slopes
    t = entry.get("modmed")
    if not t:
        return None
    stage, x, m, y, xw = t
    first = path_row(result, xw, m if stage == "a" else y, boot)
    other = path_row(result, m, y, boot) if stage == "a" else path_row(result, x, m, boot)
    leg = path_row(result, x, m, boot) if stage == "a" else path_row(result, m, y, boot)
    if not first or not other or not leg:
        return None
    out = {"value": first["std"] * other["std"], "ci": None, "p": None, "stage": stage}
    found = (boot or {}).get("modmed", {}).get(tuple(t))
    if found:
        out["ci"] = found["ci"]
        out["p"] = sem._normal_p(out["value"] / found["se"]) if found.get("se") else None
    # the conditional indirect effects: the slope of the moderated path where w is set, times the other path
    slopes = simple_slopes(result, entry["moderation"], boot)
    if slopes:
        out["conditional"] = [(key, label, v * other["std"]) for key, label, v in slopes]
    return out


def _plain(res):
    """The estimate with plain floats (numpy scalars out), tuple keys kept (the store pickles)."""
    def conv(v):
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return type(v)(conv(x) for x in v)
        if hasattr(v, "item"):
            return v.item()
        return v

    return conv(res)
