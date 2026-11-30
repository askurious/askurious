"""Diary studies, one module per part (architecture review 2026-11-29, E4).

Each part keeps its own blueprint, so addresses and endpoint names are those from before the package:

  base    the diary study itself: modules, schedule, persons, and the helpers the parts share; no pages
  pages   the researchers' pages (blueprint "diary"): creating a study, the tab "Zeitplan", persons, codes
  access  revocable grants for the app's WebView
  ai      the AI assistant of a diary study (blueprint "diary_ai")
  api     the API for the Android app and the participant pages around it (blueprint "diary_api")
  model   the hypotheses of a diary study tested with a multilevel model
  scales  the scales of a diary study measured in two levels

Other code imports a part under its former name (`from app.diary import base as diary`,
`from app.diary import api as diary_api`). This file imports nothing, so loading one part does not load the others.
"""
