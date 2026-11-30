"""Structural equation models, one module per part (architecture review 2026-11-29, E4).

  base       the mathematics: PLS and covariance-based estimation, numpy and plain Python, no database, no Flask
  means      covariance-based models with a mean structure (groups, measurement invariance)
  ordinal    statements as ordered categories (WLSMV)
  table      covariance-based models written as a parameter table (panel waves, growth curves)
  twolevel   two-level models for diary studies
  model      the models of a survey: from the study plan to the numbers of the results page
  versions   versions of the model of a survey
  docx       the model of the results page as tables for a manuscript
  job        the bootstrap as an estimation of its own
  fit_job    the estimate of the results page's model as an estimation of its own
  power_job  the power of the hypotheses of a planned model by simulation

Other code imports a part under its former name (`from app.sem import base as sem`,
`from app.sem import model as sem_model`). The parts of the mathematics (`base`, `means`, `ordinal`, `table`,
`twolevel`) stay in the computing core (tests/platform/test_layers.py). This file imports nothing, so loading one
part does not load the others.
"""
