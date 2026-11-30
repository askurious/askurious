"""Interview guides and interviews, one module per part (architecture review 2026-11-29, E4).

Each part keeps its own blueprint, so addresses and endpoint names are those from before the package:

  base        the guide itself (blueprint "interview"): its state, blocks and pages, and the helpers the parts share
  ai          the AI assistant of a guide
  audio       the recording of an interview
  data        stored interviews ("Interviews erheben")
  docx        the Word documents
  gate        filters "Nur stellen, wenn …"
  offline     interviews without a connection
  qdpx        the export for QDA programs
  remote      the recording device
  results     the results of the tasks
  screen      the interviewee's own screen
  search      search in transcripts
  summaries   summaries of interviews
  tasks       tasks of a Themenblock
  transcribe  transcripts
  versions    versions of a guide

The parts base, audio, data, offline, results, screen, search and transcribe keep their logic under their name and
their pages in `pages` (for base) and `<part>_page`, with the blueprint of before (architecture review 2026-11-29, E5).

A part imports `base` and the parts it needs (`from app.interview import base as interview`,
`from app.interview import audio as interview_audio`); `base` imports no part at the top. Other code imports the
same way. This file imports nothing, so loading one part does not load the others.
"""
