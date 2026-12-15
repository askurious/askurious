"""Structural equation models of a survey (for everyone since 2026-10-11; concept strukturgleichungsmodelle-konzept.md,
Ralf 2026-10-06: all as recommended, PLS from the start): the model comes from the study plan, the numbers from
app/sem/base.py, the results page shows them in the block "Strukturgleichungsmodell" (surveys/_sem.html).

The model (E3): every hypothesis of the plan with the method "Strukturgleichungsmodell" is a path from what explains to
what is explained; a hypothesis of the kind "Vermittlung" is two paths over its mediator plus the direct path, and its
indirect effect. Since the drawing in the study plan (modell-zeichnen-konzept.md, F4, Ralf 2026-10-11) a hypothesis
of the kind "Einfluss" is a path and one of the kind "Zusammenhang" a covariance without a direction (between
residuals where one of the two is explained in the model); before that "Zusammenhang" was a path too. A hypothesis
of the kind "Moderation" (stage 2, F2) says that w changes the strength of the path x -> y: with a construct or a
number as w an interaction term x × w joins the model beside x -> y and w -> y (product indicators, double mean
centred matched pairs: Marsh et al., 2004; Lin et al., 2010; PLS in two stages), judged by its path; with two groups
as w (covariance-based) the model without w is estimated in both groups with equal loadings and the path x -> y
compared (Wald test of the difference). Festlegungen: x and w of an interaction are not explained by other paths,
an instrument with subscales cannot moderate or be moderated yet. What a hypothesis names enters as
  a construct       a Likert matrix or semantic differential with at least two scored statements, measured as
                    metric (app/scales.groups): its statements are the indicators. An instrument with subscales
                    enters with one construct per subscale; a hypothesis that names it gets one path per subscale.
  an observed one   a single question with numbers (metric or ordinal), or two groups coded 0/1 (a choice with two
                    options, a randomisation with two conditions: the first one 0).
Without such hypotheses the block shows the measurement model of all scales (confirmatory factor analysis, E1),
every construct correlated with every other: from two constructs, or one with at least three statements.

Data: the export rows of the results page (the data pool without what quality assurance marks), unweighted like
alpha and omega, complete cases over all columns of the model (E5). Festlegungen von Askurious (E7): estimated from
MIN_N complete cases; covariance-based also with at least PER_PARAMETER cases per free parameter, PLS with ten
times the largest number of paths pointing at one construct (Hair et al., 2022); below SMALL_N a hint. A statement
with fewer than MIN_POINTS answer points: a hint that ML treats it as continuous (Rhemtulla et al., 2012, E4).
Verdicts (as app/hypotheses.py): a direct path two-sided at .05 with the direction of the hypothesis; an indirect
effect by joint significance (MacKinnon et al., 2002): its p is the larger p of its two paths, with the direction of
the product (audit 2026-10-06, SEM-1, Ralf's decision 2); the bootstrap interval (Preacher & Hayes, 2008) is
reported beside it. Both p enter Holm's correction (hypotheses.with_holm). PLS paths only with the bootstrap. A model
that is not admissible (Heywood case, constructs correlated beyond 1, not identified) gives no verdict."""
import hashlib
import json
import math
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from typing import Any

from app import efa  # noqa: F401 - the exploratory factor analysis of the scales, sem_model.efa in templates
from app.lang import de_en, english
from app.sem import base as sem
from app.sem import means as sem_means
from app.sem import ordinal as sem_ordinal

Info = dict[str, Any]  # how a variable of the plan enters the model (variable())
Result = dict[str, Any]
Spec = dict[str, Any]
Pair = tuple[str, str]
Rows = list[list[Any]]  # the complete cases, one list of numbers per case
Table = Sequence[Mapping[str, Any]]  # the export rows of the results page

MIN_N = 100
SMALL_N = 200
PER_PARAMETER = 5
PLS_TIMES = 10
MIN_POINTS = 5
BOOT_DRAWS = 2000
BOOT_DRAWS_FINAL = 10000  # the final version for a report (Hair et al., 2022; Streukens & Leroi-Werelds, 2016)
METHODS = {"cb": "kovarianzbasiert (Maximum Likelihood)", "pls": "varianzbasiert (PLS)"}
METHODS_EN = {"cb": "covariance-based (maximum likelihood)", "pls": "variance-based (PLS)"}


def methods() -> Any:
    return METHODS_EN if english() else METHODS


DIRECTED = ("mediation", "effect", "moderation")  # kinds that only the model tests (study_plan.SEM_KINDS)
TIMES = "×"  # the name of an interaction term: "x×w", of a product indicator "a×b"
SINGLE = "°"  # the column of a single question that enters as a construct with a fixed reliability: "alter°"


def wanted(h: Any) -> bool:
    """Does this hypothesis of the plan belong to the model?"""
    return bool(h) and h.get("kind") not in ("open", "descriptive") and (h.get("analysis") == "sem" or h.get("kind") in DIRECTED)


def in_use(survey: Any) -> bool:
    from app import study_plan

    return survey is not None and bool(survey.study_plan) and any(
        wanted(h) for h in study_plan.plan_of(survey)["hypotheses"])


def method_of(survey: Any) -> str:
    from app import study_plan

    return study_plan.plan_of(survey).get("sem_method") or "cb"


def _short(text: str, limit: int = 60) -> str:
    text = " ".join((text or "").split())
    return (text[:limit - 2].rstrip() + " …") if len(text) > limit else text


def _question(item: Any) -> str:
    from app.items.base import plain

    return _short(plain(item.text("question", item.survey.default_language) or ""))


def _statement_labels(item: Any) -> dict[str, str]:
    labels = {}
    for code, label in item.kind.export_columns(item):
        labels[code] = _short(label.split(" [")[0], 70)
    return labels


def variable(survey: Any, code: str) -> Info:
    """How a variable of the plan enters the model: {"code", "label", "kind": "latent" | "observed", "parts":
    [(node name, label, [(column, statement text, answer points)])] (latent), "coding": None | (code of 0, code
    of 1), "groups" and "dummies" [(node, label, value)] (more than two groups: one 0/1 column per group against the
    first, stage 3)}; or {"code", "error": key} when it cannot."""
    from app import scales, study_plan
    from app.items.base import plain

    def many(values: Sequence[str], shown: Mapping[str, str], condition: bool) -> Info:
        """More than two groups (modell-zeichnen-konzept.md, F7 b): dummies against the first group."""
        names = [plain(shown.get(v, v)) for v in values]
        return {"code": code, "label": label, "kind": "observed", "groups": list(values), "group_labels": names,
                "dummies": [(f"{code}:{v}", f"{code} · {n}", v) for v, n in zip(values[1:], names[1:], strict=True)],
                "coded": de_en("Gruppen gegen „{a}“", "groups against “{a}”", a=names[0]),
                **({"condition": True} if condition else {"item": thing})}

    thing = study_plan.element_of(survey, code)
    if thing is None:
        return {"code": code, "error": "missing"}
    if isinstance(thing, dict):  # a randomisation: its conditions
        children = thing.get("children") or []
        if len(children) < 2 or (thing.get("k") or 1) != 1:
            return {"code": code, "error": "groups"}
        from app import flow

        names = [flow.child_label(survey, c) for c in children]  # as the export row names the condition shown
        label = thing.get("name") or code
        if len(names) > 2:
            return many(names, {}, True)
        return {"code": code, "label": label, "kind": "observed", "coding": tuple(names), "condition": True,
                "coded": de_en("0 = „{a}“, 1 = „{b}“", "0 = “{a}”, 1 = “{b}”", a=names[0], b=names[1])}
    from app import flow

    if thing.block_id in flow.loop_blocks(survey):  # one answer per pass, no column of its own (audit 2026-10-12, SEM-1)
        return {"code": code, "error": "loop"}
    groups = scales.groups(thing)
    if groups:
        labels = _statement_labels(thing)
        parts, single = [], []
        for sub, codes in groups:
            name = f"{code}:{sub}" if sub else code
            title = f"{code} · {sub}" if sub else code
            if len(codes) < 2:  # a subscale of one statement is no construct (audit 2026-10-12, SEM-8)
                single.append(title)
                continue
            parts.append((name, title, [(c, labels.get(c, c), _points(thing, c)) for c in codes]))
        out = {"code": code, "label": _question(thing), "kind": "latent", "parts": parts, "item": thing}
        if single:  # a hypothesis cannot name it; the measurement model keeps its other subscales (measurement())
            out.update(error="single", single=single)
        return out
    level = study_plan._level(thing)
    label = _question(thing)
    if level in ("metric", "ordinal"):
        # no total across distinct constructs, as hypotheses._values (a Likert matrix with subscales has the two
        # statements that make it a scale there)
        if (thing.type == "likert" or thing.type == "semantic" and level == "metric") and len(scales.subscale_groups(thing)) > 1:
            return {"code": code, "error": "subscales"}
        return {"code": code, "label": label, "kind": "observed", "coding": None, "item": thing}
    if level == "nominal":
        options = [o for o in (thing.config or {}).get("options") or [] if not o.get("missing")]
        shown = {}
        try:
            shown = {str(o["code"]): o["label"] for o in thing.kind.options(thing, thing.survey.default_language)}
        except (AttributeError, KeyError, TypeError):
            pass
        option_codes = tuple(str(o.get("code")) for o in options)
        if len(options) == 2:
            return {"code": code, "label": label, "kind": "observed", "coding": option_codes, "item": thing,
                    "coded": de_en("0 = „{a}“, 1 = „{b}“", "0 = “{a}”, 1 = “{b}”",
                                   a=plain(shown.get(option_codes[0], option_codes[0])),
                                   b=plain(shown.get(option_codes[1], option_codes[1])))}
        if len(options) > 2:
            return many(option_codes, shown, False)
        return {"code": code, "error": "groups"}
    return {"code": code, "error": "level"}


def _points(item: Any, code: str) -> int | None:
    from app import scales

    found = scales.item_range(item, code)
    if not found:
        return None
    lo, hi = found
    return int(round(hi - lo)) + 1


def _nodes(info: Info) -> list[str]:
    """The node names of a variable: one per subscale of a construct (or its factor of the second order), one per
    group but the first of a variable with more than two groups (dummies, stage 3), else the code of an observed
    one."""
    if info.get("higher"):  # the instrument as one factor over its subscales (SEM extensions 2026-10-17, point 8)
        return [info["higher"]]
    if info["kind"] == "latent":
        return [name for name, _, _ in info["parts"]]
    if info.get("dummies"):
        return [name for name, _, _ in info["dummies"]]
    return [info["code"]]


def build(survey: Any, every: bool = False) -> Result | None:
    """every: every hypothesis with a predictor and an outcome, not only those for the model (the dummy answers
    drawn from the plan, app/dummy_plan.py). The model of the survey: {"mode": "structural" | "measurement", "spec", "vars": {code: info}, "nodes":
    {node: (code, label)}, "hyps": {number: {"paths": [(a, b)], "indirect": [(x, m, y)], "errors": [...]}},
    "notes": [...]}, or None when there is nothing to estimate.

    Built by _Model in steps: each hypothesis into paths, covariances and moderations (_Model.hypothesis), the
    control variables, the relations without a direction that a path already links, then either the measurement
    model of every scale (when no hypothesis gives a path) or the structural model with its group models."""
    m = _Model(survey, every)
    for n, h in m.hyps:
        m.out_hyps[n] = m.hypothesis(n, h)
    m.add_controls()
    m.drop_clashes()
    if not m.paths and not m.cov and not m.groups:
        return m.measurement()
    m.prune()
    m.make_spec()
    return m.structural()


class _Model:
    """The model of a survey while build() puts it together."""

    # roles a variable with more than two groups cannot take (stage 3): what is explained, what mediates
    EXPLAINED: dict[Any, tuple[int, ...]] = {"mediation": (1, 2), "moderation": (2,), "correlation": ()}

    def __init__(self, survey: Any, every: bool) -> None:
        from app import study_plan

        self.survey = survey
        plan = study_plan.plan_of(survey)
        hyps = [(n, h) for n, h in enumerate(plan["hypotheses"], 1)
                if wanted(h) or (every and not study_plan.untested(h) and h.get("iv") and h.get("dv"))]
        # the moderations last: whether x and w are explained by a path is known only once the other paths are there
        self.hyps = ([p for p in hyps if p[1].get("kind") != "moderation"]
                     + [p for p in hyps if p[1].get("kind") == "moderation"])
        self.infos: dict[str, Info] = {}
        self.nodes: dict[str, tuple[str, str]] = {}
        self.out_hyps: dict[int, Result] = {}
        self.latent: dict[str, list[str]] = {}
        self.observed: list[str] = []
        self.paths: list[Pair] = []
        self.indirect: list[tuple[str, str, str]] = []
        self.cov: list[Pair] = []
        self.higher: dict[str, list[str]] = {}  # factors of the second order (point 8): {instrument: [its subscales]}
        self.second = set(plan["sem"]["second"])  # with PLS too: disjoint two-stage (higher-order constructs 2026-10-26)
        self.pls = method_of(survey) == "pls"
        # constructs of a higher order over several scales (PLS, E6): a hypothesis naming one of them names the whole
        self.hoc_of = {m: g for g in plan["sem"]["hoc"] for m in g["parts"]} if self.pls else {}
        self.products: dict[str, Any] = {}
        self.groups: dict[int, Any] = {}
        self.legs: dict[Any, dict[str, Any]] = {}
        self.by_groups = not self.pls  # two groups as moderator: compared in two groups (covariance-based)
        self.opts = study_plan.plan_of(survey)["sem"]
        self.controls: dict[str, str] = {}
        self.control_errors: list[Pair] = []

    def use(self, code: Any) -> Info:
        """The information on a variable, its nodes taken into the model on first use."""
        infos = self.infos
        if code in self.hoc_of and code not in infos:
            infos[code] = _hoc_info(self.survey, self.hoc_of[code], infos, self.latent, self.nodes, self.higher)
            return infos[code]
        if code not in infos:
            infos[code] = variable(self.survey, code) if code else {"code": "", "error": "missing"}
            if "error" not in infos[code]:
                self._take(code, infos[code])
        return infos[code]

    def _take(self, code: str, info: Info) -> None:
        if info["kind"] == "latent":
            for name, title, items in info["parts"]:
                self.latent[name] = [c for c, _, _ in items]
                self.nodes[name] = (code, title)
            if code in self.second and len(info["parts"]) >= 2:
                info["higher"] = code
                self.higher[code] = [name for name, _, _ in info["parts"]]
                self.nodes[code] = (code, code)
        elif info.get("dummies"):  # more than two groups: one 0/1 column per group but the first (stage 3)
            for name, title, _ in info["dummies"]:
                self.observed.append(name)
                self.nodes[name] = (code, title)
        else:
            self.observed.append(code)
            self.nodes[code] = (code, code)

    def link(self, a_nodes: Iterable[str], b_nodes: Iterable[str], into: list[Pair]) -> None:
        for a in a_nodes:
            for b in b_nodes:
                if (a, b) not in self.paths:
                    self.paths.append((a, b))
                into.append((a, b))

    # --- the hypotheses --------------------------------------------------------------------------------------------

    def hypothesis(self, n: int, h: Mapping[str, Any]) -> Result:
        """The entry of one hypothesis: its paths, indirect effects, covariances and errors."""
        entry: Result = {"paths": [], "indirect": [], "cov": [], "errors": [], "kind": h.get("kind")}
        kind = h.get("kind")
        codes = ([h.get("iv"), h.get("mv"), h.get("dv")] if kind == "mediation" else
                 [h.get("iv"), h.get("wv"), h.get("dv")] if kind == "moderation" else [h.get("iv"), h.get("dv")])
        found = [self.use(c) for c in codes]
        error = self._errors(h, codes, found)
        if error:
            entry["errors"] += error
        elif kind == "mediation":
            self._mediation(n, h, entry, found)
        elif kind == "moderation" and any(f.get("higher") for f in found):
            entry["errors"].append("higher_moderation")
        elif kind == "moderation":
            _moderation(n, entry, found, self.paths, self.latent, self.observed, self.nodes, self.products,
                        self.groups, self.link, self.by_groups, self.legs)
        elif kind == "correlation" and h.get("analysis") == "sem":  # without a direction (F4)
            self._correlation(entry, found)
        else:
            self.link(_nodes(found[0]), _nodes(found[1]), entry["paths"])
        return entry

    def _errors(self, h: Mapping[str, Any], codes: Sequence[Any], found: Sequence[Info]) -> list[Any]:
        """What keeps a hypothesis out of the model: its roles, its variables, a variable of groups in a role it
        cannot take."""
        # two parts of one construct of a higher order are one variable in the model
        if len(set((self.hoc_of[c]["id"] if c in self.hoc_of else c) for c in codes if c)) < len(codes) or not all(codes):
            return ["roles"]
        bad = [f for f in found if "error" in f]
        if bad:
            return [(f["code"], f["error"]) for f in bad]
        roles = self.EXPLAINED.get(h.get("kind"), (1,))
        return [(f["code"], "groups_role") for k, f in enumerate(found) if f.get("dummies") and k in roles]

    def _mediation(self, n: int, h: Mapping[str, Any], entry: Result, found: Sequence[Info]) -> None:
        x, m, y = (_nodes(f) for f in found)
        if len(x) == len(m) == len(y) == 1:  # its legs, for a moderated mediation (stage 3)
            self.legs[(h.get("iv"), h.get("mv"))] = {"stage": "a", "x": x[0], "m": m[0], "y": y[0], "number": n}
            self.legs[(h.get("mv"), h.get("dv"))] = {"stage": "b", "x": x[0], "m": m[0], "y": y[0], "number": n}
        self.link(x, m, entry["paths"])
        self.link(m, y, entry["paths"])
        self.link(x, y, [])  # the direct effect: in the model, reported beside the indirect one
        entry["direct"] = [(a, b) for a in x for b in y]
        for a in x:
            for b in m:
                for c in y:
                    self.indirect.append((a, b, c))
                    entry["indirect"].append((a, b, c))

    def _correlation(self, entry: Result, found: Sequence[Info]) -> None:
        for a in _nodes(found[0]):
            for b in _nodes(found[1]):
                if (a, b) not in self.cov and (b, a) not in self.cov:
                    self.cov.append((a, b))
                entry["cov"].append((a, b))

    def add_controls(self) -> None:
        """Control variables (SEM extensions 2026-10-17, point 6): a path onto every variable the hypotheses explain,
        without a hypothesis of their own and outside Holm's correction."""
        explained_nodes = list(dict.fromkeys(b for _, b in self.paths))
        for code in self.opts["controls"] if explained_nodes else ():
            info = self.use(code)
            if "error" in info:
                self.control_errors.append((code, info["error"]))
                continue
            mine = _nodes(info)
            if set(mine) & set(explained_nodes):  # explained in the model itself: no control
                self.control_errors.append((code, "control_explained"))
                continue
            for c in mine:
                self.controls[c] = code
                for b in explained_nodes:
                    if (c, b) not in self.paths and b not in self.products:
                        self.paths.append((c, b))

    def drop_clashes(self) -> None:
        """A relation without a direction between two that a path already links: the model cannot tell them apart."""
        clash = [(a, b) for a, b in self.cov if (a, b) in self.paths or (b, a) in self.paths]
        if not clash:
            return
        self.cov = [pair for pair in self.cov if pair not in clash]
        for entry in self.out_hyps.values():
            if any(pair in clash for pair in entry["cov"]):
                entry["errors"].append("both")
                entry["cov"] = []

    # --- the measurement model -----------------------------------------------------------------------------------------

    def measurement(self) -> Result | None:
        """No hypothesis gives a path: the measurement model of every scale of the survey, or None."""
        self.latent, self.observed, self.nodes = {}, [], {}
        skipped = []
        for block in self.survey.blocks:
            for item in block.items:
                skipped += self._scale_of(item)
        latent = self.latent
        # one construct is identified from three statements; two-statement ones need a partner
        if not latent or (len(latent) == 1 and len(next(iter(latent.values()))) < 3):
            return None
        self._drop_statements()
        spec: Spec = {"latent": latent, "observed": self.observed, "paths": self.paths,
                "indirect": list(dict.fromkeys(self.indirect))}
        modmed = [e["modmed"] for e in self.out_hyps.values() if e.get("modmed")]
        if modmed:
            spec["modmed"] = modmed
        redundancy, global_vars = self._formative(spec)
        try:
            spec = sem.check(spec)
        except sem.SemError as e:
            return {"mode": "measurement", "error": e.reason, "hyps": self.out_hyps, "vars": self.infos,
                    "nodes": self.nodes, "skipped": skipped}
        return {"mode": "measurement", "spec": spec, "vars": self.infos, "nodes": self.nodes, "names": self.nodes,
                "hyps": self.out_hyps, "skipped": skipped, "redundancy": redundancy, "global_vars": global_vars}

    def _scale_of(self, item: Any) -> list[Any]:
        """A scale of the survey into the measurement model; the subscales of one statement it leaves out."""
        info = variable(self.survey, item.code) if item.kind.result_kind == "scale" else None
        skipped = []
        if info and info.get("error") == "single":  # the subscales of one statement stay out, with a note
            skipped += info.pop("single")
            info.pop("error")
        if info and info.get("kind") == "latent" and info["parts"]:
            self.infos[item.code] = info
            for name, title, items in info["parts"]:
                self.latent[name] = [c for c, _, _ in items]
                self.nodes[name] = (item.code, title)
        return skipped

    def _drop_statements(self) -> None:
        """Statements left out with a reason (model versions 2026-10-26, E8); a construct keeps at least two."""
        for lv, items in self.latent.items():
            kept = [i for i in items if i not in self.opts["dropped"]]
            if len(kept) >= 2 and len(kept) < len(items):
                self.latent[lv] = kept

    def _formative(self, spec: Spec) -> tuple[list[Result], dict[str, Info]]:
        """PLS: the scales whose statements form the construct (mode B, point 9) and the constructs of a higher order
        formed by their parts (reflective-formative type, E7); (redundancy entries, global variables)."""
        if not self.pls:
            return [], {}
        infos, latent, higher = self.infos, self.latent, self.higher
        formative = [n for code in self.opts["formative"] if (infos.get(code) or {}).get("kind") == "latent"
                     for n in _own_nodes(self.survey, code, infos) if n in latent]
        formative += [h for h in self.opts["higher_formative"] if h in higher]
        if not formative:
            return [], {}
        spec["formative"] = formative
        return _redundancy_entries(self.survey, self.opts, infos, latent, formative, higher)

    # --- the structural model ------------------------------------------------------------------------------------------

    def prune(self) -> None:
        """Constructs only a failed hypothesis named stay out."""
        self.used = used = {a for p in self.paths + self.cov for a in p}
        groups = self.groups
        grouped = {v for g in groups.values() for v in g["x"] + g["y"]}
        self.higher = {h: parts for h, parts in self.higher.items() if h in used or h in grouped}
        lowers = {p for parts in self.higher.values() for p in parts}
        self.latent = {k: v for k, v in self.latent.items() if k in used or k in grouped or k in lowers}
        self.observed = [o for o in self.observed if o in used or o in grouped
                         or any(o == g["w"] or o in g["w_nodes"] for g in groups.values())]
        self.nodes = {k: v for k, v in self.nodes.items() if k in self.latent or k in self.observed or k in self.higher}

    def make_spec(self) -> None:
        self._drop_statements()
        spec: Spec = {"latent": self.latent, "observed": self.observed, "paths": self.paths,
                "indirect": list(dict.fromkeys(self.indirect))}
        if self.higher:
            spec["higher"] = self.higher
        if self.cov:
            spec["cov"] = self.cov
        if self.products:
            spec["products"] = self.products
        modmed = [e["modmed"] for e in self.out_hyps.values() if e.get("modmed")]
        if modmed:
            spec["modmed"] = modmed
        if not self.pls and self.opts["ordinal"] and not self.products:
            spec["ordinal"] = True  # ordered categories with WLSMV (point 3); complete cases, so no FIML beside it
        elif not self.pls and self.opts["missing"] == "fiml" and not self.products:
            spec["missing"] = "fiml"  # cases with gaps by full information ML (point 2); interactions need complete cases
        self.redundancy, self.global_vars = self._formative(spec)
        self.spec = spec

    def _single(self) -> dict[str, float]:
        """Single statements with a known reliability (not with PLS, which has no measurement error to take out)."""
        if self.pls:
            return {}
        in_products = {v for part in self.products.values() for v in (part["x"], part["w"])}
        single = {}
        for code, rel in self.opts["single"].items():
            info = self.infos.get(code) or {}
            if (info.get("kind") == "observed" and not info.get("coding") and not info.get("dummies")
                    and code in self.observed and code not in in_products):
                single[code] = rel
        return single

    def structural(self) -> Result:
        """The main model, without what only the moderations by two groups name (they have models of their own), and
        the models of the groups."""
        spec, used, higher, single = self.spec, self.used, self.higher, self._single()
        used_lowers = {p for h, parts in higher.items() if h in used for p in parts}
        main = {**spec, "latent": {k: v for k, v in self.latent.items() if k in used or k in used_lowers},
                "observed": [o for o in self.observed if o in used],
                **({"higher": {h: parts for h, parts in higher.items() if h in used}} if higher else {})}
        try:
            main = sem.check(_single_items(main, single))
            group_models = {n: {**g, "spec": sem.check(_single_items(_group_spec(spec, g), single))}
                            for n, g in self.groups.items()}
        except sem.SemError as e:
            return {"mode": "structural", "error": e.reason, "hyps": self.out_hyps, "vars": self.infos,
                    "nodes": self.nodes}
        shown = set(main["latent"]) | set(main["observed"]) | set(main.get("higher") or {})
        # "nodes": what the diagram of the main model draws; "names": every variable, for the moderations by groups
        out: Result = {"mode": "structural", "spec": main, "vars": self.infos,
               "nodes": {k: v for k, v in self.nodes.items() if k in shown},
               "names": self.nodes, "hyps": self.out_hyps, "controls": self.controls,
               "control_errors": self.control_errors}
        if group_models:
            out["groups"] = group_models
        out["redundancy"] = [e for e in self.redundancy if e["lv"] in (main.get("formative") or ())]
        out["global_vars"] = self.global_vars
        return out


def _own_nodes(survey: Any, code: str, infos: Mapping[str, Info]) -> list[str]:
    """The node names of the scale `code` itself, also when it is a part of a construct of a higher order."""
    info = infos.get(code) or {}
    if info.get("higher") or "members" in info:
        info = (info.get("members") or {}).get(code) or variable(survey, code)
    if info.get("kind") != "latent":
        return []
    return [name for name, _, _ in info["parts"]]


def _hoc_info(survey: Any, group: Mapping[str, Any], infos: dict[str, Info], latent: dict[str, list[str]],
              nodes: dict[str, tuple[str, str]], higher: dict[str, list[str]]) -> Info:
    """One construct of a higher order over several scales of the plan (higher-order constructs 2026-10-26, E6):
    an info like that of an instrument with subscales, whose parts are the subscales of all its scales; "members"
    keeps each scale's own info for the data matrix."""
    key = group["id"]
    if key in infos:
        return infos[key]
    members = {m: variable(survey, m) for m in group["parts"]}
    bad = [(m, i) for m, i in members.items() if "error" in i or i.get("kind") != "latent"]
    if bad:
        info = {"code": bad[0][0], "error": bad[0][1].get("error") or "hoc_part"}
        infos[key] = info
        return info
    parts = [p for i in members.values() for p in i["parts"]]
    info = {"code": key, "label": group["name"], "kind": "latent", "parts": parts, "higher": key, "members": members}
    for m, i in members.items():
        for name, title, items in i["parts"]:
            latent[name] = [c for c, _, _ in items]
            nodes[name] = (m, title)
    higher[key] = [name for name, _, _ in parts]
    nodes[key] = (key, group["name"])
    infos[key] = info
    return info


def global_measure(info: Info | None) -> tuple[str, list[str]] | None:
    """How a variable can be the global measure of a formative construct (redundancy analysis): (node, [columns])
    of a single question with numbers or of a scale of one part with at least two statements; None otherwise."""
    if not info or "error" in info:
        return None
    if info.get("kind") == "observed":
        if info.get("coding") or info.get("dummies") or info.get("condition") or info.get("groups"):
            return None
        return info["code"], [info["code"]]
    if info.get("kind") == "latent" and len(info.get("parts") or []) == 1:
        name, _, items = info["parts"][0]
        if len(items) >= 2:
            return name, [c for c, _, _ in items]
    return None


def _redundancy_entries(survey: Any, opts: Mapping[str, Any], infos: Mapping[str, Info], latent: Mapping[str, list[str]],
                        formative: Container[str], higher: Mapping[str, list[str]] | None = None
                        ) -> tuple[list[Result], dict[str, Info]]:
    """The redundancy analyses the plan names (formative check 2026-10-26, E1): [{"lv", "code", "global", "node",
    "glob_items"}] and the variables of the global measures ({code: info}, for the data matrix)."""
    entries, found = [], {}
    higher = higher or {}
    chosen = opts.get("global") or {}
    for code in opts["formative"]:
        g = chosen.get(code)
        info = infos.get(code) or {}
        if not g or g == code or g in opts["formative"] or info.get("kind") != "latent":
            continue
        ginfo = variable(survey, g) if (infos.get(g) or {}).get("higher") else (infos.get(g) or variable(survey, g))
        measure = global_measure(ginfo)
        if measure is None:
            continue
        found[g] = ginfo
        for n in _own_nodes(survey, code, infos):
            if n in formative and n in latent:
                entries.append({"lv": n, "code": code, "global": g, "node": measure[0], "glob_items": measure[1]})
    # a formative construct of a higher order (trace 2026-10-26): the same two stages as in the main model
    for key in opts.get("higher_formative") or ():
        g = chosen.get(key)
        if not g or key not in higher or key not in formative:
            continue
        ginfo = variable(survey, g) if (infos.get(g) or {}).get("higher") else (infos.get(g) or variable(survey, g))
        measure = global_measure(ginfo)
        if measure is None or any(c in [i for l in higher[key] for i in latent.get(l, ())] for c in measure[1]):
            continue
        found[g] = ginfo
        entries.append({"lv": key, "code": key, "global": g, "node": measure[0], "glob_items": measure[1],
                        "parts": list(higher[key])})
    return entries, found


def global_candidates(survey: Any, code: str) -> list[tuple[str, str]]:
    """[(variable name, label)] of what can be the global measure of the formative scale `code`: single questions
    with numbers and reflective scales of one part (Cheah et al., 2018: a single global question is enough)."""
    from app import study_plan

    out = []
    formative = set(study_plan.plan_of(survey)["sem"]["formative"])
    for c, label in study_plan.measures(survey):
        if c == code or c in formative:
            continue
        if global_measure(variable(survey, c)) is not None:
            out.append((c, label))
    return out


def scale_candidates(survey: Any) -> list[tuple[str, str]]:
    """[(variable name, label)] of the scales in the model of the plan: what can be formative with PLS (point 9)."""
    model = build(survey) if survey is not None and survey.id else None
    if not model or model.get("mode") != "structural":
        return []
    return [(code, f"{code} · {(_scale_label(survey, code, info))}") for code, info in model["vars"].items()
            if "error" not in info and info.get("kind") == "latent" and not str(code).startswith(HOC_PREFIX)]


HOC_PREFIX = "hoc"  # the id of a construct of a higher order over several scales: hoc1, hoc2, ...


def _scale_label(survey: Any, code: str, info: Info) -> str:
    if info.get("members"):
        info = info["members"].get(code) or info
    return info.get("label") or code


def hoc_candidates(survey: Any) -> list[tuple[str, str]]:
    """[(variable name, label)] of the scales of the plan that can be parts of a construct of a higher order (PLS):
    every scale with numbers, whether a hypothesis names it or not."""
    from app import study_plan

    out = []
    for code, label in study_plan.measures(survey):
        info = variable(survey, code)
        if "error" not in info and info.get("kind") == "latent":
            out.append((code, label))
    return out


INVARIANCE_MAX_GROUPS = 10  # a variable with more groups is no grouping for the test of invariance


def invariance_candidates(survey: Any) -> list[tuple[str, str]]:
    """[(key, label)] of what can split the measurement model into groups (point 4): the language of the survey when
    it has several, randomisations and choice questions with two to INVARIANCE_MAX_GROUPS answers."""
    from app import study_plan

    out = []
    if len(survey.languages or []) > 1:
        out.append((study_plan.LANG_GROUPS, de_en("Sprache der Befragung", "Language of the survey")))
    for code, label in study_plan.measures(survey):
        info = variable(survey, code)
        if "error" in info or info.get("kind") != "observed":
            continue
        groups = info.get("groups") or list(info.get("coding") or ())
        if 2 <= len(groups) <= INVARIANCE_MAX_GROUPS:
            out.append((code, label))
    return out


def _invariance(survey: Any, model: Result | None, table: Table) -> Result | None:
    """The test of measurement invariance over the groups the plan names (SEM extensions 2026-10-17, point 4): the
    reflective constructs of the model (all scales without hypotheses), correlated, in each group with at least
    GROUP_MIN complete cases; covariance-based whatever the method of the model. {"by", "labels", "n", "levels",
    "highest", "constructs", "dropped"} or {"error"} or None when the plan names no grouping."""
    found = _invariance_input(survey, model, table)
    return invariance_numbers(found) if found and "input" in found else found


def _invariance_input(survey: Any, model: Result | None, table: Table) -> Result | None:
    """The part of _invariance that reads the survey: what is shown beside the levels, and under "input" the rows of
    each group with the columns and the model (numbers only, for invariance_numbers in the job "sem_fit")."""
    from app import study_plan

    key = study_plan.plan_of(survey)["sem"]["invariance"]
    if not key or not model or model.get("error"):
        return None
    spec = model["spec"]
    gone = set(spec.get("products") or {}) | set(spec.get("single") or {}) | set(spec.get("formative") or ())
    latent = {lv: items for lv, items in spec["latent"].items() if lv not in gone}
    if not latent:
        return {"error": "constructs"}
    mspec = {"latent": latent}
    if key == study_plan.LANG_GROUPS:
        labels = list(survey.languages or [])
        groups = [labels.index(r.get("lang")) if r.get("lang") in labels else None for r in table]
        by = de_en("Sprache der Befragung", "language of the survey")
        from app.surveys import LANGUAGE_NAMES

        labels = [LANGUAGE_NAMES.get(code, code) for code in labels]
    else:
        info = variable(survey, key)
        if "error" in info:
            return {"error": "groups"}
        labels = _group_labels(survey, info, key)
        groups = _group_index(survey, info, table)
        by = key
    rows, cols, _, kept = matrix(survey, model, table, spec=mspec, with_ids=True, positions=True)
    by_group: dict[int, Rows] = {}
    for row, k in zip(rows, kept, strict=True):
        g = groups[k]
        if g is not None:
            by_group.setdefault(g, []).append(row)
    used = sorted(g for g, members in by_group.items() if len(members) >= GROUP_MIN)
    dropped = [(labels[g], len(by_group[g])) for g in sorted(by_group) if g not in used]
    out = {"by": by, "labels": [labels[g] for g in used], "n": [len(by_group[g]) for g in used], "dropped": dropped,
           "constructs": [(model["nodes"].get(lv, (lv, lv))[1]) for lv in latent]}
    if len(used) < 2:
        out["error"] = "few_groups"
        return out
    out["input"] = {"groups": [by_group[g] for g in used], "cols": cols, "latent": latent,
                    "names": {lv: list(model["nodes"].get(lv, (lv, lv))) for lv in latent}}
    return out


def invariance_numbers(found: Result) -> Result:
    """The levels of measurement invariance from _invariance_input's "input" (numbers only)."""
    from app.sem.bootstrap import _plain
    inp = found.pop("input")
    out = dict(found)
    mspec = {"latent": inp["latent"]}
    try:
        res = sem_means.invariance(inp["groups"], inp["cols"], mspec)
    except (sem.SemError, ValueError, ArithmeticError):
        out["error"] = "estimate"
        return out
    out["levels"] = _plain(res["levels"])
    out["highest"] = res["highest"]
    names = inp["names"]
    scalar = next((r["fit"] for r in res["levels"] if r["level"] == "scalar"), None)
    out["means"] = [{"label": names.get(lv, (lv, lv))[1], "rows": [{"group": out["labels"][g + 1], **m}
                                                                   for g, m in enumerate(found_lv)]}
                    for lv, found_lv in ((scalar or {}).get("latent_means") or {}).items()]
    return out


def alternative_spec(survey: Any, model: Result, spec: Spec) -> tuple[Spec, list[str]] | None:
    """The competing model of the plan (point 11): the model without the paths of the hypotheses and the direct effects
    of the mediations it names; (spec, [labels of what is left out]) or None."""
    from app import study_plan

    plan = study_plan.plan_of(survey)
    keys = plan["sem"]["alternative"]
    if not keys:
        return None
    numbers = {h.get("id"): n for n, h in enumerate(plan["hypotheses"], 1)}
    drop, labels = set(), []
    for key in keys:
        n = numbers.get(key[2:])
        entry = (model.get("hyps") or {}).get(n) or {}
        found = [tuple(p) for p in (entry.get("paths") if key[0] == "h" else entry.get("direct")) or []]
        if found:
            drop |= set(found)
            labels.append(de_en("H{n}", "H{n}", n=n) if key[0] == "h" else de_en("direkter Effekt in H{n}", "direct effect in H{n}", n=n))
    if not drop:
        return None
    paths = [p for p in spec["paths"] if tuple(p) not in drop]
    alt = {**spec, "paths": paths,
           "indirect": [t for t in spec["indirect"] if (t[0], t[1]) in paths and (t[1], t[2]) in paths]}
    alt.pop("modmed", None)
    return sem.check(alt), labels


def _compare(survey: Any, model: Result, spec: Spec, rows: Rows, cols: list[str], res: Result, method: str,
             wts: Sequence[float] | None) -> Result | None:
    """The main model against the competing one (point 11), covariance-based: both fits, the scaled difference test
    (Satorra & Bentler, 2001; FIML: with the Yuan-Bentler factors) and the differences of AIC and BIC (competing
    minus main: positive speaks for the main model). None without a competing model."""
    found = alternative_spec(survey, model, spec)
    return None if found is None else compare_numbers(found[0], found[1], spec, rows, cols, res, method, wts)


def compare_numbers(alt_spec: Spec, labels: list[str], spec: Spec, rows: Rows, cols: list[str], res: Result,
                    method: str, wts: Sequence[float] | None) -> Result:
    """_compare with the competing model given (numbers only)."""
    from app.sem.bootstrap import _plain
    if method == "pls":
        return {"labels": labels, "error": "pls"}
    if spec.get("ordinal"):
        return {"labels": labels, "error": "ordinal"}
    if spec.get("missing") == "fiml":
        alt = sem_means.fit_fiml(rows, cols, alt_spec)
    else:
        alt = sem.fit_ml(rows, cols, alt_spec, robust=True, weights=wts)
    if not alt.get("converged"):
        return {"labels": labels, "error": "converge"}
    n = res["n"]
    diff = sem_means.scaled_difference(alt, res)
    dq = res["q"] - alt["q"]
    d_chi2 = alt["chi2"] - res["chi2"]
    return {"labels": labels, "main": _plain({k: res.get(k) for k in ("chi2", "df", "cfi", "rmsea", "srmr")}),
            "alt": _plain({k: alt.get(k) for k in ("chi2", "df", "cfi", "rmsea", "srmr")}),
            "diff": _plain(diff), "d_aic": d_chi2 - 2 * dq, "d_bic": d_chi2 - dq * math.log(n),
            "admissible": bool(alt.get("admissible"))}


def subscale_candidates(survey: Any) -> list[tuple[str, str]]:
    """[(variable name, label)] of the instruments with subscales in the model of the plan: what can be one factor of
    the second order (point 8)."""
    model = build(survey) if survey is not None and survey.id else None
    if not model or model.get("mode") != "structural":
        return []
    return [(code, f"{code} · {info.get('label') or code}") for code, info in model["vars"].items()
            if "error" not in info and info.get("kind") == "latent" and len(info.get("parts") or []) >= 2]


def alternative_candidates(survey: Any) -> list[tuple[str, str]]:
    """[(key, label)] of what a competing model can leave out (point 11): the paths of each hypothesis of the model
    and the direct effect of each mediation."""
    from app import study_plan

    model = build(survey) if survey is not None and survey.id else None
    if not model or model.get("mode") != "structural":
        return []
    out = []
    for n, h in enumerate(study_plan.plan_of(survey)["hypotheses"], 1):
        entry = (model.get("hyps") or {}).get(n) or {}
        if entry.get("paths") and not entry.get("errors"):
            out.append((f"h:{h.get('id')}", de_en("H{n} (ihre Pfade auf 0)", "H{n} (its paths at 0)", n=n)))
        if entry.get("direct") and not entry.get("errors"):
            out.append((f"d:{h.get('id')}", de_en("direkter Effekt in H{n} (vollständige Vermittlung)",
                                                    "direct effect in H{n} (full mediation)", n=n)))
    return out


def single_candidates(survey: Any) -> list[tuple[str, str]]:
    """[(variable name, label)] of the single questions with numbers in the model of the plan: what can enter as a
    construct with a fixed reliability (point 7)."""
    model = build(survey) if survey is not None and survey.id else None
    if not model or model.get("mode") != "structural":
        return []
    return [(code, f"{code} · {info.get('label') or code}") for code, info in model["vars"].items()
            if "error" not in info and info.get("kind") == "observed" and not info.get("coding")
            and not info.get("dummies") and not info.get("condition")]


def _single_items(spec: Spec, single: Mapping[str, float]) -> Spec:
    """The model with each single question of `single` ({name: reliability}) as a construct of one indicator (the
    column name°) whose error variance is fixed at 1 - reliability (SEM extensions 2026-10-17, point 7)."""
    found = {code: rel for code, rel in single.items() if code in spec["observed"]}
    if not found:
        return spec
    return {**spec, "latent": {**spec["latent"], **{code: [code + SINGLE] for code in found}},
            "observed": [o for o in spec["observed"] if o not in found],
            "single": {**(spec.get("single") or {}), **found}}


def _moderation(n: int, entry: Result, found: Sequence[Info], paths: list[Pair], latent: dict[str, list[str]],
                observed: list[str], nodes: dict[str, tuple[str, str]], products: dict[str, Any], groups: dict[int, Any],
                link: Callable[[Iterable[str], Iterable[str], list[Pair]], None], by_groups: bool,
                legs: Mapping[Any, Mapping[str, Any]]) -> None:
    """One hypothesis "Moderation": w changes the path x -> y (see the module text). Fills entry and the model. A
    construct with subscales, or a variable with more than two groups, takes part with each of its nodes (stage 3);
    a path that is a leg of a mediation makes a moderated mediation (legs: {(x, y): {"stage", "x", "m", "y"}})."""
    x_info, w_info, y_info = found
    xs, ws, ys = _nodes(x_info), _nodes(w_info), _nodes(y_info)
    leg = legs.get((x_info["code"], y_info["code"]))
    if by_groups and (w_info.get("coding") or w_info.get("dummies")) and not leg:
        # groups: the same model in each, the paths x -> y compared; in the model of all, x -> y over all groups
        entry["groups"] = {"w": w_info["code"], "w_nodes": ws, "x": xs, "y": ys}
        link(xs, ys, [])
        groups[n] = entry["groups"]
        return
    entry["moderations"] = []
    for x in xs:
        for w in ws:
            # one term per pair of variables: w × x moderating another path is the same product (else singular)
            name = next((k for k, v in products.items() if {v["x"], v["w"]} == {x, w}), f"{x}{TIMES}{w}")
            if name in products:
                link([x], ys, [])
                link([w], ys, [])
                link([name], ys, entry["paths"])
                for y in ys:
                    entry["moderations"].append({"x": x, "w": w, "y": y, "xw": name})
                continue
            xi, wi = latent.get(x), latent.get(w)
            if xi and wi:  # matched pairs in the order of the statements (Marsh et al., 2004)
                # strict=False: pairs up to the shorter list of statements, the rest of the longer one stays out
                pairs, kind = list(zip(xi, wi, strict=False)), "ll"
            elif xi:
                pairs, kind = [(a, w) for a in xi], "lo"
            elif wi:
                pairs, kind = [(x, b) for b in wi], "lo"
            else:
                pairs, kind = [(x, w)], "oo"
            if kind == "oo":
                if name not in observed:
                    observed.append(name)
            else:
                latent[name] = [f"{a}{TIMES}{b}" for a, b in pairs]
            products[name] = {"x": x, "w": w, "kind": kind, "pairs": [list(p) for p in pairs]}
            nodes[name] = (nodes[x][0], f"{nodes[x][1]} {TIMES} {nodes[w][1]}")
            link([x], ys, [])
            link([w], ys, [])
            link([name], ys, entry["paths"])
            for y in ys:
                entry["moderations"].append({"x": x, "w": w, "y": y, "xw": name})
    if len(entry["moderations"]) == 1:
        entry["moderation"] = entry["moderations"][0]
        if leg:  # moderated mediation (Hayes, 2015): the index a3·b (first stage) or a·b3 (second stage)
            mod = entry["moderation"]
            entry["modmed"] = (leg["stage"], leg["x"], leg["m"], leg["y"], mod["xw"])
            entry["mediation"] = leg["number"]


def _group_spec(spec: Spec, g: Mapping[str, Any]) -> Spec:
    """The model of a moderation by groups: the model without the moderator w (and what only it names), with the
    paths x -> y."""
    gone = set(g["w_nodes"]) | {g["w"]}
    # an interaction term with w (w also moderating a leg of a mediation, or as x of another moderation) goes too,
    # with its paths: its product columns are not built without w (audit 2026-10-12, SEM-2)
    gone |= {k for k, v in (spec.get("products") or {}).items() if gone & {v["x"], v["w"]}}
    paths = [p for p in spec["paths"] if not gone & set(p)]
    for x in g["x"]:
        for y in g["y"]:
            if (x, y) not in paths:
                paths.append((x, y))
    cov = [c for c in spec.get("cov", ()) if not gone & set(c)]
    used = {a for p in paths + [tuple(c) for c in cov] for a in p}
    products = {k: v for k, v in (spec.get("products") or {}).items() if not gone & {v["x"], v["w"]} and k in used}
    out = {"latent": {k: v for k, v in spec["latent"].items() if k in used},
           "observed": [o for o in spec["observed"] if o in used and o not in gone], "paths": paths,
           "indirect": [t for t in spec["indirect"] if not gone & set(t) and (t[0], t[1]) in paths and (t[1], t[2]) in paths]}
    if cov:
        out["cov"] = cov
    if products:
        out["products"] = products
    return sem.check(out)


def _observed_values(survey: Any, info: Info, table: Table) -> list[float | None]:
    from app import hypotheses

    if info.get("coding"):
        zero, one = info["coding"]
        if "item" not in info:  # a randomisation: the condition by its name
            vals = [r.get(info["code"]) for r in table]
            return [0.0 if str(v) == zero else 1.0 if str(v) == one else None for v in vals]
        codes = hypotheses._codes(survey, info["code"], table)
        return [0.0 if c == zero else 1.0 if c == one else None for c in codes]
    values, _ = hypotheses._values(survey, info["code"], table)
    if values is None:  # variable() keeps such a question out; never a crash here
        return [None] * len(table)
    return [v if isinstance(v, float) else None for v in values]


def _group_index(survey: Any, info: Info, table: Table) -> list[int | None]:
    """The group of each row of a variable with groups (0, 1, ...), None where it is missing."""
    from app import hypotheses

    values = info.get("groups") or list(info.get("coding") or ())
    if info.get("condition"):  # a randomisation: the condition by its name
        found = [r.get(info["code"]) for r in table]
    else:
        found = hypotheses._codes(survey, info["code"], table)
    return [values.index(str(v)) if v is not None and str(v) in values else None for v in found]


def matrix(survey: Any, model: Result, table: Table, spec: Spec | None = None, extra: Sequence[str] = (),
           with_ids: bool = False, positions: bool = False, complete: bool = True) -> tuple[Any, ...]:
    """(rows of complete cases as lists, the columns, number of rows in the table). spec: another model than the
    main one (a moderation by groups); extra: variables appended to each row (their group index, 0, 1, ...). The
    columns of an interaction term are the products of the indicators of x and w, each centred over the complete
    cases, the product centred again (double mean centring, Lin et al., 2010); a variable with more than two groups
    gives one 0/1 column per group but the first (stage 3)."""
    from app import scales

    spec = spec or model["spec"]
    cols = sem.columns(spec)
    products = {f"{a}{TIMES}{b}": (a, b) for part in (spec.get("products") or {}).values() for a, b in part["pairs"]}
    want = [c for c in cols if c not in products] + [c for c in extra if c not in cols]
    found = {}
    every = []
    for code, info in model["vars"].items():  # a construct of a higher order over several scales: each scale
        every += list(info["members"].items()) if info.get("members") else [(code, info)]
    for code, info in every:
        if "error" in info:
            continue
        if info["kind"] == "latent":
            if all(c in found for _, _, items in info["parts"] for c, _, _ in items if c in want):
                continue  # a scale met twice (as itself and as a part)
            item = info["item"]
            codes = [c for _, _, items in info["parts"] for c, _, _ in items if c in want]
            if not codes:
                continue
            hidden = scales._missing(item, codes)
            rows = [scales.values(item, codes, r, hidden=hidden) for r in table]
            for k, c in enumerate(codes):
                found[c] = [row[k] for row in rows]
            continue
        if code in extra:
            found[code] = [float(g) if g is not None else None for g in _group_index(survey, info, table)]
        if info.get("dummies"):
            index = None
            for k, (node, _, _) in enumerate(info["dummies"], 1):
                if node in want:
                    index = index if index is not None else _group_index(survey, info, table)
                    found[node] = [None if g is None else 1.0 if g == k else 0.0 for g in index]
        elif code in want and code not in found:
            found[code] = _observed_values(survey, info, table)
        if code + SINGLE in want:  # a single question as a construct: its own values (point 7)
            found[code + SINGLE] = found.get(code) or _observed_values(survey, info, table)
    data, kept = [], []
    for k in range(len(table)):
        row = [found[c][k] for c in want]
        # complete cases; for FIML (point 2) every case with at least one value, gaps as None
        if all(v is not None for v in row) if complete else any(v is not None for v in row):
            data.append(row)
            kept.append(k)
    at = {c: k for k, c in enumerate(want)}
    if products and data:
        import numpy as np

        x = np.asarray(data, dtype=float)
        centred = x - x.mean(axis=0)
        made = {}
        for name, (a, b) in products.items():
            v = centred[:, at[a]] * centred[:, at[b]]
            made[name] = (v - v.mean()).tolist()
        data = [[made[c][k] if c in products else row[at[c]] for c in cols] + [row[at[c]] for c in extra]
                for k, row in enumerate(data)]
    elif extra:
        data = [[row[at[c]] for c in cols] + [row[at[c]] for c in extra] for row in data]
    if with_ids:  # the id of each kept row, as the data export names the participation (positions: their index)
        return data, cols, len(table), (kept if positions else [table[k].get("resp_id") for k in kept])
    return data, cols, len(table)


HIGH_R = 0.9  # predictors of one target correlated at least this much are marked in the diagnosis


def diagnosis(rows: Rows, cols: Sequence[str], spec: Spec, names: Mapping[str, Any]) -> Result:
    """What helps when the estimate has no solution or collapsed (Ralf, 2026-10-07): the highest correlations between
    the predictors of each target (scores: the mean of a construct's statements), α and the number of statements of
    each construct. {"pairs": [(a, b, r)] highest first, "scales": [(name, k, alpha)]}."""
    import numpy as np

    if not rows:
        return {"pairs": [], "scales": []}
    x = np.asarray(rows, dtype=float)
    index = {c: k for k, c in enumerate(cols)}
    score = {}
    for v, items in (spec.get("latent") or {}).items():
        idx = [index[i] for i in items if i in index]
        if idx:
            score[v] = x[:, idx].mean(axis=1)
    for v in spec.get("observed") or []:
        if v in index:
            score[v] = x[:, index[v]]
    label = (lambda v: (names.get(v) or (v, v))[1])
    seen, pairs = set(), []
    for target in {b for _, b in spec.get("paths") or []}:
        preds = [a for a, b in spec["paths"] if b == target and a in score]
        for i, a in enumerate(preds):
            for b in preds[i + 1:]:
                key = tuple(sorted((a, b)))
                if key in seen:
                    continue
                seen.add(key)
                sa, sb = score[a], score[b]
                if np.std(sa) == 0 or np.std(sb) == 0:
                    continue
                pairs.append((label(a), label(b), float(np.corrcoef(sa, sb)[0, 1])))
    pairs.sort(key=lambda p: -abs(p[2]))
    scales = []
    for v, items in (spec.get("latent") or {}).items():
        idx = [index[i] for i in items if i in index]
        k = len(idx)
        alpha = None
        if k >= 2:
            sub = x[:, idx]
            total = sub.sum(axis=1).var(ddof=1)
            alpha = float(k / (k - 1) * (1 - sub.var(axis=0, ddof=1).sum() / total)) if total > 0 else None
        scales.append((label(v), k, alpha))
    return {"pairs": pairs[:5], "scales": scales}


def data_key(rows: Rows, cols: Sequence[str], spec: Spec, method: str, weights: Sequence[float] | None = None,
             extra: Any = None) -> str:
    """What a bootstrap result belongs to: the data, the model and the method, and the version of the bootstrap
    (2: estimated in units of the SD, inadmissible draws counted; audit 2026-10-06, SEM-2 and SEM-7; 3: with the
    intervals of HTMT and of formative weights, SEM extensions 2026-10-17). extra: with formative constructs the
    data of their redundancy models (formative check 2026-10-26: their bootstrap carries loadings and redundancy
    paths too, so an older one counts as none)."""
    body = json.dumps([rows, cols, spec, method, 3] + ([weights] if weights else [])
                      + (["formative-4", extra] if extra is not None else []), sort_keys=True, default=list)
    return hashlib.sha256(body.encode()).hexdigest()[:24]


def free_parameters(spec: Spec) -> int:
    cols = sem.columns(spec)
    return len(cols) * (len(cols) + 1) // 2 - sem.model_df(spec)


def estimate(survey: Any, table: Table, method: str | None = None, weighted: bool = False) -> Result | None:
    """The model of the survey estimated on the export rows `table` (the results page's pool): a dict for the page
    and the hypotheses, None when the survey has no model. weighted: with the weights of the survey (app/weights.py)
    when the page shows weighted results (SEM extensions 2026-10-17, point 5): covariance-based ML only, on the
    participations that have a weight. Here in one go; the results page runs numbers() as the job "sem_fit"
    (app/sem/fit_job.py; Ralf 2026-10-17, thread "Rechenknecht")."""
    out, job = prepare(survey, table, method, weighted)
    return out if job is None or out is None else finish(out, numbers(job))


def prepare(survey: Any, table: Table, method: str | None = None, weighted: bool = False
            ) -> tuple[Result | None, Result | None]:
    """The part of estimate() that reads the survey: (out, job). out: what the page shows besides the numbers (final
    when job is None: no model, an error of the plan, too few cases). job: what numbers() estimates, plain numbers
    and the model without participation numbers (the ids of the construct scores stay in out)."""
    model = build(survey)
    if model is None:
        return None, None
    method = method or method_of(survey)
    from app import study_plan

    out = {"mode": model["mode"], "method": method, "hyps": model["hyps"], "nodes": model["nodes"],
           "names": model.get("names") or model["nodes"], "notes": [], "error": model.get("error"),
           # the drawing of the study plan: the diagram keeps its arrangement (modell-zeichnen-konzept.md, F5)
           "layout": study_plan.plan_of(survey)["layout"]["nodes"],
           # subscales of one statement the measurement model leaves out (audit 2026-10-12, SEM-8)
           "skipped": model.get("skipped") or [],
           # control variables and single questions with a fixed reliability (SEM extensions 2026-10-17, 6 and 7)
           "controls": model.get("controls") or {}, "control_errors": model.get("control_errors") or [],
           "single": dict((model.get("spec") or {}).get("single") or {})}
    out["labels"] = {code: info.get("label") or code for code, info in
                     {**(model.get("global_vars") or {}), **model["vars"]}.items() if "error" not in info}
    out["coded"] = {code: info["coded"] for code, info in model["vars"].items() if info.get("coded")}
    # randomisations: drawn as "Zuteilung: …" with a dashed frame, not as a question (Ralf, 2026-10-07)
    out["conditions"] = [code for code, info in model["vars"].items() if info.get("condition")]
    out["statements"] = {c: text for info in model["vars"].values() if info.get("kind") == "latent"
                         for _, _, items in info["parts"] for c, text, _ in items}
    if out["error"]:
        return out, None
    spec = model["spec"]
    out["spec"] = spec
    fiml = spec.get("missing") == "fiml" and method != "pls"
    rows, cols, n_all, ids = matrix(survey, model, table, with_ids=True, complete=not fiml)
    n = len(rows)
    if fiml:
        out["missing"] = "fiml"
        out["n_complete"] = sum(1 for r in rows if all(v is not None for v in r))
    wts = None
    if weighted and method != "pls" and not fiml and not spec.get("ordinal"):
        from app import weights as weights_mod

        found = weights_mod.compute(survey, table)
        if found:
            pairs = [(r, found["weights"].get(i)) for r, i in zip(rows, ids, strict=True)]
            pairs = [(r, w) for r, w in pairs if w]
            rows, wts = [r for r, _ in pairs], [w for _, w in pairs]
            ids = [i for i in ids if found["weights"].get(i)]
            n = len(rows)
            out["weighted"] = True
            out["n_eff"] = weights_mod.n_eff(wts)
    elif weighted:
        out["unweighted"] = True  # PLS, FIML and WLSMV: unweighted, the page says so
    out.update(n=n, n_all=n_all)
    groups = {number: _group_input(survey, model, table, g) for number, g in (model.get("groups") or {}).items()}
    points = [p for info in model["vars"].values() if info.get("kind") == "latent"
              for _, _, items in info["parts"] for c, _, p in items if c in cols and p is not None]
    out["few_points"] = method == "cb" and any(p < MIN_POINTS for p in points)
    q = free_parameters(spec)
    arrows = max([sum(1 for _, b in spec["paths"] if b == v) for v in model["nodes"]] or [0])
    need = max(MIN_N, PER_PARAMETER * q) if method == "cb" else max(MIN_N, PLS_TIMES * arrows)
    out["need"] = need
    if n < need:
        if groups:  # moderations by two groups: a model in both groups each (F2), small as the data are
            out["group_fits"] = {number: _group_back(_group_numbers(g)) for number, g in groups.items()}
        out["error"] = "few"
        return out, None
    out["small"] = n < SMALL_N
    try:
        alternative: Any = alternative_spec(survey, model, spec)
    except Exception:  # numpy's LinAlgError and the like: only the comparison's part of the page says so
        alternative = "error"
    try:
        invariance = _invariance_input(survey, model, table)
    except Exception:
        invariance = {"error": "estimate"}
    out["_ids"] = ids  # the participations of the construct scores: they stay here, the job gets numbers only
    out["_binary"] = _binary(survey, model, spec, rows, cols)
    red = _redundancy_input(survey, model, table) if method == "pls" else []
    out["boot_key"] = data_key(rows, cols, spec, method, wts,
                               extra=[[e["lv"], e["global"], e["rows"]] for e in red] if spec.get("formative") else None)
    out["_red"] = red  # for the bootstrap of the redundancy paths; kept on the server like _rows
    out["cols"] = cols
    out["_rows"] = rows  # for the bootstrap; kept on the server with the results, never shown
    out["_weights"] = wts
    job = {"rows": rows, "cols": cols, "spec": spec, "method": method, "weights": wts, "fiml": fiml,
           "mode": model["mode"], "nodes": model["nodes"], "groups": groups,
           "alternative": alternative if alternative is None or alternative == "error" else list(alternative),
           "invariance": invariance, "redundancy": red}
    return out, job


def _redundancy_input(survey: Any, model: Result, table: Table) -> list[Result]:
    """The complete cases of each redundancy model (its own: a gap in the global measure does not take a case out of
    the main model): [{"lv", "global", "spec", "rows", "cols"}], numbers only."""
    out: list[Result] = []
    if not model.get("redundancy"):
        return out
    both = {**model, "vars": {**model["vars"], **(model.get("global_vars") or {})}}
    for e in model["redundancy"]:
        parts = {l: model["spec"]["latent"][l] for l in e["parts"]} if e.get("parts") else None
        rspec = sem.redundancy_spec(e["lv"], [] if parts else model["spec"]["latent"][e["lv"]], e["node"],
                                    e["glob_items"], parts=parts)
        rows, cols, _ = matrix(survey, both, table, spec=rspec)
        out.append({"lv": e["lv"], "global": e["global"], "rows": rows, "cols": cols,
                    "spec": {**rspec, "paths": [list(p) for p in rspec["paths"]]}})
    return out


REDUNDANCY_MIN = 0.70  # convergent validity: path from 0.70, R² from 0.50 (Chin, 1998; Hair et al., 2022)


def redundancy_numbers(entry: Mapping[str, Any]) -> Result:
    """The redundancy analysis of one job entry: {"lv", "global", "n", "path", "r2"} or with "error"."""
    out = {"lv": entry["lv"], "global": entry["global"], "n": len(entry["rows"])}
    if out["n"] < MIN_N:
        return {**out, "error": "few"}
    try:
        found = sem.redundancy(entry["rows"], entry["cols"], _respec(entry["spec"]))
    except Exception:  # SemError, numpy's LinAlgError and the like: only this row says so
        return {**out, "error": "estimate"}
    if not found["converged"]:
        return {**out, "error": "converge"}
    return {**out, "path": found["path"], "r2": found["r2"]}


def _respec(spec: Mapping[str, Any]) -> Spec:
    """A model back from JSON: its pairs and triples as tuples again (sem.py compares them with tuples)."""
    spec = dict(spec)
    for k in ("paths", "indirect", "cov", "modmed"):
        if k in spec:
            spec[k] = [tuple(p) for p in spec[k]]
    return spec


def numbers(job: Mapping[str, Any], progress: Callable[[float], None] | None = None) -> Result:
    """The estimates of prepare()'s job: numbers only, no survey and no database (it runs in the estimation process
    or on the Rechenknecht too). {"error", "diag", "fit", "predict", "scores", "compare", "invariance", "group_fits",
    "ordinal"} as far as reached."""
    from app.sem.bootstrap import _plain
    spec, rows, cols, method, wts = _respec(job["spec"]), job["rows"], job["cols"], job["method"], job["weights"]
    nodes = job["nodes"]
    found: Result = {"group_fits": {}}
    steps = 4 + len(job["groups"] or {})
    done = [0]

    def step() -> None:
        done[0] += 1
        if progress:
            progress(min(1.0, done[0] / steps))

    for number, g in (job["groups"] or {}).items():
        found["group_fits"][number] = _group_numbers(g)
        step()
    try:
        if method == "pls":
            res = sem.fit_pls(rows, cols, spec)
        elif spec.get("ordinal"):
            if spec.get("single") or spec.get("formative") or not sem_ordinal.delta_ok(spec):
                return {**found, "error": "ordinal_model"}
            if not sem_ordinal.ordinal_columns(rows):
                return {**found, "error": "ordinal_metric"}
            res = sem_ordinal.fit_wlsmv(rows, cols, spec)
            found["ordinal"] = True
        elif job["fiml"]:
            res = sem_means.fit_fiml(rows, cols, spec)
        else:
            res = sem.fit_ml(rows, cols, spec, robust=True, weights=wts)
    except (sem.SemError, ValueError, ArithmeticError) as e:
        return {**found, "error": getattr(e, "reason", "estimate")}
    except Exception:  # numpy's LinAlgError and the like: no result, the page says so
        return {**found, "error": "estimate"}
    step()
    if not res.get("converged"):
        return {**found, "error": "converge", "diag": diagnosis(rows, cols, spec, nodes)}
    # a collapsed estimate (paths of 10^40, R² below 0, a negative χ²) is no result at all: no tables, no fit line,
    # only why (Ralf, 2026-10-07; mostly random or test data without relations, or two scales that are the same)
    if "extreme" in (res.get("problems") or []) or (res.get("chi2") is not None and res["chi2"] < -1e-6):
        return {**found, "error": "extreme", "diag": diagnosis(rows, cols, spec, nodes)}
    found["fit"] = _plain(res)
    if method == "pls" and job["mode"] == "structural":
        # the prediction of the indicators (PLSpredict, point 13) and the construct scores per participation (17)
        try:
            found["predict"] = _plain(sem.pls_predict(rows, cols, spec))
        except (sem.SemError, ValueError, ArithmeticError):
            found["predict"] = None
        try:
            scored = sem.fit_pls(rows, cols, spec, light=True, scores=True)
            names = [v for v in scored["scores"] if v not in (spec.get("products") or {})]
            found["scores"] = {"names": names,
                               "values": [[float(scored["scores"][v][k]) for v in names] for k in range(len(rows))]}
        except (sem.SemError, ValueError, ArithmeticError):
            found["scores"] = None
    if job.get("redundancy"):  # convergent validity of the formative constructs (formative check 2026-10-26)
        found["redundancy"] = [redundancy_numbers(e) for e in job["redundancy"]]
    step()
    try:  # the competing model planned in advance (point 11): its failure hits only its own part of the page
        alternative = job["alternative"]
        if alternative == "error":
            raise ValueError("alternative")
        found["compare"] = None if alternative is None else compare_numbers(
            _respec(alternative[0]), alternative[1], spec, rows, cols, res, method, wts)
    except Exception:  # numpy's LinAlgError and the like
        found["compare"] = {"error": "estimate"}
    step()
    invariance = job["invariance"]
    try:  # the test of measurement invariance (point 4): its failure hits only its own part of the page
        found["invariance"] = invariance_numbers(dict(invariance)) if invariance and "input" in invariance             else invariance
    except Exception:  # numpy's LinAlgError and the like
        found["invariance"] = {"error": "estimate"}
    step()
    return found


def finish(out: Result, found: Mapping[str, Any]) -> Result:
    """The page's model from prepare()'s out and numbers()' found (also after JSON: from the job)."""
    out = dict(out)
    ids, binary = out.pop("_ids", None), out.pop("_binary", None)
    if found.get("group_fits"):
        out["group_fits"] = {_group_key(k): _group_back(v) for k, v in found["group_fits"].items()}
    if found.get("ordinal"):
        out["ordinal"] = True
    if found.get("error"):
        for k in ("boot_key", "cols", "_rows", "_weights", "_red"):
            out.pop(k, None)
        out["error"] = found["error"]
        if "diag" in found:
            out["diag"] = {"pairs": [tuple(p) for p in found["diag"]["pairs"]],
                           "scales": [tuple(x) for x in found["diag"]["scales"]]}
        return out
    out["fit"] = found["fit"]
    out["binary"] = binary
    if "predict" in found:
        out["predict"] = found["predict"]
    if "scores" in found:
        out["scores"] = None if found["scores"] is None else {"ids": ids, **found["scores"]}
    out["compare"] = found.get("compare")
    out["invariance"] = found.get("invariance")
    out["redundancy"] = found.get("redundancy") or []
    return out


def _group_key(k: Any) -> Any:
    return int(k) if isinstance(k, str) and k.isascii() and k.lstrip("-").isdigit() else k


GROUP_MIN = 50  # complete cases each group of a moderation by two groups needs (Festlegung von Askurious: half of MIN_N)


def _group_labels(survey: Any, info: Info, code: str) -> list[str]:
    """The names of the groups of a variable with groups, as the plan shows them."""
    labels = list(info.get("group_labels") or info.get("coding") or ("0", "1"))
    if info.get("coding") and info.get("item") is not None:  # the answers' names
        from app import hypotheses

        shown = hypotheses._labels(survey, code)
        labels = [shown.get(v, v) for v in labels]
    return labels


def _binary(survey: Any, model: Result, spec: Spec, rows: Rows, cols: list[str]) -> dict[str, Any]:
    """{variable: {"mean", "labels"}} of the variables with two groups (coded 0/1) in an interaction term: the
    conditional effects are taken in each group, not at ±1 SD (Hayes, 2015; audit 2026-10-12, decision 8). mean: the
    share of 1 among the complete cases (the column is centred around it in the product)."""
    out = {}
    for part in (spec.get("products") or {}).values():
        for v in (part["x"], part["w"]):
            info = model["vars"].get(v) or {}
            if v in out or not info.get("coding") or v not in cols or not rows:
                continue
            k = cols.index(v)
            out[v] = {"mean": sum(r[k] for r in rows) / len(rows), "labels": _group_labels(survey, info, v)}
    return out


def _group_fit(survey: Any, model: Result, table: Table, g: Mapping[str, Any]) -> Result:
    """The model of a moderation by groups estimated in each group with equal loadings (sem.fit_ml_groups):
    {"n": [per group], "labels": [group names], "pairs": [(x, y)], "paths": {(x, y): [β per group]}, "diff": {(x,
    y): {"est", "se", "z", "p"}} (the second group minus the first, two groups), "joint": {(x, y): {"chi2", "df", "p"}}
    (the same path in every group), "admissible"} or {"error": key}."""
    return _group_back(_group_numbers(_group_input(survey, model, table, g)))


def _group_input(survey: Any, model: Result, table: Table, g: Mapping[str, Any]) -> Result:
    """The part of _group_fit that reads the survey: the rows of each group (numbers only) and the names."""
    spec = g["spec"]
    try:  # a failure here hits only this hypothesis, not the page (audit 2026-10-12, SEM-2)
        rows, cols, _ = matrix(survey, model, table, spec=spec, extra=[g["w"]])
    except Exception:
        return {"out": {"error": "estimate", "n": [], "labels": [], "x": g["x"], "y": g["y"], "w": g["w"], "pairs": []}}
    labels = _group_labels(survey, model["vars"].get(g["w"]) or {}, g["w"])
    xs = [[r[:-1] for r in rows if r[-1] == float(v)] for v in range(len(labels))]
    pairs = [[x, y] for x in g["x"] for y in g["y"]]
    return {"out": {"n": [len(x) for x in xs], "labels": labels, "x": g["x"], "y": g["y"], "w": g["w"],
                    "pairs": pairs}, "xs": xs, "cols": cols, "spec": spec}


def _group_numbers(g: Mapping[str, Any]) -> Result:
    """The estimate of one moderation by groups from _group_input (numbers only); its pairs as "x>y" keys (JSON)."""
    from app.sem.bootstrap import _plain
    out = dict(g["out"])
    if out.get("error"):
        return out
    if min(out["n"]) < GROUP_MIN:
        out["error"] = "few_groups"
        return out
    pairs = [tuple(p) for p in out["pairs"]]
    try:
        res = sem.fit_ml_groups(g["xs"], g["cols"], _respec(g["spec"]))
    except (sem.SemError, ValueError, ArithmeticError) as e:
        out["error"] = getattr(e, "reason", "estimate")
        return out
    except Exception:  # numpy's LinAlgError and the like
        out["error"] = "estimate"
        return out
    if not res.get("converged"):
        out["error"] = "converge"
        return out
    out["paths"] = {f"{x}>{y}": [float(grp["paths"][(x, y)]) for grp in res["groups"]] for x, y in pairs}
    out["diff"] = {f"{x}>{y}": _plain(res["diff"][(x, y)]) for x, y in pairs}
    out["joint"] = {f"{x}>{y}": _plain(res["joint"][(x, y)]) for x, y in pairs}
    out["admissible"] = bool(res["admissible"])
    out["fit"] = _plain({"chi2": res["chi2"], "df": res["df"], "p": res["p"]})
    return out


def _group_back(out: Mapping[str, Any]) -> Result:
    """_group_numbers' result as the page reads it: the pairs as tuples, the values per pair keyed by them."""
    out = dict(out)
    out["pairs"] = [tuple(p) for p in out.get("pairs") or []]
    for k in ("paths", "diff", "joint"):
        if k in out:
            out[k] = {tuple(key.split(">", 1)): v for key, v in out[k].items()}
    return out
