"""Administration, one module per part (architecture review 2026-11-29, E4).

  base   what the pages of Administration need (no pages)
  pages  the pages of Administration (blueprint "admin", site admins only): researchers, AI usage, themes and more
  stats  the dashboard of Administration > Befragungen: surveys and participations of the whole platform
  people, survey_list, org_list  what the lists of Forschende, Befragungen and Organisationen read from the database
  background  the tab "Hintergrundarbeiten": what runs in the background right now (app/background.py)

Other code imports a part under its former name (`from app.admin import base as admin`,
`from app.admin import stats as admin_stats`). A new group of admin pages gets a module of its own here and adds its
pages to the blueprint of `pages`. This file imports nothing, so loading one part does not load the other.
"""
