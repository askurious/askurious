"""Datenschutzkonzept: Administration > Datenschutz (Ralf, 2026-10-10; all decisions as recommended).

One report that shows which personal data the platform processes, who processes them (per group of people, never
named persons), which of them go to outside services, and which measures protect them. It is built anew on every
call from the code's own knowledge and the configuration of this server, so it shows what is switched on here,
not what could be. What the code cannot know (controller, data protection officer, supervisory authority, the way
to report a breach, the next review) a site admin enters on the page; they are kept in SiteSetting.

The order follows what the GDPR asks to be shown (Art. 5 (2) accountability, Art. 30 (1) a-g record of processing
activities, Art. 25 defaults, Art. 32 security, Art. 35 threshold analysis, Art. 44-46 third countries); the
measures are grouped by the seven protection goals of the Standard-Datenschutzmodell 3.1 of the German data
protection conference (DSK, 14 May 2024). Research and outline: datenschutzkonzept-gliederung.md.

build() gives plain data (strings, lists, dicts) for the page (templates/admin/privacy.html) and the Word file
(app/privacy_concept_docx.py), so both always say the same. Legal assessments (legal basis, transfers to third
countries, whether an impact assessment is needed) are proposals for the controller and the data protection officer
to confirm; the report says so."""
import os
import re
from urllib.parse import urlsplit

from flask import current_app

from app import storage
from app.lang import de_en
from app.timeutil import local_today

# the fields a site admin fills in (SiteSetting.key, at most 200 characters each): section 1, then appendix 1. The
# second line after the RWTH forms (record of processing activities, TOM list after Art. 32; comparison 2026-10-20,
# V2 T1-T5): department, contact persons, server site, information security officer, admins' duty and training,
# emergency plan, restore tests, encryption at rest, data processing agreements of the outside services
ORG_FIELDS = ("privacy_controller", "privacy_dpo", "privacy_authority", "privacy_breach", "privacy_review",
              "privacy_department", "privacy_contact_subject", "privacy_contact_tech", "privacy_isb", "privacy_site",
              "privacy_admin_duty", "privacy_emergency", "privacy_restore_test", "privacy_encryption",
              "privacy_avv_openai", "privacy_avv_slack", "privacy_avv_mail")
DPIA_FIELD = "privacy_dpia_coding"
FIELDS = ORG_FIELDS + (DPIA_FIELD,)
MAX_CHARS = 200


def field_labels():
    return {
        "privacy_controller": (de_en("Verantwortlicher (Name, Anschrift)", "Controller (name, address)"),
                               de_en("z. B. RWTH Aachen, Lehrstuhl …, Anschrift", "e.g. RWTH Aachen, chair …, address")),
        "privacy_dpo": (de_en("Datenschutzbeauftragte Person (Kontakt)", "Data protection officer (contact)"),
                        de_en("Name oder Stelle, E-Mail", "name or office, email")),
        "privacy_authority": (de_en("Zuständige Aufsichtsbehörde", "Competent supervisory authority"),
                              de_en("z. B. LDI NRW", "e.g. LDI NRW")),
        "privacy_breach": (de_en("Meldeweg bei Datenpannen", "How a data breach is reported"),
                           de_en("wer informiert wen, wie erreichbar; Meldung an die Behörde binnen 72 Stunden",
                                 "who tells whom, how to reach them; report to the authority within 72 hours")),
        "privacy_review": (de_en("Nächste Überprüfung des Konzepts", "Next review of this concept"),
                           de_en("z. B. 2027-04", "e.g. 2027-04")),
        "privacy_department": (de_en("Fachabteilung mit Organisationskennziffer", "Department with organisation code"),
                               de_en("z. B. Lehrstuhl …, Kennziffer …", "e.g. chair …, code …")),
        "privacy_contact_subject": (de_en("Fachliche Ansprechperson", "Contact person for the subject matter"),
                                    de_en("Name oder Funktion, E-Mail", "name or role, email")),
        "privacy_contact_tech": (de_en("Technische Ansprechperson", "Technical contact person"),
                                 de_en("Name oder Funktion, E-Mail", "name or role, email")),
        "privacy_isb": (de_en("Informationssicherheitsbeauftragte Person", "Information security officer"),
                        de_en("Name oder Stelle, E-Mail", "name or office, email")),
        "privacy_site": (de_en("Serverstandort und physische Sicherung", "Server site and physical protection"),
                         de_en("z. B. Rechenzentrum …, Zutritt nur mit Karte", "e.g. data centre …, access by card only")),
        "privacy_admin_duty": (de_en("Verpflichtung und Schulung der Admins", "Admins' duty of confidentiality and training"),
                               de_en("z. B. auf das Datengeheimnis verpflichtet am …, Schulung jährlich",
                                     "e.g. bound to data secrecy on …, training every year")),
        "privacy_emergency": (de_en("Notfallplan", "Emergency plan"),
                              de_en("wo er liegt, wer ihn auslöst", "where it is kept, who starts it")),
        "privacy_restore_test": (de_en("Letzter Wiederherstellungstest", "Last restore test"),
                                 de_en("Datum und Ergebnis einer vollständigen Wiederherstellung",
                                       "date and result of a complete restore")),
        "privacy_encryption": (de_en("Verschlüsselung von Datenträger und Datenbank", "Encryption of disk and database"),
                               de_en("z. B. Datenträger mit LUKS verschlüsselt; Sicherungen mit GPG",
                                     "e.g. disk encrypted with LUKS; backups with GPG")),
        "privacy_avv_openai": (de_en("Vertrag zur Auftragsverarbeitung mit OpenAI", "Data processing agreement with OpenAI"),
                               de_en("liegt vor seit …, Fundstelle", "in place since …, where it is kept")),
        "privacy_avv_slack": (de_en("Vertrag zur Auftragsverarbeitung mit Slack", "Data processing agreement with Slack"),
                              de_en("liegt vor seit …, Fundstelle", "in place since …, where it is kept")),
        "privacy_avv_mail": (de_en("Vertrag zur Auftragsverarbeitung mit dem Mail-Relay",
                                   "Data processing agreement with the mail relay"),
                             de_en("liegt vor seit …, Fundstelle; entfällt beim eigenen Relay",
                                   "in place since …, where it is kept; not needed for an own relay")),
        DPIA_FIELD: (de_en("Stellungnahme der datenschutzbeauftragten Person zur DSFA KI-Kodierhilfe",
                           "Statement of the data protection officer on the impact assessment of the AI coding help"),
                     de_en("Datum, Ergebnis, ggf. Auflagen", "date, result, conditions if any")),
    }


def org():
    """{key: {"value", "at", "by"}} of the fields above; empty value when not filled in."""
    from app.extensions import db
    from app.models import SiteSetting, User

    rows = {s.key: s for s in db.session.scalars(db.select(SiteSetting).where(SiteSetting.key.in_(FIELDS)))}
    out = {}
    for key in FIELDS:
        s = rows.get(key)
        who = db.session.get(User, s.changed_by_id) if s is not None and s.changed_by_id else None
        out[key] = {"value": s.value if s is not None else "", "at": s.changed_at if s is not None else None,
                    "by": who.display_name if who is not None else ""}
    return out


def save_org(form, user):
    """Store the fields from a form; returns how many changed. Longer texts are cut to MAX_CHARS."""
    from app.extensions import db
    from app.models import SiteSetting, utcnow

    changed = 0
    for key in FIELDS:
        if key not in form:
            continue
        value = re.sub(r"\s+", " ", form.get(key) or "").strip()[:MAX_CHARS]
        s = db.session.get(SiteSetting, key)
        if s is None:
            if not value:
                continue
            s = SiteSetting(key=key, value="")
            db.session.add(s)
        if s.value != value:
            s.value, s.changed_by_id, s.changed_at = value, user.id, utcnow()
            changed += 1
    return changed


def _host(url):
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _licence_text():
    try:
        with open(os.path.join(os.path.dirname(current_app.root_path), "licence.md"), encoding="utf-8") as f:  # storage: local
            return f.read()
    except OSError:
        return ""


def _own_access_state():
    """(in use?, words) of the own AI access, for everyone since 2026-10-10 (app/ai_access.py): how many people
    stored a key."""
    from app.extensions import db
    from app.models import AiAccess

    n = db.session.scalar(db.select(db.func.count(AiAccess.user_id))) or 0
    return n > 0, de_en("für alle; {n} Personen mit eigenem Schlüssel", "for everyone; {n} people with their own key", n=n)


def _feature_state(key):
    """(on anywhere?, words) of an experimental feature: for everyone, for persons, groups and organisations, or
    nobody; plus how often it is in use (a survey that uses it keeps it, app/experimental.py)."""
    from app import experimental

    if key not in experimental.KEYS:
        return False, ""
    o = experimental.overview(key)
    n, what = o["uses"]
    if o["everyone"]:
        text = de_en("an für alle", "on for everyone")
    elif o["people"] or o["groups"] or o["orgs"]:
        text = de_en("an für {p} Personen, {g} Gruppen und {k} Organisationen",
                     "on for {p} people, {g} groups and {k} organisations",
                     p=len(o["people"]), g=len(o["groups"]), k=len(o["orgs"]))
    else:
        text = de_en("für niemanden an", "on for nobody")
    if n:
        text += de_en("; genutzt in {n} {what}", "; used in {n} {what}", n=n, what=what)
    return bool(o["everyone"] or o["people"] or o["groups"] or o["orgs"] or n), text


def _on(flag, detail=""):
    word = de_en("an", "on") if flag else de_en("aus", "off")
    return (bool(flag), f"{word} ({detail})" if flag and detail else word)


def roles():
    """Groups of people and what each sees and does (never named persons)."""
    return [
        {"who": de_en("Admin der Plattform", "Site admin"),
         "how": de_en("ORCID iD in ADMIN_ORCIDS der Serverkonfiguration (gilt sofort, auch für Programmzugänge)",
                      "ORCID iD in ADMIN_ORCIDS of the server configuration (applies at once, also to program access)"),
         "sees": de_en("Alle Konten und Befragungen (ohne Antworten zu öffnen), Protokoll, KI-Nutzung aller Konten, Server; "
                       "kann Konten sperren und löschen, ihre Heimat-Organisation ändern (deren Admins verwalten sie dann) und "
                       "Befragungen plattformweit löschen; dieses Konzept.",
                       "All accounts and surveys (without opening answers), access log, AI usage, server; can lock "
                       "and delete accounts, change their home organisation (whose admins then manage them) and delete "
                       "surveys platform-wide; this concept.")},
        {"who": de_en("Forschende (Konto)", "Researcher (account)"),
         "how": de_en("Anmeldung mit ORCID, mit E-Mail und Passwort oder mit Passkey; Stufe je Befragungsart je Konto",
                      "sign-in with ORCID, with email and password or with a passkey; level per survey type per account"),
         "sees": de_en("Eigene Befragungen und solche, an denen sie beteiligt sind.",
                       "Their own surveys and those they take part in.")},
        {"who": de_en("Beteiligte mit Rolle „Verwalten“", "Member with role “Manage”"),
         "how": de_en("Rolle in einer Befragung (SurveyMember)", "role in a survey (SurveyMember)"),
         "sees": de_en("Alles der Befragung: Fragebogen, Rohdaten, Kontaktangaben, Einstellungen, Löschen.",
                       "Everything of the survey: questionnaire, raw data, contact data, settings, deletion.")},
        {"who": de_en("Beteiligte mit Rolle „Bearbeiten“", "Member with role “Edit”"),
         "how": de_en("Rolle in einer Befragung, auch über eine Arbeitsgruppe",
                      "role in a survey, also through a work group"),
         "sees": de_en("Fragebogen bearbeiten, Feld starten und stoppen, Rohdaten herunterladen.",
                       "Edit the questionnaire, start and stop fieldwork, download raw data.")},
        {"who": de_en("Beteiligte mit Rolle „Ansehen“", "Member with role “View”"),
         "how": de_en("Rolle in einer Befragung, auch über eine Arbeitsgruppe",
                      "role in a survey, also through a work group"),
         "sees": de_en("Fragebogen und Ergebnisse lesen, keine Rohdaten und keine Befragungsdatei; bei Interviewleitfäden "
                       "keine Interviews.",
                       "Read questionnaire and results, no raw data and no survey file; no interviews of an interview guide.")},
        {"who": de_en("Arbeitsgruppe (Leitung, Mitglieder)", "Work group (lead, members)"),
         "how": de_en("Gruppe erhält Ansehen oder Bearbeiten an einer Befragung, nie Verwalten",
                      "a group gets View or Edit on a survey, never Manage"),
         "sees": de_en("Wie die Rolle der Gruppe; Bearbeiten schließt Rohdaten ein.",
                       "As the group's role; Edit includes raw data.")},
        {"who": de_en("Admin einer Organisation", "Organisation admin"),
         "how": de_en("von Plattform-Admins ernannt (Administration > Organisationen), von Admins derselben Organisation "
                      "aus ihren Personen (Verwaltung > Personen, mit frischer Anmeldung) oder bei „Gruppe zur Organisation "
                      "machen“ aus der Leitung der Gruppe oder als neue Person, die über einen Gründungslink eines Plattform-Admins "
                      "ihre eigene Organisation anlegt; im Sicherheitsprotokoll",
                      "appointed by site admins (Administration > Organisations), by admins of the same organisation "
                      "among its people (Management > People, with a fresh sign-in) or from the group's lead when a group "
                      "is made an organisation, or as a new person who creates their own organisation through a site admin's "
                      "founding link; in the security log"),
         "sees": de_en("Unter „Verwaltung“ mit zweitem Faktor nach Passwort-Anmeldung: Personen der Organisation (Name, "
                       "ORCID iD, Heimat, Gruppen der Organisation, angelegt und zuletzt angemeldet, Zahl ihrer "
                       "Befragungen, laufenden und selbst angelegten Befragungen und echten Teilnahmen, nur in "
                       "Befragungen dieser Organisation); offene Einladungen (Name oder ORCID iD, Art, Datum, wer "
                       "eingeladen hat, Ende) und sie zurückziehen; Konten mit Heimat hier anlegen (ORCID iD oder Name und "
                       "E-Mail-Adresse mit Einmal-Link) oder Link für eine Person, mit dem sie sich mit ORCID oder mit E-Mail-Adresse und Passwort registriert; für Konten mit Heimat hier (außer denen anderer Admins der "
                       "Organisation und Konten mit Rollen außerhalb der Organisation, die ein Plattform-Admin verwaltet) "
                       "Nutzertyp, Laufzeit, "
                       "Befragungstypen (bis „Anlegen“), Sperre und Einmal-Link, höchstens im Rahmen der Organisation (der "
                       "Einmal-Link geht bei E-Mail-Versand nur an die Adresse des Kontos; ohne ihn wird er einmal angezeigt, nur "
                       "für Konten ohne Passwort: Anfragen „Passwort vergessen?“ von Konten mit Passwort beantworten "
                       "ohne E-Mail-Versand nur Plattform-Admins), und ohne "
                       "E-Mail-Versand die Anfragen „Passwort vergessen?“ von Konten ohne Passwort (Adresse und Zeitpunkt; "
                       "mit Einmal-Link oder „Erledigt“ beantwortet); "
                       "Gruppen der Organisation; Liste ihrer Befragungen mit Stand, Beteiligten und Zahl der "
                       "Teilnahmen. Bestehende Konten treten nur bei, wenn die Person eine Einladung selbst annimmt (ein Gast "
                       "bekommt die Organisation dabei als Heimat). Konten, die nur zu dieser Organisation gehören, zur Löschung vormerken (sofort "
                       "gesperrt, nach 30 Tagen gelöscht, bis dahin zurücknehmbar), dabei Befragungen und Designs, die "
                       "nur der Person gehören, an eine Person der Organisation übergeben oder mitlöschen; Personen, die "
                       "auch zu einer anderen Organisation gehören, aus Organisation und ihren Gruppen entfernen; Personen der "
                       "Organisation zu Admins machen und anderen Admins die Rechte entziehen (nicht die eigenen, nie dem "
                       "letzten Admin, nie einem Plattform-Admin). Nie "
                       "Inhalte oder Antworten von Befragungen und nie selbst übernehmen; Admins der Organisation löscht "
                       "ein Plattform-Admin.",
                       "Under “Management”, with a second factor after a password sign-in: the organisation's people "
                       "(name, ORCID iD, home, the organisation's groups, created and last signed in, number of their "
                       "surveys, running and self-created surveys and real participations, only in surveys of this "
                       "organisation); open invitations (name or ORCID iD, kind, date, who "
                       "invited, end) and withdrawing them; create accounts at home here (ORCID iD, or name and email address with a "
                       "one-time link) or a link for one person with which they register with ORCID or with an email address and a password; for accounts at home here (except those of other admins of the organisation and "
                       "accounts with roles beyond the organisation, which a site admin manages) "
                       "user type, period, survey "
                       "types (up to “Create”), block and one-time link, at most within the organisation's limits (with email "
                       "the one-time link goes only to the account's address; without it, it is shown once, only for "
                       "accounts without a password: without sending of email, requests “Forgot your password?” of "
                       "accounts with a password are answered by site admins only), and without "
                       "sending of email the requests “Forgot your password?” of accounts without a password (address "
                       "and time; answered with a one-time link or “Done”); its "
                       "groups; the list of its surveys with state, people involved and number of participations. Existing "
                       "accounts join only when the person accepts an invitation themselves (a guest gets the "
                       "organisation as home with it). Mark "
                       "accounts that belong to this organisation only for deletion (blocked at once, deleted after 30 days, until "
                       "then reversible), passing surveys and designs that belong to the person alone to a person of "
                       "the organisation or deleting them; remove people who also belong to another organisation from "
                       "it and its groups; make people of the organisation admins and take the rights of other admins back (not "
                       "one's own, never from the last admin, never from a site admin). Never content or answers of surveys and never receiving anything "
                       "themselves; admins of the organisation are deleted by a site admin.")},
        {"who": de_en("Gast", "Guest"),
         "how": de_en("Konto, das nur über eine persönliche Einladung in eine Befragung entstand",
                      "account that came in only by a personal invitation to a survey"),
         "sees": de_en("Nur die Befragungen, in die es eingeladen ist; legt nichts an, findet niemanden in der Suche.",
                       "Only the surveys it is invited to; creates nothing, finds nobody in the search.")},
        {"who": de_en("Alle angemeldeten Forschenden (Beispielbefragung)", "All signed-in researchers (example survey)"),
         "how": de_en("Plattform-Admins, die Verwalten an der Befragung haben, machen sie zur Beispielbefragung, mit "
                      "zweitem Faktor, wenn er eingeschaltet ist; im Zugriffsprotokoll; archiviert endet es",
                      "site admins who have Manage on the survey make it an example survey, with the second factor "
                      "when it is switched on; in the access log; archiving ends it"),
         "sees": de_en("Wie Ansehen, aber ohne Kommentare (auch nicht in deren Export und Bildern) und ohne die "
                       "Mitglieder von Gruppen; Namen der Beteiligten; eigene Kopie ohne Daten.",
                       "As View, but without comments (nor their export and images) and without the members of "
                       "groups; names of those involved; a copy of their own without data.")},
        {"who": de_en("Programm mit einem Programmzugang (Bereich „data:read“)", "Program with a program access "
                      "token (scope “data:read”)"),
         "how": de_en("Token von Beteiligten mit Bearbeiten oder Verwalten, solange sie die aktuellen "
                      "Nutzungsbedingungen angenommen haben; gespeichert nur als Hash",
                      "token of a member with Edit or Manage, as long as they have accepted the current terms of use; "
                      "stored as a hash only"),
         "sees": de_en("Rohdaten der Befragung als Datei; Codebuch und Ergebnistabellen (aggregiert).",
                       "The survey's raw data as a file; codebook and results tables (aggregated).")},
        {"who": de_en("Personen mit Dashboard- oder Quotenlink", "People with a dashboard or quota link"),
         "how": de_en("Öffentlicher Link mit Token", "public link with a token"),
         "sees": de_en("Nur zusammengefasste Zahlen, keine einzelnen Antworten.",
                       "Aggregated figures only, no single answers.")},
        {"who": de_en("Teilnehmende", "Participants"),
         "how": de_en("Ohne Konto, über den Teilnahmelink", "without an account, through the participation link"),
         "sees": de_en("Die eigene Teilnahme; Löschen, Beschwerde.", "Their own participation; deletion, complaint.")},
        {"who": de_en("Teilnehmende einer Live-Sitzung", "Participants of a live session"),
         "how": de_en("Geräte-Cookie, auf Wunsch Spitzname", "device cookie, a nickname if they wish"),
         "sees": de_en("Die eigenen Stimmen und die gezeigten Ergebnisse.", "Their own votes and the results shown.")},
        {"who": de_en("Interviewende ohne Konto (Interviewlink)", "Interviewers without an account (interviewer link)"),
         "how": de_en("Persönlicher Link für einen Leitfaden von Beteiligten mit Bearbeiten oder Verwalten; nur als Hash "
                      "gespeichert; befristet (Voreinstellung 90 Tage), höchstens drei Geräte, sperrbar",
                      "personal link for one guide from members with Edit or Manage; stored as a hash only; limited in "
                      "time (default 90 days), at most three devices, can be blocked"),
         "sees": de_en("Die eigenen Interviews: führen, aufnehmen, transkribieren, bis das Transkript als geprüft "
                       "übergeben ist. Nur mit dem Recht „sieht: alle Interviews“, das Beteiligte mit Bearbeiten oder "
                       "Verwalten je Link setzen (Voreinstellung: nur eigene), auch die Interviews anderer zum Lesen "
                       "(Notizen, Antworten, Transkript; keine Tonaufnahmen, nichts ändern), mit „und Ergebnisse“ "
                       "außerdem die Ergebnisseite des Leitfadens. Nie den Leitfaden bearbeiten, keine Exporte.",
                       "Their own interviews: conduct, record, transcribe, until the transcript is handed over as "
                       "checked. Only with the right “sees: all interviews”, set per link by members with Edit or Manage "
                       "(default: own only), also the interviews of others to read (notes, answers, transcript; no audio "
                       "recordings, no changes), with “and results” also the guide's results page. Never editing the "
                       "guide, no exports.")},
        {"who": de_en("Kodierende (Rolle „Kodieren“)", "Coders (role “Code”)"),
         "how": de_en("Von Beteiligten mit Bearbeiten oder Verwalten einer Auswertung des Leitfadens zugeordnet: als Person "
                      "oder Gruppe mit Konto, als Interviewende mit Interviewlink, dessen Recht „darf kodieren“ (eigene "
                      "oder alle Interviews; aus, bis es gesetzt wird) und Zuweisung zur Auswertung (ohne Konto: ein solcher Interviewlink ohne „darf Interviews führen“)",
                      "assigned to an analysis of the guide by members with Edit or Manage: as a person or group with an "
                      "account, as interviewers with an interviewer link with the right “may code” (own or all interviews; "
                      "off until set) and assigned to the analysis (without an account: such an interviewer link without “may "
                      "conduct interviews”)"),
         "sees": de_en("Die Transkripte der Interviews dieser einen Auswertung (je nach Einstellung alle oder nur die eigenen; "
                       "Interviewende ihre eigenen oder, mit dem Recht „alle“, alle der Auswertung, fremde nur zum Kodieren) und ihr "
                       "Kategoriensystem; ergänzen Kategorien und schlagen Änderungen "
                       "vor; nicht den Leitfaden, keine Aufnahmen, keine anderen Auswertungen; als Export nur den "
                       "Kodierleitfaden, Interviewende mit der Einstellung der Auswertung „dürfen auch Excel, CSV, .qdc "
                       "und .qdpx herunterladen“ (aus, bis das Team sie setzt) auch diese Dateien, beschränkt auf die "
                       "Interviews und Stellen, die sie sehen, mit „Kodierende 1, 2 …“ statt der Namen anderer, solange "
                       "„Namen ausblenden“ an ist (Voreinstellung).",
                       "The transcripts of the interviews of that one analysis (depending on the setting all or only their "
                       "own; interviewers their own or, with the right “all”, all of the analysis, those of others only for "
                       "coding) and its category system; add categories and propose changes; not "
                       "the guide, no recordings, no other analyses; as an export only the coding guide, interviewers with "
                       "the analysis's setting “may also download Excel, CSV, .qdc and .qdpx” (off until the team sets it) "
                       "these files too, limited to the interviews and passages they see, with “Coder 1, 2 …” instead of "
                       "the names of others while “hide names” is on (default).")},
        {"who": de_en("Lesende einer Auswertung (Rolle „Lesen“)", "Readers of an analysis (role “Read”)"),
         "how": de_en("Von Beteiligten mit Bearbeiten oder Verwalten einer Auswertung des Leitfadens zugeordnet, als Person "
                      "oder Gruppe mit Konto; die Rolle lässt sich je Mitglied zwischen „Kodieren“ und „Lesen“ umstellen",
                      "assigned to an analysis of the guide by members with Edit or Manage, as a person or group with an "
                      "account; the role can be switched per member between “Code” and “Read”"),
         "sees": de_en("Dasselbe wie Kodierende mit Konto: die Transkripte der Interviews dieser einen Auswertung (je nach "
                       "Einstellung alle oder nur die eigenen), die kodierten Stellen, das Kategoriensystem, die Übersichten "
                       "und die Memos. Ändern nichts: Der Server lehnt jede ändernde Anfrage ab (kein Kodieren, keine "
                       "Kategorien, Memos, Vorschläge, Fallzusammenfassungen, keine KI-Vorschläge). Nicht den Leitfaden, keine "
                       "Aufnahmen, keine anderen Auswertungen; als Export nur den Kodierleitfaden und das Diagramm des "
                       "Kategoriensystems.",
                       "The same as coders with an account: the transcripts of the interviews of that one analysis "
                       "(depending on the setting all or only their own), the coded passages, the category system, the "
                       "overviews and the memos. Change nothing: the server refuses every request that changes something "
                       "(no coding, no categories, memos, proposals, case summaries, no AI suggestions). Not the guide, no "
                       "recordings, no other analyses; as an export only the coding guide and the diagram of the category "
                       "system.")},
        {"who": de_en("Interviewte Personen", "Interviewees"),
         "how": de_en("Eingetragen von Forschenden; mit dem Teilnehmerbildschirm ein Link je Interview "
                      "für ein einziges eigenes Gerät, ohne Konto",
                      "entered by researchers; with the participant screen a link per interview for a "
                      "single device of their own, without an account"),
         "sees": de_en("Sonst nichts auf der Plattform; auf dem Teilnehmerbildschirm nur die Aufgabe, die die "
                       "Interviewenden gerade freigeben, und das eigene Ergebnis dazu; Löschung über die Forschenden.",
                       "Otherwise nothing on the platform; on the participant screen only the task the interviewers "
                       "release at that moment and their own result for it; deletion through the researchers.")},
        {"who": de_en("Testende (Vorschau, Telefonlink)", "Testers (preview, phone link)"),
         "how": de_en("Vorschau- oder Telefonlink der Befragung", "preview or phone link of the survey"),
         "sees": de_en("Den Fragebogen; schreiben Kommentare, auf Wunsch mit Bildschirmfoto.",
                       "The questionnaire; write comments, with a screenshot if they wish.")},
    ]


# Per activity in the order of activities(): a key for the installation (overlay), when it came into the platform and
# when it last changed, as far as the version history (from 2026-09-26) shows (comparison with the RWTH form, V1).
# A new activity or a change of one adds or updates its line here.
ACTIVITY_META = (
    ("accounts", "2026-09-26", "2026-10-20"), ("participation", "2026-09-26", "2026-10-20"),
    ("pool", "2026-10-04", "2026-10-15"), ("live", "2026-10-03", "2026-10-19"),
    ("interviews", "2026-10-04", "2026-12-12"), ("interviewer_links", "2026-10-15", "2026-11-05"),
    ("transcript_coding", "2026-10-27", "2026-11-18"),
    ("participant_screen", "2026-10-20", "2026-10-20"), ("diary", "2026-10-11", "2026-10-27"),
    ("invitations", "2026-09-26", "2026-10-20"), ("value_links", "2026-12-07", "2026-12-07"),
    ("paper", "2026-10-10", "2026-10-17"),
    ("comments", "2026-09-30", "2026-10-17"), ("feedback", "2026-09-27", "2026-10-16"),
    ("audit_log", "2026-10-04", "2026-10-19"), ("ai", "2026-10-01", "2026-10-20"),
    ("api", "2026-12-02", "2026-12-02"), ("agent", "2026-10-15", "2026-12-02"), ("archives", "2026-09-26", "2026-10-20"),
    ("operation", "2026-09-26", "2026-10-20"), ("updates", "2026-12-02", "2026-12-02"),
)


# Per activity what the RWTH form of the record asks beyond Art. 30 (1) (comparison with the templates 2026-10-20, points
# 2 and 3): the internal recipients by function, and transfers to third countries (the services of section 5 say
# where they are; "on here" is read from the configuration in activities()).
INTERNAL = {
    "accounts": ("Admins der Plattform (Konten, Freigaben); Admins von Organisationen für ihre Mitglieder",
                 "Platform admins (accounts, grants); organisation admins for their members"),
    "participation": ("Forschende der Befragung nach Rolle (Ansehen, Bearbeiten, Verwalten); Admins der Plattform sehen "
                      "keine Antworten", "Researchers of the survey by role (view, edit, manage); platform admins see "
                      "no answers"),
    "pool": ("Admins der Plattform (Reiter Konstrukte)", "Platform admins (tab Constructs)"),
    "live": ("Forschende der Abstimmung nach Rolle; Publikum sieht nur zusammengefasste Ergebnisse",
             "Researchers of the poll by role; the audience sees aggregated results only"),
    "interviews": ("Forschende des Leitfadens nach Rolle; Interviewende über ihren Link ihre Interviews, mit dem Recht "
                   "„sieht: alle Interviews“ auch die anderer zum Lesen",
                   "Researchers of the guide by role; interviewers through their link their interviews, with the right "
                   "“sees: all interviews” also those of others to read"),
    "interviewer_links": ("Forschende des Leitfadens; die Interviewenden selbst", "Researchers of the guide; the "
                          "interviewers themselves"),
    "transcript_coding": ("Forschende des Leitfadens mit Bearbeiten oder Verwalten; die Mitglieder der jeweiligen Auswertung",
                          "Researchers of the guide with Edit or Manage; the members of the respective analysis"),
    "participant_screen": ("Forschende des Leitfadens nach Rolle", "Researchers of the guide by role"),
    "diary": ("Forschende der Studie nach Rolle", "Researchers of the study by role"),
    "invitations": ("Forschende der Befragung mit Verwalten", "Researchers of the survey with Manage"),
    "value_links": ("Forschende der Befragung mit Bearbeiten oder Verwalten; je Person nur ihre eigene Zahl und die "
                    "Summe ihrer Gruppe", "Researchers of the survey with Edit or Manage; each person only their own "
                    "number and the sum of their group"),
    "paper": ("Forschende der Befragung nach Rolle", "Researchers of the survey by role"),
    "comments": ("Beteiligte der Befragung und eingeladene Testende", "Members of the survey and invited testers"),
    "feedback": ("Admins der Plattform", "Platform admins"),
    "audit_log": ("Admins der Plattform; je Befragung deren Verwaltende", "Platform admins; per survey its managers"),
    "ai": ("Die Person, die die Funktion nutzt; Admins sehen die Zahl der Aufrufe", "The person using the feature; "
           "admins see the number of calls"),
    "api": ("Die Person, der das Token gehört; die Admins der Plattform sehen das Zugriffsprotokoll",
            "The person who owns the token; the platform admins see the access log"),
    "agent": ("Die Person, der der Zugang gehört", "The person who owns the access"),
    "archives": ("Forschende der Befragung, die ablegen", "Researchers of the survey who deposit"),
    "operation": ("Admins des Servers (Betrieb, Sicherungen)", "Server admins (operation, backups)"),
    "updates": ("Admins der Plattform (Administration > Server)", "Platform admins (Administration > Server)"),
}
# third countries per activity: (services in the USA it may use, the switch that turns them on)
THIRD = {
    "accounts": (("ORCID", "ORCID_CLIENT_ID"), ("Slack", "SLACK_WEBHOOK_URL")),
    "participation": (("OpenAI", "OPENAI_API_KEY"),),
    "interviews": (("OpenAI", "OPENAI_API_KEY"),),
    "diary": (("Google Play", None), ("App Store", "DIARY_IOS_APP_URL")),
    "feedback": (("Slack", "SLACK_WEBHOOK_URL"),),
    "ai": (("OpenAI", "OPENAI_API_KEY"),),
}


# third countries the researchers choose themselves: no switch of this server
CHOSEN_THIRD = {
    "agent": ("Möglich: der KI-Anbieter, den Forschende für ihren KI-Agenten wählen (oft in den USA); mit Antworttexten "
              "und Transkripten nur mit dem Bereich texts:ai und nur bei Befragungen, deren Teilnehmende darüber "
              "informiert sind. Verantwortlich sind die Forschenden (Nutzungsbedingungen Abschnitt 6).",
              "Possible: the AI provider researchers choose for their AI agent (often in the USA); with answer texts "
              "and transcripts only with the scope texts:ai and only for surveys whose participants were told. The "
              "researchers are responsible (terms of use section 6)."),
}


def _third_country(key):
    """The answer to "Übermittlung in ein Drittland" for one activity, from THIRD and the switches of this server."""
    if key in CHOSEN_THIRD:
        return de_en(*CHOSEN_THIRD[key])
    c = current_app.config
    on = [name for name, switch in THIRD.get(key, ()) if switch is None or c.get(switch)]
    if not on:
        return de_en("Findet nicht statt und ist nicht geplant (auf diesem Server).",
                     "Does not take place and is not planned (on this server).")
    return de_en("Findet statt: {names} (USA), Grundlage siehe Abschnitt 5.",
                 "Takes place: {names} (USA), basis see section 5.", names=", ".join(on))


def overlay():
    """What the installation adds to this concept (INSTANCE_OVERLAY/privacy_concept.json, instance_overlay/README.md):
    {"activities": {key: {"catalog": text, "basis": text}}}, a text either a string or {"de": …, "en": …}. The public
    code names no operator, so catalogue names and the legal bases of a particular body come from there. {} without
    one or when it cannot be read."""
    import json

    folder = current_app.config.get("INSTANCE_OVERLAY") or ""
    path = os.path.join(folder, "privacy_concept.json")
    if not folder or not storage.isfile(path):
        return {}
    try:
        with storage.open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        current_app.logger.warning("privacy_concept: %s could not be read", path)
        return {}
    return data if isinstance(data, dict) else {}


def _text(value):
    """A text of the overlay: a string, or German and English."""
    if isinstance(value, dict):
        return de_en(str(value.get("de") or value.get("en") or ""), str(value.get("en") or value.get("de") or ""))
    return str(value or "")


def activities():
    """The record of processing activities (Art. 30 (1) a-g): one entry per activity, numbered, with the dates of
    ACTIVITY_META and what the installation adds (catalogue name, its legal basis; overlay())."""
    from app import brand
    from app.privacy_activities import _activities

    own = overlay().get("activities") or {}
    rows = _activities()
    procedure = f"{brand.name()} ({brand.public_base()})"
    for n, (row, (key, since, changed)) in enumerate(zip(rows, ACTIVITY_META), start=1):
        extra = own.get(key) if isinstance(own.get(key), dict) else {}
        row.update(no=n, key=key, since=since, changed=changed, catalog=_text(extra.get("catalog")),
                   own_basis=_text(extra.get("basis")), procedure=procedure,
                   internal=de_en(*INTERNAL[key]), third_country=_third_country(key))
    return rows


# which field of section 1 holds the data processing agreement of a service (T5); the others need none or have their own
AVV_FIELD = {"OpenAI": "privacy_avv_openai", "Slack": "privacy_avv_slack", "SMTP": "privacy_avv_mail"}


def _avv(row, org_values):
    """The entry on the data processing agreement of a service row, "" for services that need none recorded here."""
    for word, key in AVV_FIELD.items():
        if word in row["name"] or word in row.get("words", ()):
            return org_values[key]["value"] or de_en("offen", "open")
    return ""


def services(org_values=None):
    """Outside services: what goes there, who triggers it, the switch, whether it is on here, the country, and the
    data processing agreement where section 1 records it (org_values: org(); None reads it)."""
    rows = _services()
    org_values = org_values or org()
    for row in rows:
        row["avv"] = _avv(row, org_values)
    return rows


def _services():
    from app import mail, notify

    c = current_app.config
    slack_full = notify.full()  # what goes to Slack, chosen on this page (short by default)
    ai_on = bool(c.get("OPENAI_API_KEY"))
    coding_on, coding_text = _feature_state("coding")
    usa = de_en("USA: Grundlage (Angemessenheitsbeschluss Art. 45 oder Garantien Art. 46) im Vertrag festhalten",
                "USA: record the basis (adequacy decision Art. 45 or safeguards Art. 46) in the contract")
    rows = [
        {"name": "OpenAI (" + de_en("Text", "text") + ")", "words": ("OpenAI",),
         "data": de_en("Eingaben der Forschenden und Admins für Texte, Übersetzungen, Prüfungen, AInstein; keine "
                       "Antworten von Teilnehmenden.", "Input of researchers and admins for texts, translations, reviews, "
                       "AInstein; no participants' answers."),
         "who": de_en("Forschende, Admins", "Researchers, admins"), "switch": "OPENAI_API_KEY",
         "state": _on(ai_on, c.get("OPENAI_TEXT_MODEL", "")), "where": usa},
        {"name": "OpenAI (" + de_en("Bilder", "images") + ")", "words": ("OpenAI",),
         "data": de_en("Bildbeschreibungen der Forschenden.", "Image prompts of the researchers."),
         "who": de_en("Forschende", "Researchers"), "switch": "OPENAI_API_KEY",
         "state": _on(ai_on, c.get("OPENAI_IMAGE_MODEL", "")), "where": usa},
        {"name": de_en("KI-Kodierhilfe (nur eigener KI-Zugang)", "AI coding help (own AI access only)"),
         "words": ("Kategorisieren",),
         "data": de_en("Freitextantworten von Teilnehmenden: nur echte Teilnahmen, höchstens 150 je Aufruf, je 300 "
                       "Zeichen; nur über den eigenen KI-Zugang der Forschenden (z. B. KI:connect.nrw), nie über den "
                       "Schlüssel der Plattform (seit 2026-10-21); erst nachdem die Person, der die Befragung gehört, oder "
                       "ein Admin der Befragung für diesen Empfänger bestätigt hat, dass die Teilnehmenden informiert sind.",
                       "Participants' free-text answers: real participations only, at most 150 per call, 300 characters "
                       "each; only over the researchers' own AI access (e.g. KI:connect.nrw), never over the platform's key "
                       "(since 2026-10-21); only after the owner or an admin of the survey confirmed for this recipient "
                       "that the participants were told."),
         "who": de_en("Forschende", "Researchers"), "switch": de_en("eigener KI-Zugang und experimentell „coding“",
                                                                    "own AI access and experimental “coding”"),
         "state": (coding_on, coding_text),
         "where": de_en("je nach Anbieter des eigenen Zugangs (KI:connect.nrw: Deutschland)",
                        "depending on the provider of the own access (KI:connect.nrw: Germany)")},
    ]
    # the own AI access (app/ai_access.py; eigener-ki-schluessel-konzept.md), for everyone since 2026-10-10
    own_on, own_text = _own_access_state()
    rows.append({"name": de_en("Eigener KI-Zugang (z. B. KI:connect.nrw)", "Own AI access (e.g. KI:connect.nrw)"),
                 "words": ("KI:connect", "KI-Zugang", "eigenen KI-Schlüssel", "eigener KI-Schlüssel"),
                 "data": de_en("Alle Textaufrufe der Person mit eigenem Zugang (auch Antworttexte der KI-Kodierhilfe und, "
                               "wo eine Auswertung KI-Vorschläge erlaubt, Abschnitte geprüfter Interviewtranskripte, "
                               "E-Mail-Adressen, Webadressen und Telefonnummern maskiert, ebenso der Name der interviewenden Person und die Namen, "
                               "die das Team dafür in der Auswertung einträgt (diese Liste liegt bei der Auswertung und geht mit ihr), "
                               "mit dem Kategoriensystem sowie kodierte Stellen für Vorschläge zu Fallzusammenfassungen) "
                               "gehen über deren Schlüssel, Kontingent und Bedingungen an KI:connect.nrw, OpenAI oder "
                               "eine selbst eingetragene Adresse; Bilder weiter über den Schlüssel der Installation. "
                               "Der Schlüssel ist verschlüsselt gespeichert und wird nie wieder angezeigt.",
                               "All text calls of a person with their own access (also answer texts of the AI coding "
                               "help and, where an analysis allows AI suggestions, sections of checked interview "
                               "transcripts, email addresses, web addresses and phone numbers masked, as are the interviewer's name and the "
                               "names the team lists for this in the analysis (the list is kept with the analysis and goes with it), "
                               "with the category system and coded passages for suggested case summaries) go over their key, quota and terms to KI:connect.nrw, OpenAI or an address they "
                               "typed; images keep using the installation's key. The key is stored encrypted and "
                               "never shown again."),
                 "who": de_en("Forschende", "Researchers"), "switch": de_en("Konto › KI-Nutzung, für alle",
                                                                             "Account › AI usage, for everyone"),
                 "state": (own_on, own_text),
                 "where": de_en("Je nach Anbieter; KI:connect.nrw: Deutschland. Für Antworttexte ist der Anbieter "
                                "Auftragsverarbeiter der Forschenden.", "Depends on the provider; KI:connect.nrw: "
                                "Germany. For answer texts the provider is a processor of the researchers.")})
    # the KI-Chat for participants (app/ai_chat.py; ki-assistent-tagebuch-konzept.md, 2026-10-23)
    chat_on, chat_text = _feature_state("ai_chat")
    rows.append({"name": de_en("KI-Chat für Teilnehmende (Modellzugang der Befragung)",
                               "AI chat for participants (the survey's model access)"),
                 "words": ("KI-Chat",),
                 "data": de_en("Die Nachrichten der Teilnehmenden im KI-Chat mit dem bisherigen Gespräch und den "
                               "Anweisungen der Forschenden; E-Mail-, Webadressen und Telefonnummern vorher maskiert, "
                               "keine Kennung der Teilnahme. Nur über den Modellzugang, den die Befragung selbst einträgt "
                               "(Anbieter, Adresse, Schlüssel, Modell), nie über den Schlüssel der Plattform oder einen "
                               "persönlichen Zugang; die Einwilligung nennt ihn, Teilnehmende stimmen mit eigenem "
                               "Häkchen zu. Gespeichert werden alle Nachrichten beider Seiten auf dem Server der "
                               "Plattform, gelöscht mit der Teilnahme.",
                               "Participants' messages in the AI chat with the conversation so far and the researchers' "
                               "instructions; email and web addresses and phone numbers masked first, no identifier of "
                               "the participation. Only over the model access the survey enters itself (provider, address, "
                               "key, model), never over the platform's key or a personal access; the consent names it, "
                               "participants agree with a tick of its own. All messages of both sides are stored on the "
                               "platform's server and deleted with the participation."),
                 "who": de_en("Teilnehmende", "Participants"),
                 "switch": de_en("experimentell „ai_chat“, Modellzugang je Befragung", "experimental “ai_chat”, model access per survey"),
                 "state": (chat_on, chat_text),
                 "where": de_en("Je nach Anbieter des Zugangs der Befragung (KI:connect.nrw: Deutschland); der Anbieter "
                                "ist Auftragsverarbeiter der Forschenden, die einen Vertrag mit ihm brauchen.",
                                "Depends on the provider of the survey's access (KI:connect.nrw: Germany); the provider "
                                "is a processor of the researchers, who need a contract with it.")})
    _data_on, agent_text = _feature_state("agent")
    rows.append({"name": de_en("KI-Agent der Forschenden (MCP)", "Researchers' AI agent (MCP)"),
                 "words": ("KI-Agenten-Schnittstelle",),
                 "data": de_en("Aufbau und Texte der Fragebögen, die das Token erreicht (ohne Antworten und ohne "
                               "lizenzpflichtige Wortlaute); in Entwürfen Änderungen des Agenten. Der Agent der Person ruft "
                               "ab; die Plattform schickt von sich aus nichts an ein Modell, nur beim Erzeugen eines Bildes "
                               "den Bild-Prompt an den Bilddienst der Plattform, wie der Knopf im Editor. Mit dem Bereich texts:ai "
                               "(experimentell) auch offene Antworten und geprüfte Transkripte, geschwärzt, wo die "
                               "Teilnehmenden informiert sind.",
                               "Structure and texts of the questionnaires the token reaches (without answers and without "
                               "licensed wordings); in drafts the agent's changes. The person's agent fetches; the "
                               "platform sends nothing to a model on its own, only the image prompt to the platform's "
                               "image service when an image is generated, as the button in the editor does. With the scope "
                               "texts:ai (experimental) also open answers and checked transcripts, masked, where the "
                               "participants were told."),
                 "who": de_en("Forschende (ihr Agent)", "Researchers (their agent)"),
                 "switch": de_en("für alle, Token auf „Konto › Verbindungen“; Antworttexte nur mit experimentell „agent“ "
                                 "und dem Bereich texts:ai", "for everyone, token on “Account › Connections”; answer "
                                 "texts only with experimental “agent” and the scope texts:ai"),
                 # the interface is on for everyone; the words name where the coding help (texts:ai) is on
                 "state": (True, de_en("an für alle; Kodierhilfe mit Antworttexten: {t}",
                                       "on for everyone; coding help with answer texts: {t}", t=agent_text or "-")),
                 "where": de_en("Je nach Wahl der Person; in ihrer Verantwortung (Nutzungsbedingungen Abschnitt 6)",
                                "Depends on the person's choice; under their responsibility (terms of use section 6)")})
    transcribe = c.get("TRANSCRIBE_URL", "")
    mail_on = mail.enabled()
    ws_on, ws_text = _feature_state("webservice")
    rows += [
        {"name": de_en("Transkription (Transkriptionsserver)", "Transcription (transcription server)"), "words": ("Transkription", "Cohere", "Whisper"),
         "data": de_en("Tonaufnahmen von Interviews, Titel des Leitfadens und Namen der Blöcke.",
                       "Audio recordings of interviews, title of the guide and names of the blocks."),
         "who": de_en("Forschende", "Researchers"), "switch": "TRANSCRIBE_URL",
         "state": _on(transcribe, _host(transcribe)),
         "where": de_en("Server des Betreibers oder in seinem Auftrag", "Server of the provider or run on its behalf") +
                  de_en(". Bei einer vorübergehenden Störung (Dienst nicht erreichbar, Serverfehler, Neustart) sendet die App den betroffenen Aufnahmeteil nach einer Pause bis zu viermal erneut an denselben Dienst; fertige Teile werden nicht noch einmal gesendet",
                        ". On a temporary disruption (service unreachable, server error, restart) the app sends the affected recording part to the same service again after a pause, up to four times; completed parts are not sent again") +
                  (de_en(". Lokaler Transkriptionsdienst (Modelle Cohere Transcribe 2 über CrispASR, Sprecherzuordnung mit pyannote Community-1, alles auf dem Server ohne Netzzugang): temporäres Audio, eine daraus dekodierte Arbeitsdatei für die Dauer der Transkription und Zwischentranskripte abgeschlossener Verarbeitungsphasen im privaten Auftragsverzeichnis, ausschließlich zur Wiederaufnahme desselben Auftrags mit denselben Einstellungen. Löschung bei Abschluss, endgültigem Fehler, Abbruch oder nach höchstens 24 Stunden; fertige Ergebnisse eine Stunde. Nach einem Verarbeitungsfehler mit vorhandenem Zwischenstand erfolgt höchstens ein automatischer Wiederholungsversuch, nicht bei Speicher- oder Zeitlimit. Bereinigung bei laufendem Dienst oder beim nächsten Start. Sprecherlabels erkennen keine Namen oder Rollen.",
                         ". Local transcription service (models Cohere Transcribe 2 through CrispASR, speaker assignment with pyannote Community-1, all on the server without network access): temporary audio, a working file decoded from it for the duration of the transcription and intermediate transcripts of completed processing phases in the private job directory, solely to resume the same job with the same settings. Deleted on completion, terminal failure, cancellation or after at most 24 hours; finished results one hour. A processing failure with an existing checkpoint triggers at most one automatic retry, except for memory or time limits. Cleanup while running or on next start. Speaker labels identify no names or roles.") if c.get("TRANSCRIBE_JOBS") else "") +
                  (de_en(" Jeder Auftrag lädt die Modelle neu; der Dienst hält zwischen Aufträgen weder Audio noch Transkripte vor. Titel und Themenblöcke des Leitfadens werden mitgeschickt, vom Modell aber nicht verwendet. Bearbeitungsberechtigte sehen Verarbeitungsphase, Queue-Platz, fertige Aufnahmeteile und eine ungefähre Restzeit. Dafür speichert der Dienst Audiodauer, Phasenstart und abgeschlossene Phasenlaufzeiten nur im temporären Auftrag sowie zusammengefasste Laufzeitwerte je Modell, Sprache, Verarbeitungsoption und Phase, die nach sieben Tagen ohne neue Messung gelöscht werden; diese enthalten keine Auftragskennungen, Prompts oder Transkripte und werden nicht auf der öffentlichen Statusseite gezeigt.",
                         " Every job loads the models afresh; the service keeps neither audio nor transcripts between jobs. The title and themes of the guide are sent along but not used by the model. Editors can see processing phase, queue position, completed recording parts and approximate time remaining. For this purpose the service stores audio duration, phase start and completed phase timings only in the temporary job, and aggregated timings by model, language, processing options and phase, deleted after seven days without a new measurement; these contain no job identifiers, prompts or transcripts and are not shown on the public status page.") if c.get("TRANSCRIBE_JOBS") else "")},
        {"name": "ORCID", "words": ("ORCID",),
         "data": de_en("Anmeldung (Weiterleitung des Browsers), Abfrage öffentlicher Profile zu ORCID iDs.",
                       "Sign-in (browser redirect), lookups of public profiles for ORCID iDs."),
         "who": de_en("Forschende, Admins", "Researchers, admins"), "switch": "ORCID_CLIENT_ID",
         "state": _on(c.get("ORCID_CLIENT_ID")), "where": usa},
        {"name": "Zenodo", "words": ("Zenodo",),
         "data": de_en("Exportierte Daten und Metadaten nach Wahl der Forschenden.",
                       "Exported data and metadata as chosen by the researchers."),
         "who": de_en("Forschende", "Researchers"), "switch": "ZENODO_CLIENT_ID",
         "state": _on(c.get("ZENODO_CLIENT_ID") or c.get("ZENODO_SANDBOX_CLIENT_ID")),
         "where": de_en("EU (CERN, Schweiz/Frankreich)", "EU (CERN, Switzerland/France)")},
        {"name": "Coscine (RWTH)", "words": ("Coscine",),
         "data": de_en("Datenpakete, Präregistrierungen, Fassungen von Leitfäden mit Metadaten; beim Anlegen eines Projekts "
                       "aus Askurious Name, Beschreibung und Projektleitung, wie die Forschenden sie eintragen; bei einer "
                       "Einladung ins Coscine-Projekt Anmelde-E-Mail-Adresse und Rolle der einzeln angekreuzten "
                       "Mitforschenden; bei einer Veröffentlichungsanfrage die Nachricht an den Dienst; Bilder, Tabellen, Video, Ton und Befragungsdateien, "
                       "die Forschende aus Coscine in eine Befragung holen, kommen von dort (Kopie); "
                       "persönliches Token (auch "
                       "zur Prüfung, ob es noch gilt: auf „Konto › Verbindungen“ und, solange eine automatische Ablage damit läuft, "
                       "einmal am Tag).",
                       "Data packages, pre-registrations, revisions of guides with metadata; when a project is created "
                       "from Askurious its name, description and principal investigator as the researchers enter them; "
                       "for an invitation into the Coscine project the sign-in email address and role of the co-researchers "
                       "ticked one by one; for a publication request the message to the service; images, tables, video, sound and survey files researchers "
                       "take from Coscine into a survey come from there (a copy); "
                       "personal token (also to check "
                       "whether it is still valid: on “Account › Connections” and, while an automatic upload runs with it, once a day)."),
         "who": de_en("Forschende", "Researchers"), "switch": de_en("für alle, Token je Person", "for everyone, token per person"),
         "state": _on(True), "where": de_en("Deutschland", "Germany")},
        {"name": de_en("Google Play und Android System WebView (App)", "Google Play and Android System WebView (app)"),
         "words": ("Google Play",),
         # the WebView's own requests to Google (askurious-android README, "The WebView and Google"; audit 2026-10-18,
         # AND-10): not sent by the platform or the app's code, so no transfer of the operator
         "data": de_en("Keine Daten der Plattform: Teilnehmende laden die App für Tagebuchstudien dort selbst; die App "
                       "sendet nur an die Teilnahmeadresse. Die Fragebögen laufen in Android System WebView (von Google); "
                       "die WebView fragt von sich aus Safe Browsing (verkürzte Prüfwerte der Adressen) und, solange auf "
                       "dem Telefon ein Autofill-Dienst eingeschaltet ist, Autofill-Vorhersagen über "
                       "content-autofill.googleapis.com ab (Kennwerte des Formulars, keine Antworten, IP-Adresse des "
                       "Telefons). Die Nutzungsstatistik der WebView ist abgeschaltet, die Fragebögen sind vom Autofill "
                       "ausgenommen; die Vorhersage-Anfragen lässt die WebView nicht abschalten.",
                       "No data of the platform: participants download the app for diary surveys there themselves; the "
                       "app only sends to the participants' address. The questionnaires run in Android System WebView "
                       "(by Google); on its own the WebView queries Safe Browsing (shortened hashes of the addresses) and, "
                       "while an autofill service is switched on on the phone, autofill predictions through "
                       "content-autofill.googleapis.com (characteristics of the form, no answers, the phone's IP "
                       "address). The WebView's usage statistics are switched off and the questionnaires are excluded "
                       "from autofill; the WebView offers no way to switch the prediction requests off."),
         "who": de_en("Teilnehmende", "Participants"), "switch": de_en("für alle", "for everyone"),
         "state": _on(True), "where": usa},
        # the iOS app (askurious-diary-ios README): only once it has an App Store entry
        {"name": de_en("App Store und Webansicht von iOS (App)", "App Store and the web view of iOS (app)"),
         "words": ("App Store",),
         "data": de_en("Keine Daten der Plattform: Teilnehmende laden die App für Tagebuchstudien dort selbst; die App "
                       "sendet nur an die Teilnahmeadresse und nutzt keinen Push-Dienst. Die Fragebögen laufen in der "
                       "Webansicht von iOS; die Warnung vor betrügerischen Seiten ist abgeschaltet, sodass keine "
                       "Adresse an einen Prüfdienst geht.",
                       "No data of the platform: participants download the app for diary surveys there themselves; the "
                       "app only sends to the participants' address and uses no push service. The questionnaires run in "
                       "the web view of iOS; the warning about fraudulent websites is switched off, so that no address "
                       "goes to a checking service."),
         "who": de_en("Teilnehmende", "Participants"), "switch": "DIARY_IOS_APP_URL",
         "state": _on(bool(c.get("DIARY_IOS_APP_URL"))), "where": usa},
        {"name": de_en("E-Mail (SMTP-Relay)", "Email (SMTP relay)"), "words": ("E-Mail", "Mail"),
         "data": de_en("Empfängeradressen und Inhalt von Einladungen und Kontonachrichten.",
                       "Recipient addresses and content of invitations and account messages."),
         "who": de_en("Forschende, Admins, System", "Researchers, admins, system"), "switch": "MAIL_HOST, MAIL_FROM",
         "state": _on(mail_on, _host("smtp://" + (c.get("MAIL_HOST") or ""))),
         "where": de_en("Je nach Relay", "Depends on the relay")},
        {"name": "Slack", "words": ("Slack",),
         "data": de_en("Hinweise auf Beschwerden und Fehlermeldungen, Neuanmeldungen, neue Organisationen, Bitten um neues Passwort, "
                       "Warnungen zu Admin-Konten und Befragungen. Knapp (Voreinstellung, Administration › Server): "
                       "nur Kontonummer, Befragungscode und Link. Ausführlich: dazu Name, Organisation, Befragungstitel "
                       "und ein Auszug von Fehlermeldungen; Beschwerden von Teilnehmenden bleiben knapp." + (" Gewählt: ausführlich." if slack_full else " Gewählt: knapp."),
                       "Notices of complaints and error reports, new registrations, new organisations, requests for a new password, "
                       "warnings about admin accounts and surveys. Short (default, Administration › Server): "
                       "only account number, survey code and link. Detailed: also name, organisation, survey title and "
                       "an excerpt of error reports; complaints of participants stay short." + (" Chosen: detailed." if slack_full else " Chosen: short.")),
         "who": de_en("System", "System"), "switch": "SLACK_WEBHOOK_URL",
         "state": _on(c.get("SLACK_WEBHOOK_URL")), "where": usa},
        {"name": de_en("Zeitstempeldienst (DFN)", "Time-stamp service (DFN)"), "words": (),  # hashes only
         "data": de_en("Nur Hashwerte der Siegelkette und Präregistrierung; mit SEAL_MERKLE je Runde nur die Wurzel "
                       "eines Merkle-Baums über alle Ketten, die Pfade dazu sind verblendet.",
                       "Only hash values of the seal chain and pre-registration; with SEAL_MERKLE only the root of a "
                       "Merkle tree over all chains per round, the paths to it are blinded."),
         "who": de_en("System", "System"), "switch": "TSA_URL",
         "state": _on(c.get("TSA_URL"), _host(c.get("TSA_URL") or "")), "where": de_en("Deutschland", "Germany")},
        {"name": de_en("Rechenknecht (zweiter Rechner)", "Compute node (second machine)"), "words": ("Rechenknecht",),
         "data": de_en("Modelldaten für HB- und Latent-Class-Schätzungen und die Suche nach Wechselwirkungen, "
                       "pseudonymisiert (Teilnahmen als 1, 2, 3 …); "
                       "für Strukturgleichungs- und Längsschnittmodelle, Bootstraps und Simulationen nur Zahlen ohne "
                       "Kennungen; signiert.",
                       "Model input for HB and latent class estimations and the search for interactions, pseudonymised "
                       "(participations as 1, 2, 3 …); "
                       "for structural equation and longitudinal models, bootstraps and simulations numbers only, "
                       "without identifiers; signed."),
         "who": de_en("System, auf Anstoß der Forschenden", "System, started by researchers"), "switch": "COMPUTE_URL",
         "state": _on(c.get("COMPUTE_URL"), _host(c.get("COMPUTE_URL") or "")),
         "where": de_en("Rechner des Betreibers", "Machine of the provider")},
        {"name": de_en("Web Service im Ablauf", "Web service in the flow"), "words": ("Web Service", "Schnittstelle"),
         "data": de_en("Frühere Antworten oder URL-Parameter, die die Forschenden in die Adresse einsetzen.",
                       "Earlier answers or URL parameters that the researchers put into the address."),
         "who": de_en("Teilnehmende (beim Durchlaufen)", "Participants (when passing)"),
         "switch": de_en("experimentell „webservice“", "experimental “webservice”"), "state": (ws_on, ws_text),
         "where": de_en("Je nach Adresse der Forschenden", "Depends on the researchers' address")},
        {"name": de_en("Externer Abschnitt, Panel-Rückleitung", "External section, panel redirect"),
         "words": ("Panel", "extern"),
         "data": de_en("Über den Browser: Rückweg-Link (verschlüsselt), Panel-Kennung aus dem Link, Status, Quotenzelle; "
                       "zurück nur die vereinbarten Werte.", "Through the browser: return link (encrypted), panel id from "
                       "the link, status, quota cell; only the declared values come back."),
         "who": de_en("Teilnehmende", "Participants"), "switch": de_en("je Befragung", "per survey"),
         "state": (True, de_en("je Befragung", "per survey")),
         "where": de_en("Je nach Web-App oder Panel", "Depends on the web app or panel")},
        {"name": de_en("Kartenkacheln und Ortssuche", "Map tiles and place search"),
         "words": ("OpenStreetMap", "Karte"),
         "data": de_en("Der Browser lädt Kartenbilder und sucht Orte: IP-Adresse, Kartenausschnitt, Suchtext.",
                       "The browser loads map images and searches places: IP address, map section, search text."),
         "who": de_en("Teilnehmende und Forschende bei Karten-Elementen", "Participants and researchers with map elements"),
         "switch": "MAP_TILE_URL, MAP_SEARCH_URL",
         "state": _on(c.get("MAP_TILE_URL"), ", ".join(h for h in (_host(c.get("MAP_TILE_URL") or ""),
                                                                    _host(c.get("MAP_SEARCH_URL") or "")) if h)),
         "where": de_en("Je nach Kartendienst; Voreinstellung OpenStreetMap Foundation (Vereinigtes Königreich)",
                        "Depends on the map service; default OpenStreetMap Foundation (United Kingdom)")},
        {"name": "doi.org / Crossref", "words": (),
         "data": de_en("Nur DOIs von Quellen, keine personenbezogenen Daten.", "Only DOIs of sources, no personal data."),
         "who": de_en("Forschende, Admins", "Researchers, admins"), "switch": "—",
         "state": (True, de_en("an", "on")), "where": de_en("Entfällt", "Not applicable")},
        # the server downloads the construct catalogue (app/construct_sync.py): two files, nothing about people
        {"name": de_en("Konstrukt-Katalog (GitHub)", "Construct catalogue (GitHub)"), "words": ("GitHub",),
         "data": de_en("Der Server lädt nachts und auf „Jetzt abgleichen“ zwei Dateien (Manifest und Signatur des "
                       "Katalogs askurious-constructs); dabei sieht GitHub nur die IP-Adresse des Servers. Es werden keine "
                       "personenbezogenen Daten gesendet. Wer abgleicht, wird nicht gespeichert.",
                       "At night and on “Sync now” the server downloads two files (manifest and signature of the "
                       "catalogue askurious-constructs); GitHub sees only the server's IP address. No personal data is "
                       "sent. Who syncs is not stored."),
         "who": de_en("Server (Admins)", "Server (admins)"), "switch": "CONSTRUCTS_SOURCE",
         "state": _on((c.get("CONSTRUCTS_SOURCE") or "").strip().lower() != "off",
                      (c.get("CONSTRUCTS_SOURCE") or "").strip() or "GitHub"),
         "where": usa},
        # the update service on the Docker server asks for the platform's releases (deploy/docker/update_service.py)
        {"name": de_en("Release-Abfrage der Plattform (GitHub)", "Release check of the platform (GitHub)"),
         "words": ("Release", "Aktualisierung"),
         "data": de_en("Der Dienst auf dem Server fragt einmal am Tag die Liste der Releases von Askurious ab und lädt "
                       "deren signierte Manifeste; dabei sieht GitHub nur die IP-Adresse des Servers und den laufenden "
                       "Commit (Vergleich der Stände). Es werden keine personenbezogenen Daten gesendet.",
                       "Once a day the service on the server fetches the list of Askurious releases and their signed "
                       "manifests; GitHub sees only the server's IP address and the running commit (comparison of "
                       "states). No personal data is sent."),
         "who": de_en("Server", "Server"), "switch": "UPDATE_CHECK",
         "state": _on(c.get("UPDATE_CHECK", True), "GitHub"),
         "where": usa},
    ]
    # recordings stay on this server; named so nobody looks for a service (for everyone since 2026-10-16)
    rows.append({"name": de_en("Sprachnachrichten", "Voice messages"), "words": (),
                 "data": de_en("Bleiben auf diesem Server; kein externer Dienst.", "Stay on this server; no outside "
                               "service."), "who": de_en("Teilnehmende", "Participants"),
                 "switch": de_en("Elementtyp „Sprachnachricht“", "element type “Voice message”"),
                 "state": (True, de_en("für alle", "for everyone")), "where": de_en("Entfällt", "Not applicable")})
    # files and photos of participants stay on this server as well (experimental)
    rows.append({"name": de_en("Dateien der Teilnehmenden", "Participants' files"), "words": (),
                 "data": de_en("Bleiben auf diesem Server; kein externer Dienst, keine KI.", "Stay on this server; no "
                               "outside service, no AI."), "who": de_en("Teilnehmende", "Participants"),
                 "switch": de_en("Elementtyp „Datei hochladen“ (experimentell)", "element type “File upload” "
                                 "(experimental)"),
                 "state": (True, de_en("experimentell", "experimental")), "where": de_en("Entfällt", "Not applicable")})
    return rows


def defaults():
    """What is off or minimal until someone switches it on (Art. 25 (2))."""
    return [
        de_en("Experimentelle Funktionen sind für niemanden an, bis Admins sie freigeben.",
              "Experimental features are on for nobody until admins grant them."),
        de_en("Geräteangaben, Seitenzeiten, Fensterwechsel und Einfügen, Land aus der IP-Adresse und das Cookie gegen "
              "Mehrfachteilnahme sind je Befragung aus, bis die Forschenden sie einschalten.",
              "Device information, page times, leaving the window and pasting, country from the IP address and the cookie "
              "against repeat participation are off per survey until the researchers switch them on."),
        de_en("Neue Befragungen beginnen mit Fristen (6 Monate für Kennungen und Kontaktangaben, 10 Jahre für "
              "Antworten); nach echten Teilnahmen lassen sie sich nur verkürzen.",
              "New surveys start with periods (6 months for identifiers and contact data, 10 years for answers); after "
              "real participations they can only be shortened."),
        de_en("Das Element „Standort“ speichert voreingestellt eine gerundete Position.",
              "The element “Location” stores a rounded position by default."),
        de_en("E-Mail, Rechenknecht, Slack und Transkription sind aus, solange die Serverkonfiguration sie nicht nennt.",
              "Email, compute node, Slack and transcription are off as long as the server configuration does not name them."),
        de_en("KI-Funktionen laufen nur, wenn Forschende sie aufrufen.", "AI functions only run when researchers call them."),
    ]


def criteria():
    """The nine criteria of WP 248 rev.01 (Article 29 Working Party, endorsed by the EDPB)."""
    return [de_en("Bewerten oder Einstufen", "Evaluation or scoring"),
            de_en("Automatisierte Entscheidung mit Rechtswirkung", "Automated decision with legal effect"),
            de_en("Systematische Überwachung", "Systematic monitoring"),
            de_en("Vertrauliche oder höchst persönliche Daten", "Sensitive or highly personal data"),
            de_en("Verarbeitung in großem Umfang", "Processing on a large scale"),
            de_en("Abgleichen oder Zusammenführen von Datensätzen", "Matching or combining data sets"),
            de_en("Schutzbedürftige Betroffene", "Vulnerable data subjects"),
            de_en("Innovative Nutzung neuer Technologien", "Innovative use of new technologies"),
            de_en("Hindert an der Ausübung eines Rechts", "Prevents the exercise of a right")]


def risks():
    """Threshold analysis per activity (Art. 35; criteria of WP 248 rev.01: two or more usually call for an impact
    assessment). Proposals; the decision and its reasons are the controller's."""
    return [
        (de_en("Konten und Anmeldung", "Accounts and sign-in"), de_en("keines", "none"),
         de_en("Keine DSFA nötig.", "No impact assessment needed.")),
        (de_en("Teilnahme an Befragungen", "Taking part in surveys"),
         de_en("je nach Befragung: vertrauliche Daten (Art. 9), schutzbedürftige Personen (z. B. Minderjährige), großer "
               "Umfang", "depending on the survey: sensitive data (Art. 9), vulnerable people (e.g. minors), large scale"),
         de_en("Prüfen die Forschenden je Befragung; die Plattform liefert die Maßnahmen dieses Konzepts.",
               "The researchers check per survey; the platform supplies the measures of this concept.")),
        (de_en("Gemeinsame Auswertung validierter Konstrukte", "Pooled analysis of validated constructs"),
         de_en("Zusammenführen von Datensätzen; ggf. großer Umfang", "combining data sets; possibly large scale"),
         de_en("Zwei Kriterien möglich: DSFA empfohlen oder Begründung dokumentieren, warum nicht (Pseudonymisierung, "
               "nur Skalenwerte).", "Two criteria possible: impact assessment recommended, or document why not "
               "(pseudonymisation, scale values only).")),
        (de_en("KI-Kodierhilfe", "AI coding help"),
         de_en("neue Technologie; Freitexte können vertraulich sein; Drittland", "new technology; free texts may be "
               "sensitive; third country"),
         de_en("Zwei Kriterien: DSFA in Anlage 1; vor einer breiten Freigabe mit der datenschutzbeauftragten Person "
               "abstimmen.", "Two criteria: impact assessment in appendix 1; agree it with the data protection officer "
               "before the feature is granted widely.")),
        (de_en("Kodierhilfe über einen KI-Agenten (texts:ai)", "Coding help through an AI agent (texts:ai)"),
         de_en("neue Technologie; Freitexte und Transkripte können vertraulich sein; Drittland nach Wahl der "
               "Forschenden", "new technology; free texts and transcripts may be sensitive; third country of the "
               "researchers' choice"),
         de_en("Wie die KI-Kodierhilfe: DSFA in Anlage 1; experimentell, je Organisation abschaltbar; vor einer "
               "breiten Freigabe mit der datenschutzbeauftragten Person abstimmen.", "As the AI coding help: impact "
               "assessment in appendix 1; experimental, can be switched off per organisation; agree it with the data "
               "protection officer before it is granted widely.")),
        (de_en("Interviews", "Interviews"),
         de_en("vertrauliche Daten (Stimme, Gesagtes); nicht anonym", "sensitive data (voice, what is said); not anonymous"),
         de_en("Prüfen die Forschenden je Studie. Mit Interviewlinks zusätzlich: Der Link allein gibt Zugang zu den "
               "noch nicht übergebenen Interviews einer Person; die Forschenden geben ihn nur ihr selbst, verpflichten sie "
               "auf Vertraulichkeit und sperren ihn bei Verlust oder Ende der Arbeit. Mit dem Teilnehmerbildschirm: "
               "Der Link öffnet nur die gerade freigegebene Aufgabe eines Interviews auf einem einzigen "
               "Gerät; die Forschenden geben ihn nur der interviewten Person. Mit dem Offline-Modus: "
               "Interviews liegen bis zu sieben Tage auf mobilen Geräten; Maßnahmen: Verschlüsselung mit einer "
               "Geräte-PIN (mindestens 10 Zeichen; der Schlüssel liegt nur für den offenen Tab bereit), Frist, Löschen nach der Übertragung, Zurückziehen eines Feldpakets bei Verlust; die "
               "Forschenden beziehen das in ihre Prüfung (ggf. DSFA) ein und verlangen eine Gerätesperre. Mit "
               "„Interviews kodieren“: Mitglieder und Interviewlinks mit Kodierrecht lesen die Transkripte einer Auswertung; die Forschenden "
               "fügen die Kodierenden hinzu, verpflichten sie auf Verschwiegenheit, wählen „jede Gruppe ihre eigenen“, "
               "wo nicht alle alles sehen sollen, und sperren Interviewlinks bei Verlust oder Ende der Lehrveranstaltung.",
               "The researchers check per project. With interviewer links also: the link alone gives access to a "
               "person's interviews not yet handed over; the researchers give it only to that person, oblige them to "
               "confidentiality and block it on loss or when the work ends. With the participant screen: "
               "the link opens only the task of one interview released at that moment, on a single "
               "device; the researchers give it only to the interviewee. With the offline mode: "
               "interviews stay on mobile devices for up to seven days; measures: encryption with a device PIN (at least 10 "
               "characters; the key is kept ready only for the open tab), the period, deletion after the transfer, withdrawing a field pack on loss; the researchers include this in "
               "their check (an impact assessment if needed) and require a device lock. With “Coding interviews”: "
               "members and interviewer links with the right to code read the transcripts of one analysis; the researchers add the coders, oblige "
               "them to confidentiality, choose “each group its own” where not everyone should see everything, and block "
               "interviewer links on loss or at the end of the course.")),
        (de_en("Live-Sitzungen, Kommentare, Rückmeldungen, Protokoll, Betrieb",
               "Live sessions, comments, feedback, log, operation"), de_en("keines", "none"),
         de_en("Keine DSFA nötig.", "No impact assessment needed.")),
    ]


def open_points(org_values, service_rows):
    """What this server does not yet meet or what the published texts leave out, found anew on every call."""
    c = current_app.config
    out = []
    labels = field_labels()
    missing = [labels[k][0] for k in FIELDS if not org_values[k]["value"]]
    if missing:
        out.append(de_en("Nicht ausgefüllt: {f}.", "Not filled in: {f}.", f=", ".join(missing)))
    licence = _licence_text()
    for row in service_rows:
        if row["state"][0] and row["words"] and not any(w in licence for w in row["words"]):
            out.append(de_en("{name} ist an, die Nutzungsbedingungen (licence.md) nennen den Dienst nicht.",
                             "{name} is on, the terms of use (licence.md) do not name the service.", name=row["name"]))
    if c.get("SLACK_WEBHOOK_URL"):
        out.append(de_en("Slack erhält Auszüge von Beschwerden und Namen neuer Konten (USA): Grundlage der Übermittlung "
                         "festhalten oder Auszüge weglassen.", "Slack receives excerpts of complaints and names of new "
                         "accounts (USA): record the basis of the transfer or leave the excerpts out."))
    if "alle vier Stunden" not in licence:
        out.append(de_en("Die Nutzungsbedingungen nennen nur die Sicherung vor Aktualisierungen, nicht die laufenden "
                         "Sicherungen alle vier Stunden (Docker-Betrieb).", "The terms of use name only the backup before "
                         "updates, not the regular backups every four hours (Docker operation)."))
    out.append(de_en("Der Text von Rückmeldungen und Beschwerden hat keine Löschfrist (ein Bild zu einer Rückmeldung "
                     "geht 30 Tage nach der Erledigung).", "The text of feedback and complaints has no deletion period "
                     "(an image on a piece of feedback goes 30 days after it was settled)."))
    out.append(de_en("Alle Sicherungen liegen auf demselben Server; eine Kopie außerhalb ist vorbereitet, aber aus "
                     "(OFFSITE_TARGET, BETRIEB.md).", "All backups are on the same server; a copy off the server is "
                     "prepared but off (OFFSITE_TARGET, BETRIEB.md)."))
    if not org_values["privacy_restore_test"]["value"]:
        out.append(de_en("Wiederherstellung: Der Code prüft jede Sicherung nur darauf, dass PostgreSQL sie lesen kann "
                         "(pg_restore -l); eine vollständige Wiederherstellung zur Probe belegt er nicht. Einen Test "
                         "durchführen und unter „Letzter Wiederherstellungstest“ eintragen.",
                         "Restore: the code only checks that PostgreSQL can read each backup (pg_restore -l); it does "
                         "not prove a complete trial restore. Run a test and enter it under “Last restore test”."))
    if not org_values["privacy_encryption"]["value"]:
        out.append(de_en("Verschlüsselung: Der Code verschlüsselt Sicherungen auf dem Server nur mit BACKUP_ENCRYPT_KEY "
                         "und die Kopie außerhalb nur mit OFFSITE_TARGET; ob Datenträger und Datenbank verschlüsselt "
                         "sind, kann er nicht wissen. Unter „Verschlüsselung von Datenträger und Datenbank“ eintragen.",
                         "Encryption: the code encrypts backups on the server only with BACKUP_ENCRYPT_KEY and the copy "
                         "off the server only with OFFSITE_TARGET; whether disk and database are encrypted it cannot "
                         "know. Enter it under “Encryption of disk and database”."))
    for row in service_rows:
        if row["state"][0] and row.get("avv") == de_en("offen", "open"):
            out.append(de_en("{name} ist an: Vertrag zur Auftragsverarbeitung eintragen (Abschnitt 1).",
                             "{name} is on: enter the data processing agreement (section 1).", name=row["name"]))
    out.append(de_en("Rechtsgrundlagen, Drittlandübermittlungen und Schwellwertanalyse mit der datenschutzbeauftragten "
                     "Person abstimmen und das Ergebnis hier eintragen.", "Agree legal bases, third-country transfers and "
                     "the threshold analysis with the data protection officer and enter the result here."))
    return out


def dpia_coding(statement=""):
    """Appendix 1: the impact assessment (Art. 35 (7) a-d) of the AI coding help (app/coding_ai.py), from the draft
    of 2026-10-10 (Ralf: as an appendix of this concept, for admins only).
    Limits, provider and switches come from the code and this server's configuration; the ratings are proposals for
    the controller and the data protection officer (statement: the field DPIA_FIELD)."""
    from app import coding_ai

    c = current_app.config
    openai_on = bool(c.get("OPENAI_API_KEY"))
    _, coding_text = _feature_state("coding")
    _, own_text = _own_access_state()
    model = c.get("OPENAI_TEXT_MODEL", "")
    n, chars = coding_ai.MAX_TEXTS, coding_ai.MAX_CHARS
    yes, no, maybe = de_en("ja", "yes"), de_en("nein", "no"), de_en("möglich", "possible")
    low, mid, high = de_en("gering", "low"), de_en("mittel", "medium"), de_en("hoch", "high")
    gone = de_en("entfällt", "does not apply")
    return {
        "result": de_en(
            "Ergebnis (Vorschlag): Mit den vorhandenen Maßnahmen ist das Restrisiko mittel, solange die Antworttexte über "
            "OpenAI (USA) gehen, und gering über einen Anbieter in Deutschland wie KI:connect.nrw (eigener KI-Zugang). "
            "Eine vorherige Konsultation der Aufsichtsbehörde (Art. 36) ist in keinem Fall nötig. Für eine breite "
            "Freigabe sollten ein Anbieter in der EU als Standardweg und der geprüfte Vertrag mit OpenAI vorliegen.",
            "Result (proposal): with the measures in place the remaining risk is medium as long as the answer texts go "
            "over OpenAI (USA), and low over a provider in Germany such as KI:connect.nrw (own AI access). A prior "
            "consultation of the supervisory authority (Art. 36) is needed in neither case. Before granting it widely, an "
            "EU provider as the default route and the checked contract with OpenAI should be in place."),
        "scope": [
            de_en("Gegenstand: die Vorschläge der KI auf der Seite „Kategorisieren“ (experimentelle Funktion „coding“), "
                  "also ein Kategorienschema und die Zuordnung offener Antworten. Hier: {state}.",
                  "Subject: the AI's suggestions on the page “Kategorisieren” (experimental feature “coding”), i.e. a "
                  "category scheme and the assignment of open answers. Here: {state}.", state=coding_text),
            de_en("Für die Antworttexte sind die Forschenden verantwortlich, der Betreiber ist Auftragsverarbeiter "
                  "(Art. 28 Abs. 3 lit. f) und bewertet hier, ob die Funktion sicher angeboten werden kann (Art. 25). "
                  "Ob eine einzelne Befragung eine eigene DSFA braucht (Thema, Teilnehmende, besondere Kategorien), prüfen "
                  "die Forschenden.",
                  "The researchers are the controllers of the answer texts; the provider of the platform is a processor "
                  "(Art. 28 (3) (f)) and assesses here whether the feature can be offered safely (Art. 25). Whether a "
                  "single survey needs its own impact assessment (topic, participants, special categories) the researchers "
                  "check."),
        ],
        "facts": [
            (de_en("Zweck", "Purpose"),
             de_en("Kategorienschema vorschlagen (qualitative Inhaltsanalyse nach Mayring) und offene Antworten den "
                   "Kategorien zuordnen; nur Vorschläge, eine Person übernimmt sie.",
                   "Propose a category scheme (qualitative content analysis after Mayring) and assign open answers to the "
                   "categories; suggestions only, a person takes them over.")),
            (de_en("Betroffene", "Data subjects"), de_en("Teilnehmende einer Befragung", "Participants of a survey")),
            (de_en("Daten an den KI-Dienst", "Data sent to the AI service"),
             de_en("Fragetext, Namen vorhandener Kategorien, Freitextantworten: höchstens {n} je Aufruf, je höchstens "
                   "{chars} Zeichen, nur echte Teilnahmen.", "Question text, names of existing categories, free-text "
                   "answers: at most {n} per call, at most {chars} characters each, real participations only.",
                   n=n, chars=chars)),
            (de_en("Nicht übermittelt", "Not sent"),
             de_en("Kennungen, Zeitstempel, andere Antworten und Angaben zur Teilnahme.",
                   "Identifiers, timestamps, other answers and details of the participation.")),
            (de_en("Empfänger", "Recipients"),
             de_en("Schlüssel der Installation: OpenAI, USA ({openai}). Eigener KI-Zugang ({own}): KI:connect.nrw "
                   "(Deutschland), OpenAI oder eine eingetragene Adresse.",
                   "The installation's key: OpenAI, USA ({openai}). Own AI access ({own}): KI:connect.nrw (Germany), "
                   "OpenAI or a typed address.",
                   openai=(de_en("hier an", "on here") + (f", {model}" if model else "")) if openai_on
                   else de_en("hier aus", "off here"), own=own_text or de_en("hier aus", "off here"))),
            (de_en("Speicherung beim Anbieter", "Storage at the provider"),
             de_en("Aufruf mit store=False, keine Ablage für spätere Abrufe; OpenAI bewahrt Eingaben bis zu 30 Tage zur "
                   "Missbrauchskontrolle auf und trainiert nicht damit.", "Calls with store=False, nothing kept for later "
                   "retrieval; OpenAI keeps input for up to 30 days to monitor abuse and does not train on it.")),
            (de_en("Speicherung hier", "Storage here"),
             de_en("Vorschläge im Kodierschema und an der Teilnahme; gelöscht mit der Befragung oder der Teilnahme. "
                   "Verbrauch ohne Inhalte 730 Tage.", "Suggestions in the coding scheme and at the participation; deleted "
                   "with the survey or the participation. Usage without content 730 days.")),
            (de_en("Rechtsgrundlage (Vorschlag)", "Legal basis (proposal)"),
             de_en("Einwilligung der Teilnehmenden (Art. 6 Abs. 1 lit. a; bei besonderen Kategorien Art. 9 Abs. 2 lit. "
                   "a); die Person, der die Befragung gehört, oder ein Admin bestätigt je Befragung und Empfänger, dass "
                   "informiert wurde.",
                   "Consent of the participants (Art. 6 (1) (a); for special categories Art. 9 (2) (a)); the researchers "
                   "(the owner or an admin) confirm per survey and recipient that participants were told.")),
        ],
        "threshold": [
            (crit, met, why) for crit, (met, why) in zip(criteria(), [
                (no, de_en("Kategorisiert werden Texte, keine Personen.", "Texts are categorised, not people.")),
                (no, de_en("Nur Vorschläge, eine Person entscheidet.", "Suggestions only, a person decides.")),
                (no, de_en("Einmal auf Klick, keine laufende Beobachtung.", "Once on a click, no ongoing observation.")),
                (maybe, de_en("Freitexte können Gesundheit, Haltungen oder Namen Dritter enthalten.",
                              "Free texts can hold health, attitudes or names of others.")),
                (no, de_en("Höchstens {n} Texte einer Frage je Aufruf.", "At most {n} texts of one question per call.",
                           n=n)),
                (no, de_en("Nur die Texte einer Frage.", "Only the texts of one question.")),
                (de_en("je Befragung", "per survey"), de_en("Etwa Minderjährige oder Patientinnen und Patienten.",
                                                         "For example minors or patients.")),
                (yes, de_en("Großes Sprachmodell eines externen Anbieters.", "Large language model of an outside "
                            "provider.")),
                (no, de_en("Teilnahme und Löschung bleiben unberührt.", "Taking part and deletion stay untouched.")),
            ])],
        "necessity": [
            de_en("Ohne die Antworttexte kann ein Modell keine Kategorien vorschlagen; Kodieren von Hand bleibt jederzeit "
                  "möglich.", "Without the answer texts a model cannot propose categories; coding by hand stays possible "
                  "at any time."),
            de_en("Datenminimierung: nur die Texte einer Frage, gekürzt auf {chars} Zeichen, ohne Kennungen.",
                  "Data minimisation: only the texts of one question, cut to {chars} characters, without identifiers.",
                  chars=chars),
            de_en("Alternativen: ein Anbieter in Deutschland (KI:connect.nrw) oder ein eigenes Modell über eine "
                  "eingetragene Adresse.", "Alternatives: a provider in Germany (KI:connect.nrw) or a model of your own at a "
                  "typed address."),
            de_en("Transparenz: Hinweis neben jeder Schaltfläche, Textbaustein für Information und Einwilligung, Anteil "
                  "der KI im Kodierleitfaden.", "Transparency: a note next to every button, a paragraph for information "
                  "and consent, the AI's share in the coding guide."),
            de_en("Betroffenenrechte: Die Löschung einer Teilnahme löscht die Vorschläge daran; was beim Anbieter zur "
                  "Missbrauchskontrolle liegt, kann die Plattform nicht löschen.", "Rights of data subjects: deleting a "
                  "participation deletes its suggestions; what the provider keeps to monitor abuse the platform cannot "
                  "delete."),
        ],
        "risks": [
            ("R1", de_en("Antworttexte mit Gesundheits- oder anderen besonderen Angaben verlassen die Plattform",
                         "Answer texts with health or other special details leave the platform"), high, mid, low),
            ("R2", de_en("Zugriff von Behörden im Drittland (USA)", "Access by authorities in the third country (USA)"),
             mid, mid, gone),
            ("R3", de_en("Anbieter nutzt Texte über den Auftrag hinaus (Training, Aufbewahrung)",
                         "Provider uses texts beyond the order (training, keeping)"), mid, low, low),
            ("R4", de_en("Re-Identifizierung, weil ein Text Namen oder seltene Umstände nennt",
                         "Re-identification because a text names people or rare circumstances"), mid, mid, low),
            ("R5", de_en("Teilnehmende wissen nicht, dass ihre Texte an eine KI gehen",
                         "Participants do not know that their texts go to an AI"), high, low, low),
            ("R6", de_en("Falsche oder verzerrte Zuordnung fließt ungeprüft in Ergebnisse",
                         "Wrong or biased assignment flows unchecked into results"), mid, low, low),
            ("R7", de_en("Wörtliches Zitat in einem Ankerbeispiel überdauert die Löschung einer Antwort",
                         "A verbatim quote in an anchor example outlives the deletion of an answer"), low, low, low),
            ("R8", de_en("Schlüssel des eigenen KI-Zugangs wird ausgelesen", "The key of a person's own AI access is read out"),
             mid, low, low),
        ],
        "measures": [
            (de_en("Experimentell, nur nach Freigabe durch Admins", "Experimental, only once admins grant it"), "R1, R5",
             "app/experimental.py"),
            (de_en("Bestätigung je Befragung und Empfänger, dass informiert wurde, nur durch die Person, der die "
                   "Befragung gehört, oder ein Admin; Textbaustein je Empfänger für die Einwilligung",
                   "Confirmation per survey and recipient that participants were told, only by the owner or an admin "
                   "of the survey; a paragraph per recipient for the consent"), "R5",
             "app/coding.py (ai_informed, ai_notice)"),
            (de_en("Nur echte Teilnahmen, höchstens {n} Texte zu je {chars} Zeichen, ohne Kennungen",
                   "Real participations only, at most {n} texts of {chars} characters each, without identifiers",
                   n=n, chars=chars), "R1, R4", "app/coding_ai.py"),
            (de_en("Aufruf mit store=False", "Calls with store=False"), "R3", "app/ai.py"),
            (de_en("Ankerbeispiele umschrieben, ohne Zitate, Namen oder Orte", "Anchor examples paraphrased, without "
                   "quotes, names or places"), "R4, R7", "app/coding_ai.py (SCHEME_INSTRUCTIONS)"),
            (de_en("Nur Vorschläge, Übernahme durch eine Person, Anteil der KI im Kodierleitfaden", "Suggestions only, "
                   "accepted by a person, the AI's share in the coding guide"), "R6", "app/coding_ai.py"),
            (de_en("Eigener KI-Zugang mit Anbieter in Deutschland; Schlüssel verschlüsselt, nie wieder angezeigt",
                   "Own AI access with a provider in Germany; key encrypted, never shown again"), "R2, R8",
             "app/ai_access.py"),
            (de_en("Eigener KI-Zugang: Verbindung nur zur geprüften öffentlichen Adresse, kein Proxy, ganzer Aufruf "
                   "höchstens 90 Sekunden, Antwort höchstens 2 MB; „Generative KI nutzen“ aus stoppt alle Aufrufe, "
                   "auch Speichern, Prüfen und die Transkription",
                   "Own AI access: connection only to the checked public address, no proxy, the whole call at most 90 "
                   "seconds, an answer at most 2 MB; “Use generative AI” off stops every call, also saving, checking "
                   "and the transcription"), "R1",
             "app/ai_access.py (GuardedTransport), app/interview/transcribe.py"),
            (de_en("Löschen einer Teilnahme löscht die Vorschläge daran", "Deleting a participation deletes its "
                   "suggestions"), "R7", "app/models/surveys.py (Response.coding)"),
        ],
        "proposed": [
            de_en("Anbieter in der EU (z. B. KI:connect.nrw) als Standardweg für Antworttexte; OpenAI nur, wenn Forschende "
                  "es bewusst wählen.", "A provider in the EU (e.g. KI:connect.nrw) as the default route for answer texts; "
                  "OpenAI only when researchers choose it on purpose."),
            de_en("Vertrag mit OpenAI prüfen und ablegen: Auftragsverarbeitung (Art. 28), Grundlage der Übermittlung "
                  "(Art. 45 oder 46), Aufbewahrung zur Missbrauchskontrolle, kein Training.",
                  "Check and file the contract with OpenAI: processing on behalf (Art. 28), basis of the transfer "
                  "(Art. 45 or 46), keeping to monitor abuse, no training."),
            de_en("Vor dem Senden offensichtliche Namen, E-Mail-Adressen und Telefonnummern maskieren.",
                  "Mask obvious names, email addresses and phone numbers before sending."),
            de_en("Im Textbaustein für die Einwilligung Anbieter und Land je nach Weg nennen.",
                  "Name the provider and country in the consent paragraph according to the route."),
        ],
        "review": de_en("Überprüfung jährlich und bei jeder Änderung an Anbieter, Modell, Datenumfang oder Freigabe "
                        "(Art. 35 Abs. 11).", "Review every year and with every change of provider, model, amount of data "
                        "or grant (Art. 35 (11))."),
        "statement": statement,
    }


def sources():
    return [
        de_en("Verordnung (EU) 2016/679 (DSGVO), Art. 5, 24, 25, 28, 30, 32, 35, 44–46. https://eur-lex.europa.eu/eli/reg/2016/679/oj",
              "Regulation (EU) 2016/679 (GDPR), Art. 5, 24, 25, 28, 30, 32, 35, 44–46. https://eur-lex.europa.eu/eli/reg/2016/679/oj"),
        de_en("Datenschutzkonferenz (2024). Das Standard-Datenschutzmodell, Version 3.1. "
              "https://www.datenschutzkonferenz-online.de/media/ah/SDM-Methode-V31.pdf",
              "German Data Protection Conference (2024). The Standard Data Protection Model, version 3.1. "
              "https://www.datenschutzkonferenz-online.de/media/ah/SDM-Methode-V31.pdf"),
        de_en("Datenschutzkonferenz (2018). Kurzpapier Nr. 1: Verzeichnis von Verarbeitungstätigkeiten; Kurzpapier Nr. 5: "
              "Datenschutz-Folgenabschätzung. https://www.datenschutzkonferenz-online.de/kurzpapiere.html",
              "German Data Protection Conference (2018). Short paper no. 1: Record of processing activities; short paper "
              "no. 5: Data protection impact assessment. https://www.datenschutzkonferenz-online.de/kurzpapiere.html"),
        de_en("Artikel-29-Datenschutzgruppe (2017). Leitlinien zur Datenschutz-Folgenabschätzung, WP 248 rev.01.",
              "Article 29 Working Party (2017). Guidelines on Data Protection Impact Assessment, WP 248 rev.01."),
    ]


def headings():
    """{key: (anchor, title)} of the sections, the same on the page and in the Word file."""
    return {
        "scope": ("zweck", de_en("1. Zweck, Geltungsbereich und Verantwortung", "1. Purpose, scope and responsibility")),
        "roles": ("rollen", de_en("2. Personengruppen und ihre Rechte", "2. Groups of people and their rights")),
        "record": ("verzeichnis", de_en("3. Verzeichnis der Verarbeitungstätigkeiten (Art. 30)",
                                        "3. Record of processing activities (Art. 30)")),
        "flow": ("datenfluss", de_en("4. Datenfluss einer Befragung", "4. Data flow of a survey")),
        "services": ("dienste", de_en("5. Empfänger und externe Dienste (Art. 28, 44–46)",
                                      "5. Recipients and outside services (Art. 28, 44–46)")),
        "measures": ("massnahmen", de_en("6. Technische und organisatorische Maßnahmen (Art. 32)",
                                         "6. Technical and organisational measures (Art. 32)")),
        "defaults": ("voreinstellungen", de_en("7. Datenschutzfreundliche Voreinstellungen (Art. 25)",
                                               "7. Privacy by default (Art. 25)")),
        "risks": ("risiko", de_en("8. Schwellwertanalyse zur Datenschutz-Folgenabschätzung (Art. 35)",
                                  "8. Threshold analysis for an impact assessment (Art. 35)")),
        "breach": ("datenpannen", de_en("9. Datenpannen (Art. 33, 34)", "9. Data breaches (Art. 33, 34)")),
        "open": ("offen", de_en("10. Offene Punkte", "10. Open points")),
        "sources": ("quellen", de_en("11. Quellen", "11. Sources")),
        "dpia": ("dsfa-kodierhilfe", de_en("Anlage 1: Datenschutz-Folgenabschätzung KI-Kodierhilfe (Art. 35)",
                                           "Appendix 1: Impact assessment of the AI coding help (Art. 35)")),
    }


def intro():
    return [
        de_en("Dieses Konzept zeigt, welche personenbezogenen Daten die Plattform verarbeitet, wer sie verarbeitet (je "
              "Personengruppe), welche davon an externe Dienste gehen und welche Maßnahmen sie schützen. Es wird bei jedem "
              "Aufruf aus dem Programmcode und der Konfiguration dieses Servers erzeugt und zeigt deshalb, was hier "
              "eingeschaltet ist.",
              "This concept shows which personal data the platform processes, who processes them (per group of people), "
              "which of them go to outside services and which measures protect them. It is built on every call from the "
              "code and the configuration of this server, so it shows what is switched on here."),
        de_en("Die Gliederung folgt den Nachweispflichten der DSGVO (Art. 5 Abs. 2, 24, 25, 30, 32, 35); die Maßnahmen "
              "sind nach den Gewährleistungszielen des Standard-Datenschutzmodells 3.1 geordnet. Rechtsgrundlagen, "
              "Drittlandübermittlungen und die Schwellwertanalyse sind Vorschläge, die der Verantwortliche mit der "
              "datenschutzbeauftragten Person bestätigt.",
              "The structure follows the GDPR's duties of proof (Art. 5 (2), 24, 25, 30, 32, 35); the measures are "
              "ordered by the protection goals of the Standard Data Protection Model 3.1. Legal bases, third-country "
              "transfers and the threshold analysis are proposals that the controller confirms with the data protection "
              "officer."),
    ]


def breach():
    return de_en("Eine Verletzung des Schutzes personenbezogener Daten meldet der Verantwortliche binnen 72 Stunden der "
                 "Aufsichtsbehörde (Art. 33), bei hohem Risiko auch den betroffenen Personen (Art. 34). Für Befragungen "
                 "meldet der Betreiber als Auftragsverarbeiter den Forschenden unverzüglich (Nutzungsbedingungen, "
                 "Abschnitt 2).",
                 "The controller reports a personal data breach to the supervisory authority within 72 hours (Art. 33), "
                 "and to the people concerned if the risk is high (Art. 34). For surveys the provider, as processor, "
                 "tells the researchers without delay (terms of use, section 2).")


def flow():
    """Section 4: the way of the data of a survey from consent to deletion, step by step with the data, the measures
    and who handles them, as the code does it (comparison with the RWTH example table of data flows, D1). The page
    "Datenfluss (Word)" of a survey fills the same steps with its own settings."""
    return [
        {"step": de_en("Einwilligung", "Consent"),
         "data": de_en("Zustimmung oder Ablehnung, die Bestätigungen (z. B. Freiwilligkeit, ausdrückliche Einwilligung "
                       "in besondere Kategorien, Tonaufnahme)", "Agreement or refusal, the confirmations (e.g. voluntary "
                       "participation, explicit consent to special categories, audio recording)"),
         "measures": de_en("Standardtext mit den Angaben nach Art. 13 (Rechtsgrundlage, Widerruf, Empfänger, "
                           "Speicherdauer); Datenschutzseite je Befragung; Ablehnen beendet die Teilnahme; was "
                           "Teilnehmende bestätigen, steht ab dem Start fest", "Standard text with the information under "
                           "Art. 13 (legal basis, withdrawal, recipients, retention); privacy page per survey; refusing ends "
                           "the participation; what participants confirm is fixed from the start"),
         "who": de_en("Forschende (Text), Teilnehmende", "Researchers (text), participants"),
         "where": "app/items/consent.py"},
        {"step": de_en("Rekrutierung", "Recruitment"),
         "data": de_en("Teilnahmelink; je nach Einstellung Kennungen aus dem Aufruf-Link (z. B. Panel), Einladungen per "
                       "E-Mail, Abschlusslinks zum Panel", "Participation link; depending on the settings identifiers "
                       "from the link (e.g. a panel), invitations by email, completion links to the panel"),
         "measures": de_en("Kennungen nur gespeichert, wenn eingestellt, und nach Frist gelöscht; Einladungsadressen "
                           "getrennt von den Antworten; an das Panel nur Kennung und Stand, keine Antworten",
                           "Identifiers stored only when set and deleted after a period; invitation addresses apart from "
                           "the answers; only identifier and state go to the panel, no answers"),
         "who": de_en("Forschende, Panelanbieter", "Researchers, panel providers"),
         "where": "app/panel/entry.py, app/survey_invites.py"},
        {"step": de_en("Registrierung und Pseudonym", "Registration and pseudonym"),
         "data": de_en("Zufällige Teilnahme-Kennung der Plattform; je nach Einstellung Kennung aus dem Aufruf-Link, "
                       "persönlicher Code für mehrere Wellen, Code einer Tagebuchstudie, Hash des Löschcodes",
                       "Random participation ID of the platform; depending on the settings an identifier from the link, "
                       "personal code for several waves, code of a diary study, hash of the deletion code"),
         "measures": de_en("Keine Namen in den Antworten; die Liste, die Kennungen Personen zuordnet, führt nur, wer "
                           "rekrutiert (Panelanbieter oder Forschende) und nicht die Plattform; Löschcode nur als Hash",
                           "No names in the answers; the list that links identifiers to people is kept only by whoever "
                           "recruits (panel provider or researchers), not by the platform; deletion code only as a hash"),
         "who": de_en("Forschende, Panelanbieter", "Researchers, panel providers"),
         "where": "app/panel/entry.py, app/participate.py"},
        {"step": de_en("Erhebung", "Collection"),
         "data": de_en("Antworten, Zeitpunkte, Sprache; je nach Einstellung Paradaten (Gerätetyp, Seitenzeiten, "
                       "Fensterwechsel), Region aus der IP-Adresse, Standort, Sprachaufnahmen",
                       "Answers, times, language; depending on the settings paradata (device type, page times, leaving "
                       "the window), region from the IP address, location, voice recordings"),
         "measures": de_en("Keine IP-Adressen, keine Tracking-Cookies, nur ein Sitzungs-Cookie; Paradaten nur grob und "
                           "nur eingeschaltet; Seitenzeiten für die geschätzte Dauer nur als Anzahl je Klasse, Elementart und "
                           "Gerätetyp ohne Teilnahme (app/duration_count.py); Löschen im Browser bis 15 Minuten nach dem "
                           "Ende oder mit Löschcode",
                           "No IP addresses, no tracking cookies, only a session cookie; paradata coarse and only when "
                           "switched on; page times for the estimated duration only as a count per class, kind of element and "
                           "device type without the participation (app/duration_count.py); deleting in the browser up to "
                           "15 minutes after the end or with a deletion code"),
         "who": de_en("Teilnehmende, Plattform", "Participants, platform"), "where": "app/participate.py"},
        {"step": de_en("Übermittlung", "Transfer"),
         "data": de_en("Alle Eingaben zwischen Browser oder App und Server", "All input between browser or app and server"),
         "measures": de_en("TLS mit HSTS; Cookies Secure, HttpOnly, SameSite; Teilnahmeseite getrennt von der Seite der "
                           "Forschenden, wo eingerichtet", "TLS with HSTS; cookies Secure, HttpOnly, SameSite; participant "
                           "side apart from the researchers' side where set up"),
         "who": de_en("Plattform", "Platform"), "where": "config.py, app/hosts.py"},
        {"step": de_en("Speicherung", "Storage"),
         "data": de_en("Datenbank und hochgeladene Dateien auf dem Server des Betreibers; Sicherungen",
                       "Database and uploaded files on the server of the provider of the platform; backups"),
         "measures": de_en("Betreiber als Auftragsverarbeiter; Rechte je Rolle; Sicherungen alle vier Stunden, auf "
                           "Wunsch verschlüsselt; Siegelkette gegen stille Änderungen", "Provider of the platform as processor; rights per "
                           "role; backups every four hours, encrypted if set up; seal chain against silent changes"),
         "who": de_en("Betreiber", "Provider of the platform"), "where": "deploy/docker/backup.sh, app/seal.py"},
        {"step": de_en("Auswertung", "Analysis"),
         "data": de_en("Ergebnisse und Exporte; Freitexte für die KI-Kodierung nur nach Bestätigung",
                       "Results and exports; free texts for AI coding only after confirmation"),
         "measures": de_en("Rohdaten nur mit Bearbeiten oder Verwalten; Dashboards zusammengefasst; Zugriffsprotokoll; "
                           "KI ohne Speicherung beim Anbieter für späteren Abruf", "Raw data only with Edit or Manage; "
                           "dashboards aggregated; access log; AI without storage at the provider for later retrieval"),
         "who": de_en("Forschende", "Researchers"), "where": "app/surveys/, app/coding_ai.py, app/audit.py"},
        {"step": de_en("Veröffentlichung", "Publication"),
         "data": de_en("Anonyme Datensätze, Fragebogen und Codebuch (Open Data), keine Tonaufnahmen",
                       "Anonymous data sets, questionnaire and codebook (open data), no voice recordings"),
         "measures": de_en("Nur auf Veranlassung der Forschenden; offene Antworten (Freitexte, Postleitzahlen, genaue "
                           "Daten, Kartenpositionen) nur mit eigenem Häkchen; Ablage bei Zenodo oder Coscine",
                           "Only when the researchers start it; open answers (free texts, postal codes, exact dates, map "
                           "positions) only with a tick of their own; deposit with Zenodo or Coscine"),
         "who": de_en("Forschende", "Researchers"), "where": "app/zenodo.py, app/coscine.py"},
        {"step": de_en("Löschung", "Deletion"),
         "data": de_en("Kennungen und getrennte Angaben, alle Antworten, Sicherungen",
                       "Identifiers and separate details, all answers, backups"),
         "measures": de_en("Fristen je Befragung (voreingestellt 6 Monate für Kennungen, 10 Jahre für Antworten), "
                           "stündlicher Lauf; Löschen durch Teilnehmende und Forschende; Sicherungen laufen nach 14 Tagen "
                           "aus", "Periods per survey (by default 6 months for identifiers, 10 years for answers), hourly "
                           "sweep; deletion by participants and researchers; backups expire after 14 days"),
         "who": de_en("Plattform, Forschende, Teilnehmende", "Platform, researchers, participants"),
         "where": "app/retention.py, app/erasure.py"},
    ]


def sdm_art32():
    """For the Word file: which protection goal of the SDM answers which letter of Art. 32 (1) GDPR (comparison with
    the RWTH TOM list, T6). Unlinkability and intervenability serve Art. 5 and 25 rather than Art. 32."""
    return [
        (de_en("Datenminimierung", "Data minimisation"), "lit. a",
         de_en("Pseudonymisierung (Kennungen, Ersatzkennungen im Pool)", "Pseudonymisation (identifiers, substitute "
               "identifiers in the pool)")),
        (de_en("Vertraulichkeit", "Confidentiality"), "lit. a, b",
         de_en("Verschlüsselung der Übertragung und der Geheimnisse; Vertraulichkeit der Systeme",
               "Encryption of transfer and secrets; confidentiality of the systems")),
        (de_en("Integrität", "Integrity"), "lit. b", de_en("Integrität der Systeme und Dienste",
                                                           "Integrity of the systems and services")),
        (de_en("Verfügbarkeit und Belastbarkeit", "Availability and resilience"), "lit. b, c",
         de_en("Verfügbarkeit und Belastbarkeit; Wiederherstellung nach einem Zwischenfall",
               "Availability and resilience; restore after an incident")),
        (de_en("Transparenz", "Transparency"), "lit. d",
         de_en("Verfahren zur regelmäßigen Überprüfung (dieses Konzept, Protokolle, offene Punkte)",
               "Procedure for regular review (this concept, logs, open points)")),
        (de_en("Nichtverkettung", "Unlinkability"), "—", de_en("Art. 5 Abs. 1 lit. b, Art. 25", "Art. 5 (1) (b), Art. 25")),
        (de_en("Intervenierbarkeit", "Intervenability"), "—", de_en("Art. 12–22, Art. 25", "Art. 12–22, Art. 25")),
    ]


def controls():
    """Section 6 in the order of the RWTH TOM list (comparison with the templates 2026-10-20, point 1): per control type
    the letter of Art. 32 (1) and the measures of this section that serve it. What the code cannot show (access to the
    rooms, the date of a restore test) points to the field of section 1."""
    return [
        (de_en("Pseudonymisierung", "Pseudonymisation"), "lit. a",
         de_en("Kennungen nur auf Wunsch und mit Löschfrist; Ersatzkennungen im Pool (POOL_KEY); getrennt gespeicherte "
               "Kontaktangaben; Personenkennung der Tagebuch-App zufällig", "Identifiers only when wanted and with a "
               "deletion period; substitute identifiers in the pool (POOL_KEY); contact details stored apart; random "
               "person identifier of the diary app")),
        (de_en("Verschlüsselung", "Encryption"), "lit. a",
         de_en("TLS mit HSTS; Geheimnisse der Zwei-Faktor-Anmeldung verschlüsselt; Sicherungen verschlüsselt, wenn "
               "BACKUP_ENCRYPT_KEY gesetzt ist; Datenträger und Datenbank: Feld in Abschnitt 1",
               "TLS with HSTS; secrets of the two-factor sign-in encrypted; backups encrypted when BACKUP_ENCRYPT_KEY is "
               "set; disk and database: field in section 1")),
        (de_en("Zutrittskontrolle", "Physical access control"), "lit. b",
         de_en("Nicht im Code: Feld „Serverstandort und physische Sicherung“ in Abschnitt 1",
               "Not in the code: field “Server site and physical protection” in section 1")),
        (de_en("Zugangskontrolle", "System access control"), "lit. b",
         de_en("Anmeldung mit ORCID, mit Passwort (scrypt-Hash, Sperrliste, Pause und Sperre nach Fehlversuchen) oder mit "
               "Passkey (Nutzerprüfung am Gerät); zweiter Faktor für Admins; Sitzungs-Cookies Secure, HttpOnly, __Host-",
               "Sign-in with ORCID, with a password (scrypt hash, block list, pause and lock after failed attempts) or "
               "with a passkey (user verification on the device); second factor for admins; session cookies "
               "Secure, HttpOnly, __Host-")),
        (de_en("Zugriffskontrolle", "Data access control"), "lit. b",
         de_en("Rollen je Befragung (Ansehen, Bearbeiten, Verwalten), Rohdaten nur mit Bearbeiten oder Verwalten; "
               "Admins sehen keine Antworten; Sicherungen für Admins nur als Liste", "Roles per survey (view, edit, "
               "manage), raw data only with Edit or Manage; admins see no answers; backups only as a list for admins")),
        (de_en("Weitergabekontrolle", "Transfer control"), "lit. b",
         de_en("Verschlüsselte Übertragung; externe Dienste nur mit Schalter (Abschnitt 5); KI ohne Speicherung beim "
               "Anbieter, Kontaktdaten vorher entfernt; Exporte im Zugriffsprotokoll", "Encrypted transfer; outside "
               "services only with a switch (section 5); AI without storage at the provider, contact details removed "
               "first; exports in the access log")),
        (de_en("Eingabekontrolle", "Input control"), "lit. b",
         de_en("Protokoll datenschutzrelevanter Handlungen; Bearbeitungsspuren; Siegelkette über beendete Teilnahmen und "
               "Löschungen", "Log of data-protection actions; editing traces; seal chain over finished participations "
               "and deletions")),
        (de_en("Verfügbarkeitskontrolle", "Availability control"), "lit. b, c",
         de_en("Sicherungen alle vier Stunden und vor jeder Aktualisierung, geprüft mit pg_restore -l; Wiederherstellung: "
               "Feld in Abschnitt 1", "Backups every four hours and before every update, checked with pg_restore -l; "
               "restore: field in section 1")),
        (de_en("Belastbarkeit", "Resilience"), "lit. b",
         de_en("Zwei Teilnahme-Container, die nacheinander neu starten; Sicherungsfenster ohne halb gespeicherte "
               "Antworten; Schätzungen als eigener Prozess niedriger Priorität", "Two participant containers that restart "
               "one after the other; backup window without half-stored answers; estimations as a process of their own "
               "at low priority")),
        (de_en("Datenschutz-Management", "Data protection management"), "lit. d",
         de_en("Dieses Konzept, bei jedem Aufruf neu erzeugt; offene Punkte; nächste Überprüfung (Abschnitt 1); "
               "Prüfung der Rechtstexte bei jeder Änderung des Codes", "This concept, built anew on every call; open "
               "points; next review (section 1); check of the legal texts with every change of the code")),
    ]


def build():
    """The whole concept as plain data, in the language of the page."""
    from app import brand, terms
    from app.privacy_measures import measures

    org_values = org()
    service_rows = services(org_values)
    c = current_app.config
    return {
        "meta": {"brand": brand.name(), "base": brand.public_base(), "date": local_today().isoformat(),
                 "terms": terms.version(), "sides": bool(c.get("PARTICIPANT_BASE_URL"))},
        "org": org_values, "labels": field_labels(),
        "roles": roles(), "activities": activities(), "flow": flow(), "sdm_art32": sdm_art32(), "controls": controls(), "services": service_rows,
        "measures": measures(), "defaults": defaults(), "criteria": criteria(), "risks": risks(),
        "open": open_points(org_values, service_rows), "sources": sources(),
        "headings": headings(), "intro": intro(), "breach": breach(), "org_keys": ORG_FIELDS,
        "dpia": dpia_coding(org_values[DPIA_FIELD]["value"]),
    }

