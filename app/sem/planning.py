"""Planning a structural equation model (concept E10, app/sem/model.py): the expected effects of the plan and the
sample size they need."""
import hashlib
import json
import os
import threading

from app import storage
from app.sem import base as sem

from app.sem.model import build, method_of


# --- planning (concept E10) -------------------------------------------------------------------------------------

def _planned(survey):
    """(spec, {(a, b): planned beta}, {number: entry}, the model) of the model the plan describes, None without one.
    The expected effect of a hypothesis is the standardised beta of its path(s); a mediation's value counts for both
    of its paths (the field says "β je Pfad", audit 2026-10-12, SEM-6); paths without a value are planned as 0."""
    from app import study_plan

    model = build(survey)
    if model is None or model.get("error") or model.get("mode") != "structural":
        return None
    betas = {}
    for n, h in enumerate(study_plan.plan_of(survey)["hypotheses"], 1):
        entry = model["hyps"].get(n)
        if entry and h.get("effect") is not None and not entry.get("groups"):
            for pair in entry.get("paths") or []:
                betas.setdefault(tuple(pair), float(h["effect"]))
    return model["spec"], betas, model["hyps"], model


def _number(survey, h):
    from app import study_plan

    return next((n for n, x in enumerate(study_plan.plan_of(survey)["hypotheses"], 1) if x.get("id") == h.get("id")), None)


def planned_n(survey, h, power=0.8, alpha=0.05):
    """The N the path(s) of hypothesis h need in the planned model (Satorra & Saris, 1985; for a mediation the joint
    significance of both paths, MacKinnon et al., 2002), with standardised loadings sem.PLAN_LOADING (Festlegung von
    Askurious). A moderation by groups in the model of the groups with the same loadings (audit 2026-10-12, decision
    9): the path x -> y spread evenly over Δβ around its planned value (two groups: −Δβ/2 and +Δβ/2), the groups of
    equal size, tested together with G − 1 df (sem.groups_n). None when there is no model or the betas are not
    possible together."""
    found = _planned(survey)
    if found is None:
        return None
    spec, betas, hyps, model = found
    number = _number(survey, h)
    entry = hyps.get(number) if number else None
    if entry and entry.get("groups"):
        g = (model.get("groups") or {}).get(number)
        if g is None or h.get("effect") is None:
            return None
        info = model["vars"].get(g["w"]) or {}
        k = max(2, len(info.get("groups") or info.get("coding") or ()))
        delta = float(h["effect"])
        pairs = [(x, y) for x in g["x"] for y in g["y"]]
        gspec = g["spec"]
        own = {p: b for p, b in betas.items() if p in gspec["paths"]}
        import numpy as np

        key = json.dumps(["groups", gspec, sorted(own.items()), pairs, k, delta, power, alpha], sort_keys=True, default=list)

        def compute():
            ns = []
            for pair in pairs:
                centre = own.get(pair, 0.0)
                values = [centre - delta / 2 + delta * i / (k - 1) for i in range(k)]
                try:
                    ns.append(sem.groups_n(gspec, own, pair, values, power, alpha))
                except (sem.SemError, ValueError, ArithmeticError, np.linalg.LinAlgError):
                    ns.append(None)
            return None if not ns or any(n is None for n in ns) else max(ns)

        return _cached(key, compute)
    if not entry or not entry.get("paths"):
        return None
    key = json.dumps([spec, sorted(betas.items()), entry["paths"], h.get("kind"), power, alpha], sort_keys=True, default=list)
    return _planned_n(key, spec, betas, entry["paths"], h.get("kind") == "mediation", power, alpha)


def moderation_groups(survey, h):
    """The number of groups when hypothesis h is a moderation by groups (the model compared in each group, not an
    interaction term), else 0. Read from the model (audit 2026-10-12, SEM-5): a moderator with groups on a leg of a
    mediation is an interaction term, and with PLS always."""
    if not h or h.get("kind") != "moderation" or not h.get("wv"):
        return 0
    found = _planned(survey)
    if found is None:
        return 0
    _, _, hyps, model = found
    number = _number(survey, h)
    if not number or not (hyps.get(number) or {}).get("groups"):
        return 0
    info = model["vars"].get(hyps[number]["groups"]["w"]) or {}
    return max(2, len(info.get("groups") or info.get("coding") or ()))


def moderation_by_groups(survey, h):
    """Is hypothesis h a moderation by groups (compared in the groups, not as an interaction term)?"""
    return moderation_groups(survey, h) > 0


_CACHE = {}
_CACHE_SIZE = 256
_CACHE_LOCK = threading.Lock()


def _cached(key, compute):
    """compute() kept under key in the bounded process cache. Returns the local value: another thread may clear the
    cache between storing and reading (code review 2026-10-15, L6); the computing itself runs outside the lock."""
    with _CACHE_LOCK:
        if key in _CACHE:
            return _CACHE[key]
    found = compute()
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.clear()
        _CACHE[key] = found
    return found


def _planned_n(key, spec, betas, paths, mediation, power, alpha):
    def compute():
        try:
            if mediation:
                return sem.path_n(spec, betas, [tuple(p) for p in paths], power, alpha) if len(paths) == 2 else None
            ns = [sem.path_n(spec, betas, [tuple(p)], power, alpha) for p in paths]
            return None if any(n is None for n in ns) else max(ns)
        except (sem.SemError, ValueError, ArithmeticError):
            return None

    return _cached(key, compute)


POWER_REPS = 500  # data sets of the simulation (SEM extensions 2026-10-17, point 16)


def _power_paths(survey, app=None):
    folder = storage.results(survey.uid, app=app)
    return os.path.join(folder, "sem_power.json"), os.path.join(folder, "sem_power.run.json")


def power_n(survey):
    """The N the simulation draws: the target of the plan, else the largest N of the power analyses, else None."""
    from app import study_plan

    target = study_plan.plan_of(survey)["sample"]["target"]
    if target:
        return int(target)
    found = study_plan.power_summary(survey)
    return int(found["n"]) if found and found.get("n") else None


def power_input(survey):
    """What the simulation needs (point 16): the planned model, its expected effects and the hypotheses it judges;
    None without a covariance-based model, an N or an expected effect."""
    from app import study_plan

    if method_of(survey) == "pls":
        return None
    found = _planned(survey)
    n = power_n(survey)
    if found is None or not n:
        return None
    spec, betas, hyps, model = found
    plan = study_plan.plan_of(survey)["hypotheses"]
    judged = []
    for number, entry in sorted(hyps.items()):
        h = plan[number - 1] if number - 1 < len(plan) else {}
        if entry.get("errors") or entry.get("groups") or h.get("effect") is None:
            continue
        if h.get("kind") == "mediation":
            pairs = [p for t in entry.get("indirect") or [] for p in ((t[0], t[1]), (t[1], t[2]))][:2]
        elif entry.get("moderations"):
            pairs = [(m["xw"], m["y"]) for m in entry["moderations"]]
        else:
            pairs = entry.get("paths") or []
        judged.append({"number": number, "kind": h.get("kind"), "paths": [list(p) for p in pairs],
                       "cov": [list(c) for c in entry.get("cov") or []][:1], "direction": h.get("direction") or ""})
    if not judged:
        return None
    body = {"spec": {k: (v if not isinstance(v, list) else [list(x) if isinstance(x, tuple) else x for x in v])
                     for k, v in spec.items()},
            "betas": [[a, b, v] for (a, b), v in sorted(betas.items())], "hyps": judged, "n": n, "reps": POWER_REPS,
            "seed": 1}
    body["key"] = hashlib.sha256(json.dumps(body, sort_keys=True, default=list).encode()).hexdigest()[:24]
    return body


def power_state(survey):
    """{"state": "none" | "running" | "error" | "done", "progress", "result": {"n", "reps", "failed", "power": {number:
    share}}} of the simulation that belongs to the plan as it is now; None when there is nothing to simulate."""
    from app import jobs, maxdiff_hb

    inp = power_input(survey)
    if inp is None:
        return None
    paths = _power_paths(survey)
    marker = jobs.read(paths)
    if marker and marker.get("key") == inp["key"]:
        if marker.get("state") == "running":
            marker = jobs.settle(paths, marker) or marker
        if marker.get("state") == "running":
            return {"state": "running", "progress": marker.get("progress") or 0.0, "n": inp["n"]}
        if marker.get("state") in ("error", "aborted"):
            return {"state": "error", "n": inp["n"]}
    stored = maxdiff_hb._read(paths[0])
    if stored and stored.get("key") == inp["key"] and stored.get("power"):
        return {"state": "done", "n": inp["n"], "result": {"n": stored["n"], "reps": stored["reps"],
                                                           "failed": stored["failed"],
                                                           "power": {int(k): v for k, v in stored["power"]}}}
    return {"state": "none", "n": inp["n"]}


def start_power(survey, background=True):
    """Start the simulation: "started", "running", "current" or "nothing"."""
    from flask import current_app

    from app import jobs

    inp = power_input(survey)
    if inp is None:
        return "nothing"
    state = power_state(survey)
    if state and state["state"] == "done":
        return "current"
    app = current_app._get_current_object()
    if not jobs.start(app, "sem_power", _power_paths(survey, app), inp, {}, background, name=f"sem-power-{survey.id}"):
        return "running"
    return "started"


def rmsea_plan(survey, power=0.8):
    """The test of the whole covariance-based model (MacCallum et al., 1996: close fit, RMSEA .05 against .08):
    {"df", "n"}; None for PLS or without a model."""
    if method_of(survey) == "pls":
        return None
    found = _planned(survey)
    if found is None:
        return None
    try:
        df = sem.model_df(found[0])
    except sem.SemError:
        return None
    if df <= 0:
        return {"df": df, "n": None}
    return {"df": df, "n": sem.rmsea_n(df, power)}
