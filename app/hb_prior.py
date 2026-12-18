"""The prior on the spread between persons of an HB estimation, chosen per question on the results page
(item.config["hb_prior"], PRIOR_KEY), for MaxDiff, CBC, ACBC and paired comparisons. Formerly part of
app/maxdiff_hb.py (design pattern review 2026-12-18, E4).
"""
from app import hb

PRIOR_KEY = "hb_prior"  # item.config: "iw" (fixed) or "hw" (hierarchical); absent for the default (a setting of the
#                         results page, simulator.RESULT_KEYS: no part of the questionnaire, its design or the other models)
# The default since 2026-11-24 (Ralf): the wide prior, so that a first estimate matches what the usual HB programs give
# by default. Before it was the fixed one ("iw"): its results carry no "prior" in their settings and go stale for a
# question that keeps the default (a new key), so they are estimated anew under the wide prior.
DEFAULT_PRIOR = "wide"
PRIOR_TYPES = ("maxdiff", "conjoint", "acbc", "paired")  # HB by app/hb.py with the choice of the prior (not the CVA)


def prior_of(item):
    """The prior on Sigma chosen for the question: "iw", "hw" or "wide" (DEFAULT_PRIOR)."""
    chosen = (item.config or {}).get(PRIOR_KEY)
    return chosen if chosen in hb.PRIORS else DEFAULT_PRIOR


def choose_prior(item, value):
    """Store the prior chosen on the results page (one of hb.PRIORS; anything else changes nothing): True if it
    changed."""
    if value not in hb.PRIORS or value == prior_of(item):
        return False
    config = {k: v for k, v in (item.config or {}).items() if k != PRIOR_KEY}
    item.config = config if value == DEFAULT_PRIOR else {**config, PRIOR_KEY: value}
    return True


def with_prior(cfg, item):
    """The HB settings cfg with the question's prior: "prior" for "hw" and "wide"; none for the fixed prior, as in
    every result estimated with it before the option, whose settings and key thus stay what they were. Other
    settings (the latent classes, {"lc": True}) are left alone."""
    if "burn" not in cfg:
        return cfg
    cfg = {k: v for k, v in cfg.items() if k != "prior"}
    chosen = prior_of(item)
    return cfg if chosen == "iw" else {**cfg, "prior": chosen}


def prior_args(cfg, groups):
    """The keyword arguments of hb.estimate for the prior in the settings cfg: none for the default."""
    if cfg.get("prior") == "hw":
        return {"prior": "hw", "prior_groups": groups}
    return {"prior": "wide"} if cfg.get("prior") == "wide" else {}


def prior_text(cfg, lang):
    """The part of the codebook line on the prior of the settings cfg (none there: the fixed prior)."""
    chosen = (cfg or {}).get("prior")
    if chosen == "hw":
        return (", hierarchical prior on the spread (Huang & Wand, 2013)" if lang == "en"
                else ", hierarchische Priori der Streuung (Huang & Wand, 2013)")
    if chosen == "wide":
        return (", wide prior on the spread (scale = degrees of freedom × prior covariance; Rossi et al., 2005)"
                if lang == "en" else
                ", weite Priori der Streuung (Skala = Freiheitsgrade × Priori-Kovarianz; Rossi et al., 2005)")
    return (", fixed prior on the spread (its expectation the prior covariance)" if lang == "en"
            else ", feste Priori der Streuung (Erwartungswert = Priori-Kovarianz)")
