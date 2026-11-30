"""Panels, one module per part (architecture review 2026-11-29, E4). Two fields share the name:

Persons who come from a panel provider:

  entry   entry and exit via external systems: declared URL parameters and redirects per outcome

Models over the waves of a panel study, on the results page:

  models  the models over the waves: which ones a survey can have, their input and their results
  tables  their parameter tables (latent growth curve, invariance over time, cross-lagged panel models)
  power   the power of the hypotheses "Wirkung über die Zeit" by simulation
  docx    the models as tables for a manuscript
  job     the models as an estimation of their own

Other code imports a part under its former name (`from app.panel import entry as panel`,
`from app.panel import models as panel_models`). This file imports nothing, so loading one part does not load the
others.
"""
