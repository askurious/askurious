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
    "groups": {**_e("Gruppen", "Groups",
                    "Arbeitsgruppe Team teilen Mitglieder Einladungslink Einladung Beitrittslink Einmal-Link "
                    "Leitungslink",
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
    "org": {**_e("Organisationsverwaltung", "Organisation management",
                 "Organisation Verwaltung Personen Konten Einladungslink Beitrittslink Einmal-Link",
                 "organisation management people accounts invitation link join link one-time link"),
            "endpoint": "org.surveys", "icon": "settings", "rule": "org"},
    "admin": {**_e("Administration", "Administration", "Admin Plattform Verwaltung Befragungen",
                   "admin platform management surveys"), "endpoint": "admin.surveys_page", "icon": "settings",
              "rule": "admin"},
    "admin_people": {**_e("Forschende (Administration)", "Researchers (Administration)",
                          "Konten Personen Anmeldeliste Nutzer Einladungslink Einmal-Link",
                          "accounts people sign-in list users invitation link one-time link"),
                     "endpoint": "admin.researchers", "icon": "users", "rule": "admin"},
    "admin_orgs": {**_e("Organisationen (Administration)", "Organisations (Administration)",
                        "Abteilungen Lehrstuhl Gründungslink", "departments chair founding link"),
                   "endpoint": "admin.organisations", "icon": "users", "rule": "admin"},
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
    "flow": _e("Ablauf", "Flow",
               "Reihenfolge Filter Verzweigung Randomisierung Blöcke Abschlusslink Rückkehrlink Weiterleitung",
               "order filter branching randomisation blocks end link return link redirect"),
    "quotas": _e("Quoten", "Quotas", "Quote Stichprobe Zellen", "quota sample cells"),
    "translation": _e("Übersetzung", "Translation", "Sprachen übersetzen Englisch", "languages translate"),
    "schedule": _e("Zeitplan", "Schedule", "Tagebuch Erinnerungen Termine", "diary reminders dates"),
    "field": _e("Datenerhebung", "Data collection",
                "Feld Feldphase starten Start Link Teilnahmelink QR-Code Einladung Panel Panel-Link Links je Person "
                "Kurzname Pretest-Link Testlink Beitrittslink Beitreten Code",
                "field fieldwork start link participation link QR code invitation panel panel link links per person "
                "short name pretest link test link join link joining code"),
    "quality": _e("Qualitätssicherung", "Quality assurance", "Qualität Speeder Ausschluss Bereinigung",
                  "quality speeders exclusion cleaning"),
    "results": _e("Ergebnisse", "Results", "Auswertung Analyse Häufigkeiten Diagramme Statistik",
                  "analysis frequencies charts statistics"),
    "boards": _e("Dashboards", "Dashboards", "Kacheln Bericht teilen Dashboard-Link Link öffentlich",
                 "tiles report share dashboard link link public"),
    "data": _e("Export", "Export", "Daten herunterladen SPSS R CSV Excel Codebuch Prüflink",
               "data download SPSS R CSV Excel codebook verification link"),
    "present": _e("Präsentieren", "Present",
                  "Leinwand Vortrag Beamer Beitrittslink Abstimmungslink Link QR-Code Teilnehmen",
                  "screen talk projector join link voting link link QR code join"),
    "interviews": _e("Interviews", "Interviews",
                     "Gespräche Aufnahmen Transkripte Interviewerlink Interviewerlinks Interviewlink "
                     "Link Zugang Interviewende", "conversations recordings transcripts interviewer link "
                     "interviewer links link access interviewers"),
    "analysis": _e("Ergebnisse", "Results", "Auswertung Kodieren Analyse", "analysis coding"),
    "conjoint_analysis": _e("Conjoint-Auswertung", "Conjoint analysis", "Teilnutzen Wichtigkeit",
                            "part-worths importance"),
    "sem_analysis": _e("Strukturgleichungsmodell", "Structural equation model", "SEM Pfadmodell", "SEM path model"),
    "panel_analysis": _e("Panelmodell", "Panel model", "Wellen Längsschnitt", "waves longitudinal"),
    "vignette_analysis": _e("Vignettenauswertung", "Vignette analysis", "Faktorieller Survey", "factorial survey"),
    "prca_analysis": _e("Penalty-Reward-Kontrastanalyse", "Penalty-reward contrast analysis",
                        "PRCA Basisfaktor Leistungsfaktor Begeisterungsfaktor Zufriedenheit",
                        "PRCA basic factor performance factor excitement factor satisfaction"),
}
# a tab named differently in one kind of survey (surveys/_tabs.html)
TAB_KIND_TITLES = {("live", "editor"): ("Folien", "Slides"), ("interview", "editor"): ("Leitfaden", "Guide")}

# The blocks of the settings page: the groups of settings_page.GROUPS (questionnaires and diary studies), and those
# of a live poll and an interview guide (live/settings.html, interview/settings.html), by their anchor.
BLOCKS = {
    "befragung": _e("Befragung", "Survey", "Titel Sprachen Projekt Name Sprachwahl", "title languages project name"),
    "beteiligte": _e("Beteiligte Forschende", "Researchers involved",
                     "Mitglieder Team Rechte Rollen teilen einladen Einladungslink Link",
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
    "material": _e("Material", "Material", "Textauswertung Texte Quelle Leitfaden ergänzen",
                   "text analysis texts source add guide"),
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
    # the most used parts of the tabs (word review 2026-12-07, Ralf: "maximale Abdeckung")
    "pretest-link": {**_e("Pretest-Link", "Pretest link",
                          "Testlink Pretest Testpersonen Vorschau Kommentare testen ausprobieren",
                          "test link pretest testers preview comments test try out"),
                     "tab": "field", "kinds": ("survey", "diary"), "need": "editor", "icon": "link"},
    "status-der-befragung": {**_e("Status der Befragung", "Status of the survey",
                                  "Start starten beenden schließen stoppen pausieren Feldphase Durchgang Rücklauf "
                                  "Verlauf Zeitplan Start planen Endekriterien",
                                  "start stop close pause fieldwork run response rate timeline schedule start "
                                  "end criteria"),
                             "tab": "field", "kinds": ("survey", "diary"), "need": "viewer", "icon": "play"},
    "panel-anbindung": {**_e("Panel-Anbindung", "Panel connection",
                             "Panelanbieter Panel-ID Parameter URL-Parameter Abschlusslink Redirect Rückleitung "
                             "Screen-out Quotenvoll Signatur Web-App",
                             "panel provider panel ID parameter URL parameter end link redirect screen-out quota full "
                             "signature web app"),
                        "tab": "field", "kinds": ("survey",), "need": "viewer", "icon": "link"},
    "eigene-links": {**_e("Eigene Links für Personen oder Gruppen", "Own links for people or groups",
                          "Links je Person Links je Gruppe personalisierte Links Seminar Recruiter Werbende "
                          "Höchstzahl je Link Links per E-Mail",
                          "links per person links per group personal links seminar recruiters maximum per link "
                          "links by email"),
                     "tab": "field", "kinds": ("survey",), "need": "viewer", "icon": "users"},
    "tagebuch-beitreten": {**_e("Beitreten zur Tagebuchstudie", "Joining the diary study",
                                "Beitrittslink Beitrittscode Code QR-Code persönliche Codes Testcode App",
                                "join link join code code QR code personal codes test code app"),
                           "tab": "field", "kinds": ("diary",), "need": "viewer", "icon": "link"},
    "precheck": {**_e("Startprüfung", "Pre-launch check",
                           "Prüfung Fehler Warnungen Check Checkliste vor dem Start Kennzahlen Bearbeitungsdauer",
                           "check errors warnings checklist before the start figures completion time"),
                      "tab": "editor", "kinds": ("survey", "diary"), "need": "viewer", "icon": "check"},
    "bin": {**_e("Papierkorb", "Bin",
                        "gelöschte Fragen wiederherstellen Wiederherstellen Mülleimer gelöscht",
                        "deleted questions restore trash recycle bin deleted"),
                   "tab": "editor", "kinds": ("survey", "diary"), "need": "editor", "icon": "trash"},
    "bots-ki-agenten": {**_e("Schutz vor Bots und KI-Agenten", "Protection against bots and AI agents",
                             "Bots KI-Agenten Betrug Fake Captcha Honeypot automatisiert",
                             "bots AI agents fraud fake captcha honeypot automated"),
                        "tab": "quality", "kinds": ("survey", "diary"), "need": "viewer", "icon": "alert"},
    "datensatz-herunterladen": {**_e("Datensatz herunterladen", "Download the data set",
                                     "Antworten Download Export exportieren SPSS SAV R RDS CSV Excel XLSX jamovi JASP "
                                     "Langformat Rohdaten",
                                     "answers download export SPSS SAV R RDS CSV Excel XLSX jamovi JASP long format "
                                     "raw data"),
                                "tab": "data", "kinds": ("survey", "diary", "live"), "need": "viewer",
                                "icon": "download"},
    "dokumentation": {**_e("Dokumentation", "Documentation",
                           "Codebuch Variablen Variablenliste Befragungsmaterial Fragebogen drucken Word PDF "
                           "Methodenteil Labels",
                           "codebook variables variable list survey material print questionnaire Word PDF "
                           "methods section labels"),
                      "tab": "data", "kinds": ("survey", "diary"), "need": "viewer", "icon": "book"},
    "archivieren-veroeffentlichen": {**_e("Archivieren und veröffentlichen", "Archive and publish",
                                          "Zenodo Coscine DOI Repositorium Forschungsdaten veröffentlichen Open Data "
                                          "Datenarchiv zitieren",
                                          "Zenodo Coscine DOI repository research data publish open data data archive "
                                          "cite"),
                                     "tab": "data", "kinds": ("survey", "diary"), "need": "viewer", "icon": "archive"},
    "live-beitrittslink": {**_e("Teilnehmen an der Live-Abstimmung", "Joining the live poll",
                                "Beitrittslink Abstimmungslink Link QR-Code Code Beitreten Publikum",
                                "join link voting link link QR code code join audience"),
                           "tab": "present", "kinds": ("live",), "need": "viewer", "icon": "link"},
}
PAGE_MARK_PLACES = ("org", "group")  # the pages a mark outside a survey can stand on (find._page_marks)

# More words, by entry (word review 2026-12-07 against every heading of the researchers' pages): (German, English),
# added to the words of the entry above when this module loads. Everyday words, the English ones German researchers
# use too, and words of other tools and of the glossary's "nicht" column, which people still type ("Umfrage",
# "Teilnehmer"): words to find by, never shown. No brand the app does not name.
MORE = {
    "page:dashboard": ("Umfrage Umfragen Übersicht Archiv archivieren Beispielbefragungen Beispiele Projekte Stern "
                       "Favoriten ausblenden mehrere exportieren",
                       "questionnaires overview archive example surveys examples projects star favourites hide export "
                       "several"),
    "page:wizard": ("Umfrage erstellen Fragebogen anlegen Vorlage Import importieren Datei einlesen Live-Abstimmung "
                    "Interviewleitfaden Tagebuchstudie Experiment Panelbefragung",
                    "create questionnaire template import file live poll interview guide diary study experiment panel "
                    "survey"),
    "page:constructs": ("Verwendungen gemeinsamer Datensatz Filter auflösen Items Item Konstrukt Validierung "
                        "validiert Fassungen verknüpfte Elemente gemeinsame Auswertung Datenpool einreichen "
                        "vorschlagen Big Five",
                        "uses shared data set filters dissolve items item construct validation validated versions "
                        "linked elements pooled analysis data pool submit suggest Big Five"),
    "page:groups": ("Meine Gruppen Lehrveranstaltung Seminar Kurs Studierende geteilte Befragungen Adressliste "
                    "Leitung Mitglied",
                    "my groups course seminar class students shared surveys address list lead member"),
    "page:designs": ("Logo Farbe Farben Schrift Schriftart Corporate Design Hintergrund Organisationsdesign",
                     "logo colour colours font typeface corporate design background organisation design"),
    "page:samplesize": ("Stichprobe Poweranalyse Effektstärke Klumpen Designeffekt Gewichtung Teilgruppe G*Power",
                        "sample power analysis effect size clusters design effect weighting subgroup G*Power"),
    "page:accounts": ("Angaben Zugang betreut experimentelle Funktionen Anmeldeadresse Passwort ändern Sitzungen "
                      "Betreuung Befragungstypen Konto löschen abmelden",
                      "details access supervised experimental features sign-in address change password sessions "
                      "supervision survey types delete account sign out"),
    "page:connections": ("eigener KI-Zugang Aufrufe Bereiche Scopes MCP KI-Agenten OAuth Programmzugänge Coscine "
                         "Zenodo",
                         "own AI access calls scopes MCP AI agents OAuth program access"),
    "page:appearance": ("Textgröße Schriftgröße Stil Lernhilfen E-Mails Benachrichtigungen Barrierefreiheit Kontrast "
                        "Darkmode",
                        "text size font size style learning aids emails notifications accessibility contrast dark "
                        "mode"),
    "page:ai_access": ("Modelle der Plattform KI-Aufrufe OpenAI GPT Aufrufe Budget generative KI eigener "
                       "Schlüssel",
                       "platform models AI calls OpenAI GPT calls budget generative AI own key"),
    "page:element_types": ("Itemtypen Antwortformate Skala Likert Matrix Einfachauswahl Mehrfachauswahl",
                           "item types answer formats scale Likert matrix single choice multiple choice"),
    "page:learning": ("Lernhilfe Erklärung Erklärungen Methoden Entscheidungen",
                      "learning aid explanation methods"),
    "page:handbook": ("FAQ Fragen Support Tutorial Handbuch Hilfeseite",
                      "FAQ support tutorial manual"),
    "page:twofactor": ("TOTP Einmalcode Authenticator-App Ersatzcodes",
                       "TOTP one-time code backup codes"),
    "page:passkeys": ("Fingerabdruck Gesichtserkennung Sicherheitsschlüssel",
                      "fingerprint face security key"),
    "page:org": ("Betreuung Vorschläge Namen der Mitglieder offene Einladungen Passwort vergessen ORCID freischalten "
                 "Konto anlegen Nutzertyp Nutzertypen Laufzeit Plätze Organisationsdesign Logo Gruppen Personen von "
                 "außen Löschung Programmzugänge eigene Konstrukte",
                 "supervision suggestions names of members open invitations forgotten password allow ORCID create "
                 "account user type user types period places organisation design logo groups people from outside "
                 "deletion program access own constructs"),
    "page:admin": ("Manifest Release Blog-Entwürfe Metaanalyse gepoolte Konstruktdaten Sicherheit Schema Einträge je "
                   "Tabelle Proxy Teilnahmen löschen Befragung löschen MCP-Clients Teilnahmen nach Art KI-Kosten "
                   "Elementtypen Server Datenbank Sicherung Backup Container Mailserver Slack Protokoll Blog "
                   "Neuigkeiten Katalog Aktualisierung Update Migration PostgreSQL Monitoring Preise Nutzung "
                   "Statistik",
                   "manifest release blog drafts meta-analysis pooled construct data security schema rows per table "
                   "proxy delete participations delete survey MCP clients AI costs element types server database "
                   "backup container mail server Slack log blog news catalogue update migration PostgreSQL monitoring "
                   "prices usage statistics"),
    "page:admin_people": ("Befragungstypen experimentelle Funktionen Passkeys Passwort vergessen Einladungslinks "
                          "sperren Konto löschen Heimat Nutzertyp Laufzeit ORCID freischalten Anmeldung",
                          "survey types experimental features passkeys forgotten password invitation links block "
                          "delete account home user type period allow ORCID sign-in"),
    "page:admin_orgs": ("Ausgangs-Organisation Namen Freigaben Gründungslinks Plätze Grenzen Schalter Design der "
                        "Einrichtung Anträge",
                        "origin organisation names shares founding links places limits switches requests"),
    "page:admin_background": ("Hintergrundaufträge Prozess Rechenknecht Schätzungen Bootstrap Berichte Transkription "
                              "Sprechertrennung",
                              "background jobs process compute node estimations bootstrap reports transcription "
                              "speaker diarisation"),
    "page:admin_privacy": ("Kontrollarten Schwellwertanalyse Verhältnismäßigkeit Datenschutz-Folgenabschätzung DSFA "
                           "Risiken Maßnahmen Verarbeitungsverzeichnis",
                           "types of control threshold analysis proportionality data protection impact assessment "
                           "DPIA risks measures records of processing"),
    "page:transcript_coding": ("zusammenführen verschieben Farbe Kommentare Hauptkategorien Doppelkodierung "
                               "Überschneidungen Abweichungen Kategorieblöcke Probe unscharf Kodieren Codes "
                               "Kategoriensystem Memos Ankerbeispiel Zweitkodierung Intercoder Übereinstimmung "
                               "qualitative Inhaltsanalyse",
                               "merge move colour comments main categories double coding overlaps differences "
                               "category blocks fuzzy coding codes category system memos anchor example second coder "
                               "intercoder agreement qualitative content analysis"),
    "tab:settings": ("Eckdaten Grunddaten Setup",
                     "basics setup"),
    "tab:plan": ("Längsschnitt Wellen Gruppen im Test Kontrollvariablen Faktor zweiter Ordnung Konkurrenzmodell "
                 "Messinvarianz Messfehler Studiendesign Design Erkenntnisziele Stichprobe Gruppen Experiment "
                 "Versuchsplan Messmodell Analyseplan OSF",
                 "longitudinal waves groups in the test control variables second-order factor competing model "
                 "measurement invariance measurement error study design research goals sample groups experiment "
                 "analysis plan measurement model OSF"),
    "tab:editor": ("Anregungen getrennter Abschnitt Kennzahlen Sprung Bild Folie Quizfrage Aufgabe Item Items Frage "
                   "hinzufügen Skala Likert Matrix Pflichtfrage Pflichtfeld Seite Seitenumbruch Block Kommentare "
                   "Demografie Piping frühere Antworten Platzhalter Quiz Notizen",
                   "suggestions separate section figures skip image slide quiz question task item items add question "
                   "scale Likert matrix required question page page break block comments demographics piping earlier "
                   "answers placeholder quiz notes"),
    "tab:flow": ("Faktoren Stufen verbotene Kombinationen Wechselwirkungen Decks Varianten Versuchsbedingung "
                 "Zielwerte Quotenübersicht Web-App Ablaufplan Logik Sprung Skip Bedingung Anzeigebedingung Zufall "
                 "Rotation Schleife Loop Split Bedingungen Quoten Teilquoten Kreuzquote Gewichtung Rechenwerte "
                 "Berechnung Ende Abbruch Screen-out Rückgabewerte Externer Abschnitt Vignetten",
                 "factors levels forbidden combinations interactions decks variants experimental condition targets "
                 "quota overview web app logic skip condition display logic random rotation loop split conditions "
                 "quotas cross quota weighting computed values end screen-out return values external section "
                 "vignettes"),
    "tab:translation": ("Sprachversion mehrsprachig übersetzen allgemeine Texte KI-Übersetzung",
                        "language version multilingual translate general texts AI translation"),
    "tab:schedule": ("Wochenvorschau Erinnerung Erinnerungen Benachrichtigung Wochentage Zeitraum Kurzbefragungen "
                     "Signale ESM EMA",
                     "week preview reminder reminders notification weekdays period short surveys signals ESM EMA"),
    "tab:field": ("Testcode Abschlusslinks signierte Links Durchgänge Herkunft IP-Adresse Regeln E-Mail-Text Feldzeit "
                  "Status beenden schließen Durchgang Rücklauf Teilnahmen Einladungen E-Mail Adressen "
                  "Papierfragebogen Scans drucken Testen Vorschau Dummy-Daten Testdurchlauf Abschlusslink Redirect "
                  "Höchstzahl Teilnehmer",
                  "test code end links signed links runs origin IP address rules email text status close run response "
                  "rate participations invitations email addresses paper questionnaire scans print testing preview "
                  "dummy data test run end link redirect maximum participants"),
    "tab:quality": ("nachgereichte Einträge Datenqualität Speeder Bearbeitungszeit Dauer Tempo Straightlining "
                    "Antwortmuster Bots KI-Agenten Aufmerksamkeit Ausschluss ausschließen Markierung IP-Region "
                    "Standort Paradaten Methodenteil",
                    "late entries data quality speeders completion time duration tempo straightlining answer patterns "
                    "bots AI agents attention exclusion exclude flag IP region location paradata methods section"),
    "tab:results": ("Messmodell Strukturmodell Moderation Mediation indirekte Effekte Messinvarianz lavaan lme4 "
                    "Modellgüte Residuen PLSpredict Vignetten Wichtigkeit Datenpool Grundlage Quoten Teilquoten "
                    "Geschlecht Publikumsfragen Zweitkodierung Stichprobe Postleitzahlen Region Kartensortierung "
                    "Zahlungsbereitschaft Kaufwahrscheinlichkeit Tagebuchverlauf R-Code Statistik Mittelwert "
                    "Kreuztabelle Diagramm Grafik Abbildung Signifikanz Test Hypothesen Skalen Reliabilität Alpha "
                    "Omega Faktorenanalyse Itemanalyse Vergleich Conjoint MaxDiff HB Hierarchical Bayes "
                    "Marktsimulator Simulator Segmente Latente Klassen SEM Strukturgleichungsmodell PLS Längsschnitt "
                    "offene Antworten Kodieren Kategorien Bericht",
                    "measurement model structural model moderation mediation indirect effects measurement invariance "
                    "lavaan lme4 model fit residuals PLSpredict vignettes importance data pool basis quotas gender "
                    "audience questions second coding sample postal codes region card sorting willingness to pay "
                    "purchase probability R code mean cross table chart figure significance test hypotheses scales "
                    "reliability alpha omega factor analysis item analysis comparison conjoint MaxDiff HB "
                    "hierarchical Bayes market simulator segments latent classes SEM structural equation model PLS "
                    "longitudinal open answers coding categories report"),
    "tab:boards": ("Überschrift öffentlich Live-Ergebnisse einbetten iframe Link je Wert Rückmeldung",
                   "heading public live results embed iframe link per value feedback"),
    "tab:data": ("Datenquellen markierte Teilnahmen Ereignisse anhängen weitergeben Dokumente Bedingungen Löschgrund "
                 "Datensatz SAV RDS XLSX jamovi JASP Variablen Labels Langformat Dokumentation Befragungsmaterial "
                 "Word PDF Zenodo Coscine DOI Archiv veröffentlichen Präregistrierung Nachweise Siegel löschen "
                 "Löschcode Befragungsdatei JSON",
                 "data sources flagged participations events attach share documents conditions reason for deletion "
                 "data set SAV RDS XLSX jamovi JASP variables labels long format documentation survey material Word "
                 "PDF Zenodo Coscine DOI archive publish pre-registration evidence seal delete deletion code survey "
                 "file JSON"),
    "tab:present": ("Präsentation Durchgänge Ergebnisse zeigen",
                    "presentation runs show results"),
    "tab:interviews": ("Interview beginnen Aufnahme Tonaufnahme Transkription Transkript Feldmappe offline Löschcode "
                       "Probeinterview Handy Mikrofon",
                       "start interview recording audio transcription transcript field kit offline deletion code "
                       "trial interview phone microphone"),
    "tab:analysis": ("Kurzfragebogen Dauer Themenblock Fälle Unterkategorien Kategorien Fallübersicht "
                     "Fallzusammenfassung Suche Fundstellen häufige Wörter Notizen Abdeckung",
                     "short questionnaire duration topic block cases subcategories categories case overview case "
                     "summary search hits frequent words notes coverage"),
    "block:befragung": ("Projekt Beschreibung Eckdaten",
                        "project description basics"),
    "block:beteiligte": ("per E-Mail einladen offene Einladungen mehrere Personen Kolleginnen Kollegen Mitarbeitende "
                         "Co-Autoren Rolle Admin Gruppen mit Zugriff Organisation Beispielbefragung",
                         "invite by email open invitations several people colleagues co-authors role admin groups "
                         "with access organisation example survey"),
    "block:teilnahme": ("Mehrfachteilnahme verhindern Laufzeit Ende Höchstzahl anonym Gerät Smartphone",
                        "prevent repeat participation period end maximum anonymous device smartphone"),
    "block:einwilligung": ("informierte Einwilligung Datenschutzerklärung Verantwortliche Ethik Aufbewahrung "
                           "Pseudonymisierung",
                           "informed consent privacy notice controller ethics retention pseudonymisation"),
    "block:abschlusstexte": ("Danke Dankeseite Abschluss Gutschein Incentive",
                             "thank-you page completion voucher incentive"),
    "block:gestaltung": ("Farbschema Schriftart Hintergrund Partnerlogos KI-Bilder Bildstil Skalen Darstellung",
                         "colour scheme typeface background partner logos AI images image style scales display"),
    "block:live:aussehen": ("Erscheinungsbild Farbschema Hintergrund",
                            "appearance colour scheme background"),
    "block:live:datenschutz": ("Aufbewahrung löschen",
                               "retention delete"),
    "block:live:teilnahme": ("Reaktionen anonym Spitzname",
                             "reactions anonymous nickname"),
    "block:interview:interview": ("Reihenfolge Interviewansicht Aufbewahrung Datenschutz Löschfrist",
                                  "order interview view retention data protection retention period"),
}


def _place(key):
    """The entry `key` of MORE names, in the dictionaries above."""
    group, _, name = key.partition(":")
    if group == "page":
        return PAGES[name]
    if group == "tab":
        return TABS[name]
    if group == "mark":
        return MARKS[name]
    kind, _, gid = name.partition(":")
    if gid:
        return {"live": BLOCKS_LIVE, "interview": BLOCKS_INTERVIEW}[kind][gid]
    return BLOCKS[name]


for _key, (_de, _en) in MORE.items():
    _entry = _place(_key)
    _entry["syn_de"] = (_entry["syn_de"] + " " + _de).strip()
    _entry["syn_en"] = (_entry["syn_en"] + " " + _en).strip()

# What an empty field offers until an organisation has picked 20 times (E11), in this order; tabs only in a survey.
START = ("page:dashboard", "page:wizard", "tab:editor", "tab:field", "tab:results", "tab:data", "tab:settings",
         "page:accounts")
