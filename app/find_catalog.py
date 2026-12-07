"""The words of the function search (app/find.py; Funktionssuche 2026-12-07, E5): per key the German and the English
title, the words it is also found by, its icon and where it leads. The registries say which pages, tabs, blocks and
element types there are (handbook.PAGE_ANCHORS and TAB_ANCHORS, settings_page.GROUPS, app/items, the marks
data-find="…" in the templates); this file only names them. tests/ui/test_find_index.py refuses an entry of those
registries that has no title here in both languages.

An entry is (German title, English title, German words, English words): the words are one string each, separated by
spaces, and count like the title (E7). Only functions are named here, never what a person wrote (E2)."""


def _e(de, en, syn_de="", syn_en=""):
    return {"de": de, "en": en, "syn_de": syn_de, "syn_en": syn_en}


# Pages outside a survey. The keys of handbook.PAGE_ANCHORS (blueprints) and a few pages more. `endpoint` is the
# page it opens; None: a page that needs a survey or another page's context, found by its title in the handbook
# only. `rule`: who sees it (find.RULES); none: everyone signed in.
PAGES = {
    "dashboard": {**_e("Meine Befragungen", "My surveys", "Start Übersicht Liste Befragungen Startseite",
                       "start overview list surveys home"), "endpoint": "dashboard.index", "icon": "grid"},
    "wizard": {**_e("Neue Befragung", "New survey", "anlegen erstellen Befragung neu Assistent",
                    "create make add survey wizard"), "endpoint": "wizard.new", "icon": "plus", "rule": "create"},
    "constructs": {**_e("Konstrukte", "Constructs", "Skalen Fragebögen Toolbox ZIS Instrumente",
                        "scales questionnaires toolbox instruments"), "endpoint": "constructs.index",
                   "icon": "construct", "rule": "kind_survey"},
    "groups": {**_e("Gruppen", "Groups", "Arbeitsgruppe Team teilen Mitglieder Einladungslink Einladung Beitrittslink Einmal-Link Leitungslink",
                       "work group team share members invitation link invitation join link one-time link lead link"),
               "endpoint": "groups.index", "icon": "users", "rule": "groups"},
    "designs": {**_e("Designs", "Designs", "Vorlagen Farben Themes Erscheinungsbild",
                     "templates colours themes appearance"), "endpoint": "designs.index", "icon": "palette"},
    "samplesize": {**_e("Stichprobengröße", "Sample size", "Fallzahl Power Teststärke Rechner",
                        "number of cases power calculator"), "endpoint": "samplesize.index", "icon": "users",
                   "rule": "kind_survey"},
    "accounts": {**_e("Profil und Anmeldung", "Profile and sign-in", "Konto Passwort ORCID Name E-Mail Profil",
                      "account password ORCID name e-mail profile"), "endpoint": "accounts.index", "icon": "user"},
    "connections": {**_e("Verbindungen", "Connections", "Token Programmzugang API Zenodo Slack Schnittstelle",
                         "token program access API Zenodo Slack interface"), "endpoint": "accounts.connections",
                    "icon": "link"},
    "appearance": {**_e("Anzeige und Sprache", "Display and language", "Sprache Englisch Deutsch dunkel hell Modus",
                        "language English German dark light mode"), "endpoint": "accounts.appearance",
                   "icon": "eye"},
    "ai_access": {**_e("KI-Nutzung", "AI usage", "KI Schlüssel Modell Kosten Anbieter",
                       "AI key model costs provider"), "endpoint": "ai_access.page", "icon": "sparkles"},
    "element_types": {**_e("Elementtypen", "Element types", "Fragetypen Elemente Übersicht",
                           "question types elements overview"), "endpoint": "element_types.index", "icon": "grid"},
    "learning": {**_e("Glossar der Kennzahlen", "Glossary of statistics", "Glossar Kennzahlen Statistik Begriffe",
                      "glossary statistics terms"), "endpoint": "learning.glossary", "icon": "info"},
    "handbook": {**_e("Handbuch", "Handbook", "Hilfe Anleitung Dokumentation", "help guide documentation"),
                 "endpoint": "handbook.index", "icon": "book"},
    "passkeys": {**_e("Passkeys", "Passkeys", "Anmeldung Schlüssel ohne Passwort", "sign-in key passwordless"),
                 "endpoint": "accounts.index", "icon": "lock"},
    "twofactor": {**_e("Zweiter Faktor", "Second factor", "2FA Authenticator Code Sicherheit",
                       "2FA authenticator code security"), "endpoint": "accounts.index", "icon": "lock"},
    "account_setup": {**_e("Konto einrichten", "Set up the account", "Einrichtung erste Schritte",
                           "set-up first steps"), "endpoint": "account_setup.start", "icon": "user"},
    "api_tokens": {**_e("Token für Programme", "Tokens for programs", "API Schnittstelle Programmzugang",
                        "API interface program access"), "endpoint": "accounts.connections", "icon": "link"},
    "webhooks": {**_e("Webhooks", "Webhooks", "Benachrichtigung Programme", "notification programs"),
                 "endpoint": "accounts.connections", "icon": "link"},
    # these two need a survey: their way leads through its tabs (Export, the interviews of a guide)
    "coscine": {**_e("Coscine", "Coscine", "Archiv Forschungsdaten", "archive research data"), "endpoint": None,
                "icon": "archive"},
    "transcript_coding": {**_e("Interviews kodieren", "Coding interviews", "Kategorien Transkripte Mayring",
                               "categories transcripts"), "endpoint": None, "icon": "interview"},
    # the management of an organisation: one entry per organisation the person manages (find.pages)
    "org": {**_e("Organisationsverwaltung", "Organisation management", "Organisation Verwaltung Personen Konten Einladungslink Beitrittslink Einmal-Link",
                 "organisation management people accounts invitation link join link one-time link"), "endpoint": "org.surveys", "icon": "settings",
            "rule": "org"},
    "admin": {**_e("Administration", "Administration", "Admin Plattform Verwaltung Befragungen",
                   "admin platform management surveys"), "endpoint": "admin.surveys_page", "icon": "settings",
              "rule": "admin"},
    "admin_people": {**_e("Forschende (Administration)", "Researchers (Administration)",
                          "Konten Personen Anmeldeliste Nutzer Einladungslink Einmal-Link",
                          "accounts people sign-in list users invitation link one-time link"),
                     "endpoint": "admin.researchers", "icon": "users", "rule": "admin"},
    "admin_orgs": {**_e("Organisationen (Administration)", "Organisations (Administration)", "Abteilungen Lehrstuhl Gründungslink",
                        "departments chair founding link"), "endpoint": "admin.organisations", "icon": "users", "rule": "admin"},
    "admin_experimental": {**_e("Experimentelle Funktionen", "Experimental features", "Freigabe Beta experimentell",
                                "grant beta experimental"), "endpoint": "admin.experiments", "icon": "flag",
                           "rule": "admin"},
    "admin_privacy": {**_e("Datenschutzkonzept", "Privacy concept", "Datenschutz DSGVO Verarbeitungstätigkeiten TOM",
                           "data protection GDPR processing activities"), "endpoint": "admin.privacy",
                      "icon": "lock", "rule": "admin"},
    "admin_background": {**_e("Hintergrundarbeiten", "Background work", "Jobs Warteschlange Aufträge",
                              "jobs queue tasks"), "endpoint": "admin.background", "icon": "clock", "rule": "admin"},
    "ainstein": {**_e("AInstein", "AInstein", "Forschungsfrage KI Canvas Hypothesen",
                      "research question AI canvas hypotheses"), "endpoint": "ainstein.index", "icon": "brain",
                 "rule": "ainstein"},
}

# The tabs of a survey: the keys of handbook.TAB_ANCHORS (all kinds). The pages below "Ergebnisse" with a section of
# their own (conjoint_analysis, …) are reached through "Ergebnisse": they get words, no address of their own.
TABS = {
    "settings": _e("Einstellungen", "Settings", "Optionen Konfiguration Titel", "options configuration title"),
    "plan": _e("Studienplan", "Research plan", "Hypothesen Forschungsfrage Präregistrierung Fallzahl",
               "hypotheses research question pre-registration"),
    "editor": _e("Fragebogen", "Questionnaire", "Fragen Elemente Editor bearbeiten Vorschau Vorschau-Link Smartphone",
               "questions elements editor edit preview preview link smartphone"),
    "flow": _e("Ablauf", "Flow", "Reihenfolge Filter Verzweigung Randomisierung Blöcke Abschlusslink Rückkehrlink Weiterleitung",
               "order filter branching randomisation blocks end link return link redirect"),
    "quotas": _e("Quoten", "Quotas", "Quote Stichprobe Zellen", "quota sample cells"),
    "translation": _e("Übersetzung", "Translation", "Sprachen übersetzen Englisch", "languages translate"),
    "schedule": _e("Zeitplan", "Schedule", "Tagebuch Erinnerungen Termine", "diary reminders dates"),
    "field": _e("Datenerhebung", "Data collection", "Feld Feldphase starten Start Link Teilnahmelink QR-Code Einladung Panel Panel-Link Links je Person "
                "Kurzname Pretest-Link Testlink Beitrittslink Beitreten Code",
                "field fieldwork start link participation link QR code invitation panel panel link links per person "
                "short name pretest link test link join link joining code"),
    "quality": _e("Qualitätssicherung", "Quality assurance", "Qualität Speeder Ausschluss Bereinigung",
                  "quality speeders exclusion cleaning"),
    "results": _e("Ergebnisse", "Results", "Auswertung Analyse Häufigkeiten Diagramme Statistik",
                  "analysis frequencies charts statistics"),
    "boards": _e("Dashboards", "Dashboards", "Kacheln Bericht teilen Dashboard-Link Link öffentlich", "tiles report share dashboard link link public"),
    "data": _e("Export", "Export", "Daten herunterladen SPSS R CSV Excel Codebuch Prüflink",
               "data download SPSS R CSV Excel codebook verification link"),
    "present": _e("Präsentieren", "Present", "Leinwand Vortrag Beamer Beitrittslink Abstimmungslink Link QR-Code Teilnehmen",
                    "screen talk projector join link voting link link QR code join"),
    "interviews": _e("Interviews", "Interviews", "Gespräche Aufnahmen Transkripte Interviewerlink Interviewerlinks Interviewlink "
                    "Link Zugang Interviewende", "conversations recordings transcripts interviewer link "
                    "interviewer links link access interviewers"),
    "analysis": _e("Ergebnisse", "Results", "Auswertung Kodieren Analyse", "analysis coding"),
    "conjoint_analysis": _e("Conjoint-Auswertung", "Conjoint analysis", "Teilnutzen Wichtigkeit",
                            "part-worths importance"),
    "sem_analysis": _e("Strukturgleichungsmodell", "Structural equation model", "SEM Pfadmodell", "SEM path model"),
    "panel_analysis": _e("Panelmodell", "Panel model", "Wellen Längsschnitt", "waves longitudinal"),
    "vignette_analysis": _e("Vignettenauswertung", "Vignette analysis", "Faktorieller Survey", "factorial survey"),
}
# a tab named differently in one kind of survey (surveys/_tabs.html)
TAB_KIND_TITLES = {("live", "editor"): ("Folien", "Slides"), ("interview", "editor"): ("Leitfaden", "Guide")}

# The blocks of the settings page: the groups of settings_page.GROUPS (questionnaires and diary studies), and those
# of a live poll and an interview guide (live/settings.html, interview/settings.html), by their anchor.
BLOCKS = {
    "befragung": _e("Befragung", "Survey", "Titel Sprachen Projekt Name Sprachwahl", "title languages project name"),
    "beteiligte": _e("Beteiligte Forschende", "Researchers involved", "Mitglieder Team Rechte Rollen teilen einladen Einladungslink Link",
                     "members team rights roles share invite invitation link link"),
    "teilnahme": _e("Teilnahme", "Participation", "Mehrfachteilnahme Cookie Zeitraum Anzahl Teilnehmende",
                    "repeat participation cookie period number participants"),
    "einwilligung": _e("Einwilligung und Datenschutz", "Consent and data protection",
                       "Datenschutz DSGVO Einwilligungserklärung Consent Löschfrist",
                       "privacy GDPR consent form retention"),
    "abschlusstexte": _e("Endseiten", "End pages", "Abschlusstext Dank Weiterleitung Ende",
                         "closing text thanks redirect end"),
    "gestaltung": _e("Erscheinungsbild", "Appearance", "Logo Farben Schrift Design Theme Aussehen",
                     "logo colours font design theme look"),
}
BLOCKS_LIVE = {
    "titel": _e("Titel", "Title", "Name Befragung", "name"),
    "members": _e("Beteiligte Forschende", "Researchers involved", "Mitglieder Team Rechte Einladungslink",
                  "members team rights invitation link"),
    "teilnahme": _e("Teilnahme", "Participation", "Beitreten Code QR Beitrittslink Abstimmungslink Link",
                    "join code QR join link voting link link"),
    "datenschutz": _e("Datenschutz", "Data protection", "DSGVO Löschfrist", "GDPR retention"),
    "aussehen": _e("Aussehen", "Look", "Farben Logo Design", "colours logo design"),
}
BLOCKS_INTERVIEW = {
    "titel": _e("Titel", "Title", "Name Leitfaden", "name guide"),
    "members": _e("Beteiligte Forschende", "Researchers involved", "Mitglieder Team Rechte Einladungslink",
                  "members team rights invitation link"),
    "interview": _e("Interview", "Interview", "Aufnahme Transkription Einwilligung",
                    "recording transcription consent"),
}

# Named controls and parts of a page, marked data-find="<key>" in the templates (E3): the tab they stand on, the kinds
# of survey that have it and the role it needs (viewer < editor < admin); or, outside a survey, the page ("page":
# "org", the people of an organisation the person manages; "group", a group they lead), one entry for each.
MARKS = {
    "teilnahmelink-kopieren": {**_e("Teilnahmelink kopieren", "Copy participation link",
                                    "Link URL Adresse teilen verschicken", "link URL address share send"),
                               "tab": "field", "kinds": ("survey", "diary"), "need": "viewer", "icon": "copy"},
    "datenschutz-aufbewahrung": {**_e("Datenschutz und Aufbewahrung", "Privacy and retention",
                                      "Löschfrist Aufbewahrungsfrist DSGVO löschen anonymisieren",
                                      "retention period deletion GDPR anonymise"),
                                 "tab": "settings", "kinds": ("survey", "diary"), "need": "viewer", "icon": "lock"},
    "interviewerlinks": {**_e("Interviewerlinks", "Interviewer links",
                              "Interviewende ohne Konto Interviewlink Link QR-Code Zugang sperren",
                              "interviewers without an account interviewer link link QR code access block"),
                         "tab": "interviews", "kinds": ("interview",), "need": "editor", "icon": "link"},
    "gruppe-beitrittslink": {**_e("Beitrittslink der Gruppe", "Join link of the group",
                                  "Einladungslink Einladung Link Mitglieder einladen",
                                  "invitation link invitation link invite members"),
                             "page": "group", "icon": "link"},
    "organisation-einladungslink": {**_e("Einladungslink der Organisation", "Invitation link of the organisation",
                                         "Person hinzufügen Beitrittslink Einladung Link einladen Einmal-Link",
                                         "add person join link invitation link invite one-time link"),
                                    "page": "org", "icon": "link"},
}
PAGE_MARK_PLACES = ("org", "group")  # the pages a mark outside a survey can stand on (find._page_marks)

# What an empty field offers until an organisation has picked 20 times (E11), in this order; tabs only in a survey.
START = ("page:dashboard", "page:wizard", "tab:editor", "tab:field", "tab:results", "tab:data", "tab:settings",
         "page:accounts")
