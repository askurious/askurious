"""The public interface /api/v1 for programs (concept api-konzept.md; Ralf 2026-12-02), one module per area:

  base             the blueprint "api", the token check, the error format (RFC 9457) and the paging
  spec             the registry of the requests, from which /api/v1/openapi.json and the reference in the handbook
                   are made (app/api_spec.py builds both)
  me_page          /api/v1/me
  surveys_page     surveys, questionnaire, codebook, fieldwork counts, participation link
  data_page        the data set (JSON page by page, CSV, .rds, .sav), results, DDI, CDIF
  interviews_page  interviews, transcripts, codings, audio
  monitoring_page  the use of the platform or of an organisation as counts and the state of the services (admins)

The logic and the queries stand in modules without routes (app/api_tokens.py, app/api_queries.py, the modules of the
exports); a route reads the request, asks them and answers. The read tokens and agent tokens of before keep their
addresses (app/data_access_page.py, app/mcp.py) and take the new tokens as well.
"""
