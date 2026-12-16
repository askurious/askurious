"""What texts an interview guide without a guide analyses ("Vorhandene Texte auswerten", concept
textauswertung-konzept.md, option B, Ralf 2026-12-16): the step "Material" of the setup wizard (app/wizard.py).

A guide made with the start card "Vorhandene Texte auswerten" carries Survey.interview["texts"] = True: the tab
"Leitfaden" is hidden until someone chooses "Leitfaden ergänzen" in the settings, and the interviews are called
texts. Survey.interview["material"] says what they are: {"kinds": [keys of KINDS], "other": short own word,
"origin": "own" | "others", "source": the reference when others collected them, "from": year, "to": year}.

No Flask and no database: values in, values out."""
from app.lang import english

# the kinds of text, in groups (EB2a: ticks, several at once, "anderes" with a short field)
GROUPS = (
    ("talk", "Gespräche", "Conversations",
     (("leitfaden", "Leitfadeninterviews", "Semi-structured interviews"),
      ("experten", "Experteninterviews", "Expert interviews"),
      ("narrativ", "narrative Interviews", "Narrative interviews"),
      ("gruppe", "Gruppendiskussionen, Fokusgruppen", "Group discussions, focus groups"))),
    ("written", "Geschrieben von Befragten", "Written by respondents",
     (("offen", "offene Antworten einer Befragung", "Open answers of a survey"),
      ("selbst", "Tagebücher, Essays, Briefe", "Diaries, essays, letters"))),
    ("observed", "Beobachtung", "Observation",
     (("beobachtung", "Beobachtungs- und Feldprotokolle", "Observation and field notes"),)),
    ("documents", "Dokumente", "Documents",
     (("medien", "Zeitungs- und Medienberichte", "Newspaper and media reports"),
      ("social", "Beiträge in sozialen Medien, Foren", "Posts in social media, forums"),
      ("akten", "Akten, Berichte von Organisationen", "Files, reports of organisations"),
      ("sitzung", "Sitzungsprotokolle", "Minutes of meetings"),
      ("politik", "politische und rechtliche Texte", "Political and legal texts"))),
)
KINDS = [key for _g, _de, _en, kinds in GROUPS for key, _kde, _ken in kinds]
ORIGINS = ("own", "others")
OTHER_MAX = 60
SOURCE_MAX = 500
YEAR_MIN, YEAR_MAX = 1900, 2100


def groups():
    """[(group key, name, [(kind key, name)])] in the language of the page."""
    en = english()
    return [(g, en_name if en else de_name, [(k, ken if en else kde) for k, kde, ken in kinds])
            for g, de_name, en_name, kinds in GROUPS]


def kind_names():
    """{kind key: name} in the language of the page."""
    return {k: name for _g, _n, kinds in groups() for k, name in kinds}


def _year(value):
    try:
        year = int(str(value or "").strip())
    except ValueError:
        return None
    return year if YEAR_MIN <= year <= YEAR_MAX else None


def clean(raw):
    """A stored or sent material description as it may stay (unknown kinds, long texts, impossible years out)."""
    raw = raw if isinstance(raw, dict) else {}
    kinds = raw.get("kinds") if isinstance(raw.get("kinds"), list) else []
    start, end = _year(raw.get("from")), _year(raw.get("to"))
    if start and end and end < start:
        start, end = end, start
    origin = raw.get("origin") if raw.get("origin") in ORIGINS else "own"
    return {"kinds": [k for k in KINDS if k in kinds],
            "other": " ".join(str(raw.get("other") or "").split())[:OTHER_MAX],
            "origin": origin,
            "source": " ".join(str(raw.get("source") or "").split())[:SOURCE_MAX] if origin == "others" else "",
            "from": start, "to": end}


def from_form(form):
    """The material description the step "Material" sends (ticks "kind", "other" with the tick "kind_other")."""
    return clean({"kinds": form.getlist("kind"), "other": form.get("other", "") if form.get("kind_other") else "",
                  "origin": form.get("origin"), "source": form.get("source", ""),
                  "from": form.get("from"), "to": form.get("to")})


def summary(material):
    """The kinds in words, for the overview of the wizard: "Leitfadeninterviews, Supervisionsnotizen"."""
    names = kind_names()
    m = clean(material)
    return ", ".join([names[k] for k in m["kinds"]] + ([m["other"]] if m["other"] else []))
