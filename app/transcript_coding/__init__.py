"""Interviews kodieren, one module per part (architecture review 2026-11-29, E4).

All parts add their pages to the one blueprint ("transcript_coding") of `pages`, so addresses and endpoint names are
those from before the package. A part with pages keeps its logic under its name and its pages in `<part>_page`
(architecture review 2026-11-29, E5):

  base        analyses, the category system, coded passages and the rights, and the helpers the parts share; no pages
  pages       the blueprint and the pages of projects, members and the category system
  ai          AI suggestions while coding
  cases       comparing cases from the codings
  correction  coded passages when their transcript is corrected
  double      double coding with agreement
  export      an analysis as REFI-QDA files
  links       the address of the coding links of before
  live        the pages of an analysis bring themselves up to date
  memos       memos
  overlap     overlaps of categories
  review      looking at the category system together and tidying it up
  search      searching the material
  view        the coding view of one interview in one analysis

A part imports `base` and the parts it needs (`from app.transcript_coding import base as transcript_coding`,
`from app.transcript_coding import view as transcript_coding_view`); `base` imports no part at the top. Other code
imports the same way. This file imports nothing, so loading one part does not load the others.
"""
