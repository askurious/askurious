"""Questionnaires of other survey programs read in: LimeSurvey (.lss), Qualtrics (.qsf) and SoSci Survey (project XML).

Each translator turns such a file into the survey file of Askurious (app/transfer.py), which then goes through the
same preview and the same checks as an exported survey file (app/survey_files.py): `formats.translate` is the entry,
`builder.Builder` the shared way to write blocks, elements, conditions and the flow, `safe_xml` reads XML without
entities or external files, `richtext` turns HTML into the formatting of Askurious texts, `conditions` reads the
simple conditions of the three programs, and one module per program does the rest (feature E3, "Fragebögen
einlesen"). No answers are read, and nothing is loaded from the addresses a file names.
"""
