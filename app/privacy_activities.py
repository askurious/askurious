"""The activities of the record of processing (Art. 30, app/privacy_concept.py): one row per purpose with its data,
people, recipients and periods. Built from the code like the rest of the concept."""
from typing import Any

from app.lang import de_en


def _activities() -> list[dict[str, Any]]:
    owner = de_en("Betreiber der Plattform", "Provider of the platform")
    researchers = de_en("Forschende der Befragung; der Betreiber verarbeitet im Auftrag (Art. 28, Nutzungsbedingungen "
                        "Abschnitt 2)", "Researchers of the survey; the provider of the platform processes on their behalf (Art. 28, terms "
                        "of use section 2)")
    consent = de_en("Einwilligung der Teilnehmenden (Art. 6 Abs. 1 lit. a, bei besonderen Kategorien Art. 9 Abs. 2 "
                    "lit. a DSGVO), eingeholt von den Forschenden", "Consent of the participants (Art. 6 (1) (a), for "
                    "special categories Art. 9 (2) (a) GDPR), obtained by the researchers")
    return [
        {"name": de_en("Konten und Anmeldung", "Accounts and sign-in"),
         "purpose": de_en("Zugang zur Plattform, Zuordnung von Befragungen, Schutz vor Missbrauch.",
                          "Access to the platform, assigning surveys, protection against misuse."),
         "subjects": de_en("Forschende, Admins, eingeladene Personen",
                             "Researchers, admins, invited people"),
         "data": de_en("ORCID iD, Name, E-Mail-Adresse (mit dem Zeitpunkt ihrer Bestätigung per Mail oder dem Vermerk, "
                       "dass die Person sie auf der Seite eines Links selbst eingetragen hat und keine Mail sie bestätigt hat; "
                       "über eine solche Adresse findet die Personensuche das Konto nicht), Passwort als scrypt-Hash, Geheimnis der "
                       "Zwei-Faktor-Anmeldung (verschlüsselt), Passkeys (je Passkey Kennung, öffentlicher Schlüssel, zufällige "
                       "Kennung des Kontos für das Gerät, selbst gewählter Name, Zeitpunkt des Anlegens und der letzten Verwendung, "
                       "Zähler, Merkmal synchronisiert; kein privater Schlüssel, keine Hersteller- oder Modellangabe), Anmeldezeiten, grobe Browserbezeichnung der Sitzungen, "
                       "Zustimmung zu den Nutzungsbedingungen, Rollen und Gruppen, Organisationen (Heimat, Mitgliedschaft, Admin-Rolle), "
                       "freigegebene Befragungstypen, Nutzertyp mit Beginn und "
                       "Ende der Laufzeit, betreuende Person und Lehrveranstaltung, Einladungslink der Registrierung oder Gründungslink, "
                       "Nummer des Kürzels in Organisationen mit verborgenen Namen, Anträge von Admins einer Organisation auf mehr Plätze (Begründung, Entscheidung), "
                       "angeheftete und ausgeblendete Befragungen, Zeitpunkt des letzten Hinweises auf eine Aufnahme durch "
                       "andere (Gruppe, Befragung), Bearbeitungsspuren.",
                       "ORCID iD, name, email address (with the time a mail confirmed it, or the mark that the person "
                       "entered it on a link's page and no mail confirmed it; the people search does not find the account "
                       "by such an address), password as a scrypt hash, secret of the two-factor "
                       "sign-in (encrypted), passkeys (per passkey its identifier, public key, a random identifier of the "
                       "account for the device, the name the person chose, the time it was added and last used, counter, "
                       "the mark synchronised; no private key, no make or model of the device), sign-in times, coarse browser label of the sessions, acceptance of the terms "
                       "of use, roles and groups, organisations (home, membership, admin role), enabled survey types, user type with "
                       "start and end of the period, supervising person "
                       "and course, invitation link of the registration or founding link, number of the label in organisations with hidden "
                       "names, requests of organisation admins for more places (reason, decision), pinned and hidden surveys, time of the "
                       "last notice of being added by others (group, survey), editing traces."),
         "recipients": de_en("Admins; ORCID (Anmeldung); Mail-Relay und Slack, wenn eingeschaltet.",
                             "Admins; ORCID (sign-in); mail relay and Slack when switched on."),
         "deletion": de_en("Bis das Konto gelöscht wird (selbst oder durch Admins); danach bleiben nur Nummer, interne "
                           "Kennung und Datum; Mitgliedschaften, Heimat und Admin-Rolle in Organisationen gehen mit dem "
                           "Konto. E-Mail-Adresse und Passwort-Hash auch, wenn die Person diese Anmeldung auf der "
                           "Seite „Konto › Profil und Anmeldung“ entfernt (nur solange ORCID verbunden ist); die ORCID iD, wenn die Person sie dort trennt (nur "
                           "mit Passwort); ein Passkey, wenn die Person ihn dort entfernt oder Admins der Plattform die "
                           "Passkeys des Kontos entfernen. Vorgemerkte Konten (iD und Name einer Person, die vor ihrer ersten Anmeldung "
                           "hinzugefügt wurde): bis zur ersten Anmeldung, gelöscht vom stündlichen Lauf, sobald keine "
                           "Befragung, Gruppe, Organisation, Freigabe oder kein Adressbuch sie mehr nennt. Befristete Nutzertypen: Sperre am Ende der Laufzeit, Löschung nach der "
                           "Löschfrist des Typs (voreingestellt 6 Monate, Lehrveranstaltungen 3 Monate), wenn nichts zu "
                           "übergeben ist, sonst Entscheidung durch Admins. Vormerkung durch Admins der Organisation: "
                           "Konto sofort gesperrt, Löschung nach 30 Tagen durch den stündlichen Lauf; bis dahin bleiben "
                           "Vormerkung, vormerkende Person und Auswahl gespeichert, Übergaben ohne mögliche Person halten "
                           "die Löschung als „Löschung fällig“ an. Einladungsadressen einer Liste: bis zur "
                           "Annahme, zum Zurückziehen oder Ablauf, höchstens 30 Tage. Persönliche Einladungslinks zu einer Befragung (Name, "
                           "gegebenenfalls Adresse, Rolle, Ende des Zugangs; Link nur als Prüfwert): ebenso höchstens 30 Tage; "
                           "am Ende des Zugangs endet die Beteiligung, ein nur so entstandenes Konto wird gesperrt wie ein "
                           "befristetes. Einladungslinks der Plattform (nur Prüfwert, "
                           "Notiz, Zähler) und Gründungslinks: bis 30 Tage nach Ablauf oder Nutzung. Anträge auf mehr Plätze: bis die "
                           "Organisation gelöscht wird. Für „Wann Forschende arbeiten“ (Administration › Befragungen) "
                           "bleibt je Stunde nur die Zahl der darin genutzten Anmeldungen, ohne Konto, Sitzung oder "
                           "genauere Uhrzeit; sie wird nach 400 Tagen gelöscht.",
                           "Until the account is deleted (by the person or by admins); then only number, internal id and "
                           "date remain; memberships, home and admin role in organisations go with the account. Email "
                           "address and password hash also when the person removes this sign-in on the page “Account › Profile and sign-in” "
                           "(only while ORCID is connected); the ORCID iD when the person disconnects it there (only with a password); "
                           "a passkey when the person removes it there or platform admins remove the passkeys of the account. "
                           "Pending accounts (iD and name of a person added before their first sign-in): until the first "
                           "sign-in, deleted by the hourly sweep as soon as no survey, group, organisation, share or address book names "
                           "them. User types limited in time: blocked at the end of the period, deleted after the "
                           "type's deletion period (by default 6 months, courses 3 months) if nothing has to be handed "
                           "over, otherwise admins decide. Marked by organisation admins: blocked at once, deleted after "
                           "30 days by the hourly sweep; until then the mark, the person who marked it and the choices "
                           "are stored, and a handover without a person able to receive it holds the deletion as "
                           "“deletion due”. Invitation addresses of a list: until accepted, withdrawn or "
                           "expired, at most 30 days. Personal invitation links to a survey (name, address if given, role, end of the "
                           "access; the link as a hash only): likewise at most 30 days; at the end of the access the membership "
                           "ends, and an account that came about only this way is blocked as one with a period is. "
                           "Invitation links of the platform (hash, note, counter only) and founding links: until 30 days after "
                           "they expire or are used. Requests for more places: until the organisation is deleted. For “When "
                           "researchers work” (Administration › Surveys) only the number of sign-ins used per hour remains, "
                           "without account, session or a finer time; it is deleted after 400 days."),
         "controller": owner,
         "basis": de_en("Art. 6 Abs. 1 lit. b DSGVO (Nutzungsbedingungen); bei öffentlichen Stellen ggf. lit. e",
                        "Art. 6 (1) (b) GDPR (terms of use); for public bodies possibly (e)")},
        {"name": de_en("Teilnahme an Befragungen", "Taking part in surveys"),
         "purpose": de_en("Wissenschaftliche Datenerhebung und Auswertung der Forschenden.",
                          "Scientific data collection and analysis by the researchers."),
         "subjects": de_en("Teilnehmende; je nach Befragung auch Beschäftigte (Befragungen von Mitarbeitenden), "
                           "Studierende oder andere Gruppen, die die Forschenden einladen",
                           "Participants; depending on the survey also employees (staff surveys), students or other "
                           "groups the researchers invite"),
         "data": de_en("Antworten mit Freitexten (je nach Fragen auch besondere Kategorien nach Art. 9, z. B. das "
                       "Geburtsland der Eltern aus den demografischen Standardfragen als Hinweis auf die ethnische "
                       "Herkunft; Geburtsmonat und -jahr machen mit Bundesland, Haushaltsgröße oder Beruf Personen in "
                       "kleinen Stichproben erkennbar, die Konstruktkarten sagen das), Zeitpunkte, "
                       "Sprache der Teilnahme mit Wechseln unterwegs; je nach Einstellung: grobe Geräteangaben in Klassen, Seitenzeiten, Fensterwechsel und Einfügen "
                       "(nur Anzahl), URL-Parameter (z. B. Panel-Kennung), Land und Bundesland aus der IP-Adresse (die "
                       "Adresse selbst wird nicht gespeichert), Standort in gewählter Genauigkeit, Sprachaufnahmen, hochgeladene Fotos, Bilder und PDF-Dateien mit Beschreibungen (Bilder ohne Metadaten neu geschrieben), Nachrichten eines KI-Chats mit den Antworten der KI, "
                       "Zeichnungen, Abspielprotokolle von Videos, Werte aus externen Abschnitten; Hash des Löschcodes; "
                       "Sitzungs-Cookie. Unvollständige Mehrfachauswahlen werden bei Zurück oder Sprachwechsel als "
                       "Entwurf für die erneute Anzeige gespeichert, nicht ausgewertet und beim Abschluss oder Ablehnen entfernt.",
                       "Answers with free texts (depending on the questions also special categories under Art. 9, e.g. "
                       "the parents' country of birth from the demographic standard questions as a hint at ethnic "
                       "origin; month and year of birth together with federal state, household size or occupation make "
                       "people recognisable in small samples, the construct cards say so), "
                       "times, language of the participation with changes on the way; depending on the settings: coarse device classes, page times, leaving the window and "
                       "pasting (counts only), URL parameters (e.g. a panel id), country and federal state from the IP "
                       "address (the address itself is not stored), location at the chosen precision, voice recordings, uploaded photos, images and PDF files with descriptions (images written anew without metadata), "
                       "the messages of an AI chat with the answers of the AI, "
                       "drawings, playback logs of videos, values from external sections; hash of the deletion code; "
                       "session cookie. Incomplete multiple selections are stored as drafts on Back or language changes, "
                       "restored for display, excluded from analysis and removed on completion or refusal."),
         "recipients": de_en("Beteiligte nach Rolle (Rohdaten nur Bearbeiten und Verwalten); Dashboard-Links nur "
                             "zusammengefasst; externe Dienste nur, wenn die Befragung sie nutzt (Abschnitt 5). Wellen "
                             "eines Längsschnitts werden über den persönlichen Code verknüpft: im Export nur mit "
                             "Bearbeiten in jeder Welle, auf der Ergebnisseite zusammengefasst nur mit Leserecht in jeder "
                             "Welle; beides steht im Zugriffsprotokoll.",
                             "Members by role (raw data only Edit and Manage); dashboard links aggregated only; outside "
                             "services only when the survey uses them (section 5). Waves of a longitudinal study are "
                             "linked by the personal code: in the export only with Edit in every wave, on the results "
                             "page aggregated only with read access to every wave; both are in the access log."),
         "deletion": de_en("Je Befragung ab Feldende: Kennungen und Kontaktangaben (Voreinstellung 6 Monate), alle "
                           "Antworten (Voreinstellung 10 Jahre); vorher jederzeit durch die Teilnehmenden (15 Minuten nach Ende im "
                           "Browser, danach mit Löschcode, sofern die Befragung einen vergibt) oder die Forschenden.",
                           "Per survey from the end of fieldwork: identifiers and contact data (default 6 months), all "
                           "answers (default 10 years); earlier at any time by the participants (15 minutes after completion in the browser, "
                           "then with the deletion code, if the survey issues one) or the researchers."),
         "controller": researchers + " " + de_en(
             "Führen Forschende mehrerer Einrichtungen eine Befragung gemeinsam durch, sind die Einrichtungen gemeinsam "
             "Verantwortliche (Art. 26 DSGVO) und legen in einer Vereinbarung fest, wer welche Pflichten erfüllt.",
             "If researchers of several institutions run a survey together, the institutions are joint controllers "
             "(Art. 26 GDPR) and set out in an arrangement who fulfils which obligations."),
         "basis": consent},
        {"name": de_en("Gemeinsame Auswertung validierter Konstrukte", "Pooled analysis of validated constructs"),
         "purpose": de_en("Metaanalysen über Befragungen hinweg.", "Meta-analyses across surveys."),
         "subjects": de_en("Teilnehmende von Befragungen mit Konstrukten", "Participants of surveys with constructs"),
         "data": de_en("Antworten auf die Konstrukte und die Standardfragen Alter und Geschlecht, Sprache, Monat, "
                       "Version; mit Ersatzkennungen (eigener Schlüssel POOL_KEY). Nicht die demografischen "
                       "Standardfragen nach RatSWD (Bildung, Einkommen, Herkunft usw.; constructs.pooled).",
                       "Answers to the constructs and the standard questions age and gender, language, month, version; "
                       "with substitute identifiers (own key POOL_KEY). Not the demographic standard questions after "
                       "RatSWD (education, income, origin etc.; constructs.pooled)."),
         "recipients": de_en("Admins (Reiter Konstrukte); veröffentlicht nur zusammengefasst.",
                             "Admins (tab Constructs); published only aggregated."),
         "deletion": de_en("Zusammengeführte Dateien höchstens 10 Jahre; gelöschte Antworten fallen heraus.",
                           "Merged files at most 10 years; deleted answers drop out."),
         "controller": owner,
         "basis": de_en("Einwilligung (Art. 6 Abs. 1 lit. a DSGVO), fester Absatz der Einwilligung",
                        "Consent (Art. 6 (1) (a) GDPR), fixed paragraph of the consent")},
        {"name": de_en("Live-Sitzungen", "Live sessions"),
         "purpose": de_en("Abstimmungen und Fragen in Veranstaltungen.", "Votes and questions in events."),
         "subjects": de_en("Teilnehmende einer Live-Sitzung, meist Studierende einer Lehrveranstaltung oder Publikum "
                           "einer Veranstaltung", "Participants of a live session, mostly students of a course or the "
                           "audience of an event"),
         "data": de_en("Stimmen, Geräte-Cookie (vom Server vergebene, signierte Gerätekennung, auch im lokalen Speicher des Browsers), auf Wunsch ein Spitzname (mit der Teilnahme gespeichert, nie im Export); "
                       "Fragen im Fragenkanal ohne Personenbezug, mit der Folie beim Absenden; Emoji-Reaktionen als "
                       "Zähler je Folie (frühere „Unklar“-Klicks zählen als 😕); eigene Klicks und Stimmen in befragungsbezogenen serverseitigen Gerätemarken (höchstens sieben Tage). "
                       "Stiftnotizen der Vortragenden auf Präsentationsfolien (Striche mit Stiftdruck je Durchgang und Folie, "
                       "ohne Handschrifterkennung; der Laserpunkt nur für zwei Sekunden): Inhalt der Forschenden, keine Daten "
                       "der Teilnehmenden. Notizen des Publikums zu Präsentationsfolien (nur mit „Notizen und Herunterladen "
                       "erlauben“): getippter Text und Striche bleiben im Browser des Geräts (IndexedDB); für „Folien mit "
                       "Notizen herunterladen“ einmal an den Server geschickt, dort nur im Arbeitsspeicher zum PDF verarbeitet "
                       "und sofort verworfen (Verarbeitung im Speicher ohne Ablage: keine Tabelle, kein Protokoll); gezählt wird "
                       "nur ein PDF je Gerät und Minute (rate_hit).",
                       "Votes, device cookie (a device identifier issued and signed by the server, also in the browser's local storage), a nickname if wished (stored with the participation, never in the export); "
                       "questions in the Q&A without reference to a person, with the slide at sending; emoji reactions "
                       "as counts per slide (former “Unclear” taps count as 😕); own taps and votes in server-side device receipts scoped to a survey (at most seven days). "
                       "The presenter's pen notes on presentation slides (strokes with pen pressure per run and slide, "
                       "no handwriting recognition; the laser dot for two seconds only): the researchers' content, no data "
                       "of participants. The audience's notes on presentation slides (only with “Allow notes and "
                       "downloading”): typed text and strokes stay in the device's browser (IndexedDB); for “Download slides "
                       "with notes” sent to the server once, turned into the PDF there in memory only and discarded at once "
                       "(processing in memory without storage: no table, no log); only one PDF per device and minute is "
                       "counted (rate_hit)."),
         "recipients": de_en("Beteiligte nach Rolle; Ergebnisse auf dem Präsentationsbildschirm.",
                             "Members by role; results on the presentation screen."),
         "deletion": de_en("Wie Teilnahmen der Befragung, mit der Frist für die Antworten (gezählt ab der letzten Teilnahme, "
                            "weil eine Live-Abstimmung nie geschlossen wird; Einstellungen › Datenschutz und Aufbewahrung) auch die "
                            "Fragen aus dem Publikum, Reaktionen je Folie; serverseitige Gerätemarken höchstens sieben Tage, Beispielvorschauen "
                            "getrennt von gespeicherten Testdurchläufen eine Stunde, Netzwerkmarken für neue Teilnahmen zwei Stunden. "
                            "Zuweisungszähler in Paradaten identifizieren keine Person und sind kein Betrugsnachweis. "
                            "Stiftnotizen gehen mit ihrem Durchgang („Löschen“ beim Durchgang, „Alles zurück“) und mit der Abstimmung.",
                            "As participations of the survey, with the period for the answers (counted from the last "
                            "participation, as a live poll is never closed; Settings › Data protection and retention) also the "
                            "questions from the audience and reactions per slide; server-side device receipts at most seven days, example "
                            "previews separately from stored test runs one hour, network receipts for new participations two hours. "
                            "Assignment counts in paradata do not identify a person or prove fraud. "
                            "Pen notes go with their run (“Delete” at the run, “Start over”) and with the poll."),
         "controller": researchers, "basis": consent},
        {"name": de_en("Interviews eines Interviewleitfadens", "Interviews of an interview guide"),
         "purpose": de_en("Qualitative Forschung der Forschenden.", "Qualitative research by the researchers."),
         "subjects": de_en("Interviewte Personen", "Interviewees"),
         "data": de_en("Kennung, Datum und Form, Dauer (von der Interviewuhr gemessen und, falls korrigiert, die korrigierte mit Name der Person, die korrigiert hat, und Zeitpunkt), Art der Einwilligung, Notizen (je Leitfrage und zum ganzen Interview) und Zeitmarken, Häkchen je Leitfrage (Aspekte, "
                       "gestellte Fragen, ob eine konkrete Frage zutraf), Ergebnisse von Aufgaben im Gespräch (Rangfolge, "
                       "Kartensortierung, Bewertung, Bildauswahl; mit der Zeit der Interviewuhr, mit dem Teilnehmerbildschirm "
                       "auch, dass es dort gegeben und ob es von den Interviewenden geändert wurde, und die Zeit vom Zeigen bis "
                       "zum Ergebnis), Kurzfragebogen, "
                       "Tonaufnahme (im Interview aufgenommen, auf Wunsch mit dem Ton eines geteilten Tabs oder Bildschirms der Videokonferenz, oder aus einer Videokonferenz hochgeladen; nur Ton, mit Herkunft und "
                       "Sprecher je Datei), Transkript mit Name der Person, die es als geprüft markiert, und Transkriptkopf "
                       "(Ort der Aufnahme und Angaben zur interviewten Person aus dem Kurzfragebogen, für den Export als "
                       "Word und PDF; nur Forschende exportieren), Bestätigung, dass alle Sprechenden eingewilligt haben. Bei Texten aus "
                       "einem früheren Projekt („Texte hochladen“, PDF, Word, Text oder Untertitel) nur Kennung aus dem "
                       "Dateinamen, Dateiname, Text und die Bestätigung der hochladenden Person, dass eine "
                       "Rechtsgrundlage vorliegt und die Texte pseudonymisiert sind (wer, wann); die Datei selbst wird "
                       "nicht gespeichert. Fallvariablen, die die Forschenden selbst benennen und je Interview oder Text "
                       "eintragen oder aus einer Tabelle einlesen (etwa Altersgruppe, Jahr, Standort). Nicht anonym.",
                       "Identifier, date and form, duration (measured by the interview clock and, if corrected, the corrected one with the name of the person who corrected it and the time), kind of consent, notes (per guide question and on the whole interview) and time marks, ticks per guide question (aspects, "
                       "questions asked, whether a specific question applied), results of tasks in the conversation (ranking, "
                       "card sorting, rating, image choice; with the time on the interview clock, with the participant screen "
                       "also that it was given there and whether the interviewers changed it, and the time from showing it to "
                       "the result), short questionnaire, audio "
                       "recording (recorded in the interview, if wished with the sound of a shared tab or screen of the video conference, or uploaded from a video conference; sound only, with origin and speaker "
                       "per file), transcript with the name of the person who marks it as checked, and transcript head "
                       "(place of recording and details of the interviewee from the short questionnaire, for the export "
                       "as Word and PDF; only researchers export), confirmation that everyone who speaks consented. For texts from "
                       "an earlier project (“Upload texts”, PDF, Word, text or subtitles) only the identifier from the "
                       "file name, the file name, the text and the uploading person's confirmation that there is a legal "
                       "basis and the texts are pseudonymised (who, when); the file itself is not stored. Case variables "
                       "the researchers name themselves and fill in per interview or text or read from a table (such as "
                       "age group, year, site). Not anonymous."),
         "recipients": de_en("Beteiligte mit Bearbeiten oder Verwalten; die Interviewenden des jeweiligen Interviews "
                             "(Interviewlink) bis zur Übergabe; Interviewlinks mit dem Recht „sieht: alle Interviews“ "
                             "zum Lesen (ohne Tonaufnahmen); die Mitglieder einer Auswertung („Interviews kodieren“) "
                             "die Transkripte, die sie dort sehen; Transkriptionsserver des Betreibers, wenn eingeschaltet.",
                             "Members with Edit or Manage; the interviewers of the respective interview (interviewer link) "
                             "until it is handed over; interviewer links with the right “sees: all interviews” "
                             "to read (without audio recordings); the members of an analysis (“Coding interviews”) the transcripts "
                             "they see there; the operator's transcription server when switched on."),
         "deletion": de_en("Ab Ende des Interviews (ein hochgeladener Text: ab dem Hochladen): Tonaufnahme nach eigener Frist (Voreinstellung: bis das Transkript "
                           "geprüft ist), übrige Angaben nach der Frist des Leitfadens (Voreinstellung 10 Jahre). Auf dem "
                           "Interviewgerät: Was den Server noch nicht erreicht hat (Tonstücke, Notizen, Antworten), bleibt im "
                           "lokalen Speicher des Browsers, bis der Server es bestätigt, auch über einen Verbindungsabbruch oder "
                           "einen geschlossenen Tab hinweg; danach wird es dort gelöscht. Für das Öffnen ohne Verbindung "
                           "(Service Worker) außerdem eine Kopie der Interviewseite mit den Notizen und der Stand des "
                           "Interviews bis zu seinem Ende, höchstens 12 Stunden nach der letzten Nutzung. Wartende Tonstücke "
                           "lassen sich auf Wunsch als Datei sichern; diese Datei verwaltet die Person auf ihrem Gerät selbst "
                           "und löscht sie nach dem Einlesen. Offline-Modus (je Leitfaden): Der Server "
                           "reserviert vorab Plätze (pid, Kennung, Löschcode) für ein Gerät, ohne Zeile in der Datenbank; "
                           "das Gerät hält die ohne Netz geführten Interviews mit einer PIN verschlüsselt (AES-GCM, "
                           "Schlüssel aus PBKDF2, ohne Generalschlüssel) bis zur Übertragung, höchstens sieben Tage; "
                           "danach verfallen Paket und unbenutzte Plätze. Ein Löschcode gilt schon vor der Übertragung.",
                           "From the end of the interview (an uploaded text: from the upload): recording after its own period (default: until the transcript "
                           "is checked), everything else after the guide's period (default 10 years). On the interview "
                           "device: what has not reached the server yet (audio pieces, notes, answers) stays in the browser's "
                           "local storage until the server confirms it, also across a lost connection or a closed tab; then "
                           "it is deleted there. For opening without a connection (service worker) also a copy of the "
                           "interview page with the notes and the state of the interview until it ends, at most 12 hours "
                           "after its last use. Waiting audio pieces can be saved as a file on request; the person manages "
                           "that file on their device and deletes it after reading it in. Offline mode (per "
                           "guide): the server reserves places (pid, identifier, deletion code) for one device in advance, "
                           "without a database row; the device keeps the interviews conducted without a network encrypted "
                           "with a PIN (AES-GCM, key from PBKDF2, no master key) until the transfer, at most seven days; then "
                           "the pack and unused places expire. A deletion code works even before the transfer."),
         "controller": researchers,
         "basis": de_en("Einwilligung der interviewten Person, eingeholt von den Forschenden; für eine Tonaufnahme die "
                        "Einwilligung aller Sprechenden (§ 201 StGB)",
                        "Consent of the interviewee, obtained by the researchers; for an audio recording the consent of "
                        "everyone who speaks (section 201 German Criminal Code)")},
        {"name": de_en("Interviewlinks", "Interviewer links"),
         "purpose": de_en("Interviews durch beauftragte Personen ohne Konto führen lassen.",
                          "Having interviews conducted by engaged people without an account."),
         "subjects": de_en("Interviewende ohne Konto", "Interviewers without an account"),
         "data": de_en("Name oder Kürzel (von den Forschenden eingetragen), Hash des Links, Art der Geräte, Zeit der ersten "
                       "und letzten Nutzung, bestätigte Fassung der Hinweise; Sitzungs-Cookie mit Zugang, Gerät und letzter "
                       "Anfrage; Fehlversuche wie andere Fehlversuche nur als Kurzwert der Adresse.",
                       "Name or initials (entered by the researchers), hash of the link, kind of devices, time of first and "
                       "last use, confirmed version of the notes; session cookie with access, device and last request; "
                       "failed attempts like other failed attempts only as a hash of the address."),
         "recipients": de_en("Beteiligte mit Bearbeiten oder Verwalten des Leitfadens.", "Members with Edit or Manage on the guide."),
         "deletion": de_en("Mit dem Löschen des Zugangs oder des Leitfadens; der Name bleibt in den Interviews als Angabe, "
                           "wer sie geführt hat. Sitzungen enden nach 60 Minuten ohne Aktivität (eine geöffnete "
                           "Seite zum Kodieren zählt als Aktivität), spätestens nach sieben Tagen.",
                           "With the deletion of the access or the guide; the name stays in the interviews as who conducted "
                           "them. Sessions end after 60 minutes without activity (an open coding page counts as activity), "
                           "after seven days at the latest."),
         "controller": researchers,
         "basis": de_en("Durchführung des Forschungsvorhabens im Auftrag der Forschenden (Art. 6 Abs. 1 lit. b oder e DSGVO, "
                        "je nach Verhältnis zur Einrichtung)", "Carrying out the research project on behalf of the researchers "
                        "(Art. 6(1)(b) or (e) GDPR, depending on the relation to the institution)")},
        {"name": de_en("Interviews kodieren", "Coding interviews"),
         "purpose": de_en("Textstellen der Transkripte gemeinsam Kategorien zuordnen, etwa in einer Lehrveranstaltung: "
                          "Lehrende geben Hauptkategorien vor, Studierende ergänzen Unterkategorien.",
                          "Assigning passages of the transcripts to categories together, e.g. in a course: teachers set "
                          "main categories, students add subcategories."),
         "subjects": de_en("Kodierende (Forschende, Mitglieder, Interviewende) und Mitglieder mit der Rolle „Lesen“; "
                           "mittelbar die interviewten Personen", "Coders (researchers, members, interviewers) and "
                           "members with the role “Read”; indirectly the interviewees"),
         "data": de_en("Je Auswertung Name und Forschungsfrage; Kategorien mit Name, Definition, Abgrenzung, Autor (Name, "
                       "Konto- oder Linknummer) und Zeit; Verlauf jeder Änderung und jedes Vorschlags mit Namen und Zeit; "
                       "Mitglieder (Konto, Gruppe oder Interviewlink) mit ihrer Rolle (Kodieren oder Lesen), je Interviewlink sein Recht zu kodieren. Im Interview die kodierten Stellen (Auswertung, Kategorie, "
                       "Position und Wortlaut der Stelle, Name, Zeit), fett hervorgehobene Stellen (Position, Wortlaut, Name, Zeit), die Antworten der gegenseitigen Probe (geprüfte "
                       "Stelle, gewählte Kategorie, Name, Zeit) und, wenn das Team sie zuteilt, wer welche Interviews und Kategorieblöcke prüft (Name), KI-Vorschläge (Stelle, Kategorie, kurze Begründung, wer "
                       "gefragt und wer übernommen oder verworfen hat; nur wo die Auswertung sie erlaubt, nur über den "
                       "eigenen KI-Zugang der fragenden Person), bei Doppelkodierung die Zuweisung (welche Kodierenden), wer "
                       "abgeschlossen hat, und die Entscheidungen zum Vergleich mit Namen und Kommentar; die Einzelkodierungen "
                       "bleiben der jeweiligen Person zugeordnet, und je Kategorie ein Ankerbeispiel und bis zu zwei weitere Beispiele (Wortlaut von Stellen); "
                       "Zusammenführen, Umbenennen, verschobene Stellen (mit Wortlaut, der mit dem Interview geht), Antworten und "
                       "Kommentare im Verlauf mit Namen; je Person, welche Kategorie die Tasten 1 bis 9 zuordnen und wie sie das Diagramm des Kategoriensystems angezeigt haben möchte. Memos (freier Text "
                       "an einer kodierten Stelle, einer Kategorie oder einem Interview, mit Name, Konto- oder Linknummer "
                       "und Zeit; sehen alle, die die Stelle oder das Interview sehen, bei Doppelkodierung erst nach dem "
                       "Abschluss aller). Thematische Fallzusammenfassungen je Interview und Hauptkategorie (freier Text "
                       "mit Name, Konto- oder Linknummer und Zeit, die letzten Schritte zum Zurücknehmen; im Interview, "
                       "bei Doppelkodierung erst nach dem Abschluss aller). Die Transkripte selbst gehören zu „Interviews“.",
                       "Per analysis name and research question; categories with name, definition, delimitation, author "
                       "(name, account or link number) and time; history of every change and proposal with names and time; "
                       "members (account, group or interviewer link), per interviewer link its right to code. In the interview the coded passages (analysis, category, position "
                       "and wording of the passage, name, time), passages printed bold (position, wording, name, time), the answers of the mutual check (passage checked, category "
                       "chosen, name, time) and, where the team assigns it, who checks which interviews and category blocks (name), AI suggestions (passage, category, short reason, who asked and who "
                       "accepted or discarded; only where the analysis allows them, only over the own AI access of the "
                       "person asking), with double coding the assignment (which coders), who has finished, and the "
                       "decisions of the comparison with names and comments; the single codings stay assigned to their "
                       "person, and per category an anchor example and up to two further examples (wording of passages); merging, renaming, passages moved (with their wording, which goes with the interview), "
                       "answers and comments in the history with names; per person which category the keys 1 to 9 assign and how they want the diagram of the category system shown. Memos (free text at a coded passage, a category or "
                       "an interview, with name, account or link number and time; seen by everyone who sees the passage or "
                       "the interview, with double coding only once everyone has finished). Thematic case summaries per "
                       "interview and main category (free text with name, account or link number and time, the last steps "
                       "for undoing; in the interview, with double coding only once everyone has finished). The transcripts "
                       "themselves belong to “Interviews”."),
         "recipients": de_en("Beteiligte mit Bearbeiten oder Verwalten des Leitfadens, auch als Export für QDA-Programme "
                             "(.qdpx mit Transkripten, kodierten Stellen, Memos und den Namen der Kodierenden) und als Excel-Tabelle des "
                             "Kategoriensystems (Zitate der kodierten Stellen mit Fundstelle, Memos und den Namen der Kodierenden), "
                             "dazu das Kategoriensystem allein als CSV (Definitionen, Ankerbeispiele mit Fundstelle); "
                             "nur sie exportieren; "
                             "die Mitglieder der Auswertung.",
                             "Members with Edit or Manage on the guide, also as an export for QDA software (.qdpx with "
                             "transcripts, coded passages, memos and the names of the coders) and as an Excel table of the category "
                             "system (quotes of the coded passages with their location, memos and the names of the coders), and the "
                             "category system alone as CSV (definitions, anchor examples with their location); only "
                             "they export; the members of the "
                             "analysis."),
         "deletion": de_en("Kodierte Stellen, Proben, Anker- und weitere Beispiele und Memos an Interview und Stellen mit dem Interview "
                           "(Löschantrag, Frist, Leitfaden), Memos an einer Stelle auch mit der Stelle; die übrigen Angaben mit "
                           "dem Löschen der Auswertung oder des Leitfadens; ein gelöschtes Memo bleibt einen Tag für "
                           "„Rückgängig“; ein gelöschtes Konto verliert seine Mitgliedschaften, seine Memos und seine "
                           "Kontonummer an den Einträgen, die Namen bleiben als Angabe, wer sie gemacht hat.",
                           "Coded passages, checks, anchor and further examples and memos at the interview and its passages with the interview "
                           "(deletion request, period, guide), memos at a passage also with the passage; everything else with "
                           "the deletion of the analysis or the guide; a deleted memo stays one day for “Undo”; a deleted "
                           "account loses its memberships, its memos and its account number on the entries, the names stay as "
                           "who made them."),
         "controller": researchers,
         "basis": de_en("Durchführung des Forschungsvorhabens oder der Lehrveranstaltung im Auftrag der Forschenden (Art. 6 "
                        "Abs. 1 lit. b oder e DSGVO, je nach Verhältnis zur Einrichtung); die Forschenden sorgen dafür, dass "
                        "die Kodierenden und Lesenden zur Verschwiegenheit verpflichtet sind",
                        "Carrying out the research project or course on behalf of the researchers (Art. 6(1)(b) or (e) GDPR, "
                        "depending on the relation to the institution); the researchers make sure the coders and readers are "
                        "bound to confidentiality")},
        {"name": de_en("Teilnehmerbildschirm im Interview", "Participant screen in the interview"),
         "purpose": de_en("Die interviewte Person löst eine Aufgabe des Leitfadens oder füllt den Kurzfragebogen auf "
                          "ihrem eigenen Gerät aus, auch im Videogespräch.", "The interviewee solves a task of the guide or "
                          "fills in the short questionnaire on their own device, also in a video interview."),
         "subjects": de_en("Interviewte Personen", "Interviewees"),
         "data": de_en("Im Interview (Response.interview): Hash des Links, Zeit seiner Erzeugung, Konto, für das er erzeugt "
                       "wurde, eine zufällige Gerätekennung der Verbindung, Zeit der letzten Anfrage des Geräts, die "
                       "freigegebene Aufgabe oder der Kurzfragebogen; das Ergebnis und die Antworten wie im Interview eingetragene, mit "
                       "dem Vermerk, dass sie vom Teilnehmerbildschirm kamen. Im Browser des Geräts ein "
                       "technisch notwendiges Sitzungs-Cookie mit Interview, Gerätekennung und Anfang des Hashs. Keine "
                       "Angaben zum Gerät, keine IP-Adresse; Fehlversuche mit einem Link und gesendete Ergebnisse je Absender "
                       "nur als Kurzwert der Adresse (Ratenbegrenzung); im Server-Log Öffnen und Abweisen eines Links ohne "
                       "Link und ohne Adresse.",
                       "In the interview (Response.interview): hash of the link, time it was made, account it was made "
                       "for, a random device identifier of the connection, time of the device's last request, the task "
                       "or the short questionnaire released; the result and the answers like those entered in the interview, with "
                       "the note that they came from the participant screen. In the device's browser a technically "
                       "necessary session cookie with interview, device identifier and the start of the hash. No details "
                       "of the device, no IP address; failed attempts with a link and results sent per sender only as a "
                       "hash of the address (rate limit); in the server log opening and refusing a link, without the link "
                       "and without an address."),
         "recipients": de_en("Wie die Interviews: Beteiligte mit Bearbeiten oder Verwalten; die Interviewenden des "
                             "jeweiligen Interviews.", "As the interviews: members with Edit or Manage; the interviewers of "
                             "the respective interview."),
         "deletion": de_en("Die Verbindung endet mit dem Interview, beim Trennen, mit einem neuen Link und spätestens nach "
                           "6 Stunden (ungeöffnet nach 30 Minuten); ihre Angaben gehen beim Beenden des Interviews oder "
                           "Trennen. Das Ergebnis geht mit dem Interview (Frist des Leitfadens, Löschcode).",
                           "The connection ends with the interview, on disconnecting, with a new link and after 6 hours at "
                           "the latest (unopened after 30 minutes); its details go when the interview is ended or the screen "
                           "disconnected. The result goes with the interview (the guide's period, deletion code)."),
         "controller": researchers,
         "basis": de_en("Einwilligung der interviewten Person, eingeholt von den Forschenden (die Vorlage „Information und "
                        "Einwilligung“ nennt den Teilnehmerbildschirm)", "Consent of the interviewee, obtained by the "
                        "researchers (the template “Information and consent” names the participant screen)")},
        {"name": de_en("Tagebuchstudien mit der App", "Diary surveys with the app"),
         "purpose": de_en("Wiederholte kurze Befragungen im Alltag (Experience Sampling) der Forschenden.",
                          "Repeated short surveys in daily life (experience sampling) by the researchers."),
         "subjects": de_en("Teilnehmende einer Tagebuchstudie", "Participants of a diary survey"),
         "data": de_en("Auf dem Telefon zusätzlich Studienbeschreibung, Studienkontakt, Übertragungsstatus und begrenzte Eingabeentwürfe im Android-Zwischenzustand (keine Cloud-Sicherung); Mikrofon/Standort nur mit Freigabe bei entsprechender Frage, keine Hintergrundaufnahme. Antworten je Eintrag, verbunden über eine zufällige Personenkennung (pseudonym); Teil, Nummer und "
                       "Tag des Eintrags, Zeitpunkt der Abfrage und der Benachrichtigung, ob nach einer Erinnerung oder "
                       "ohne Verbindung beantwortet, Beginn und Ende (ohne Verbindung: Angaben des Telefons), Eingang "
                       "beim Server, eine zufällige Kennung der Antwort aus der App (gegen doppeltes Speichern), "
                       "Zeitzone; ohne Verbindung beantwortete Einträge "
                       "liegen bis zur Speicherbestätigung oder zum Entfernen der Studie in der App; Ruhezeiten der Person für zufällige Abfragen, Pausen, die die Forschenden einlegen, mit dem Zeitpunkt des Fortsetzens; zur "
                       "Person Zeitraum, Stand, Zeitpunkt des Verlassens oder des Beendens durch die Forschenden, Sprache, Zeitzonen mit dem Tag des Wechsels, "
                       "letzter Abgleich, letzter Abruf der Seiten für Antworten ohne Verbindung und der Hash ihres "
                       "App-Schlüssels; bei persönlichen Codes, welcher Code zu welcher Personenkennung gehört, die "
                       "Freigabe zum Wiederverbinden und der Zeitpunkt des letzten Wiederverbindens. Keine "
                       "Gerätekennung. Personenbezogene Inhalte richten sich nach den Fragen und der Einwilligung der Studie. Personenbezogene Zugangsrevision und Prüfwerte von "
                       "Fragebogenlinks; die Links sind zwölf Stunden gültig, abgelaufene Prüfwerte werden beim nächsten "
                       "Wartungslauf gelöscht. Personenbezogene Offline-Seitenbelege mit Fassung und "
                       "Zufallsreihenfolge für 30 Tage; Originalfelder ungültiger oder inkompatibler Antworten zur Prüfung "
                       "durch Bearbeitende, bei Korrekturen mit Begründung, Zeitpunkt und Bearbeitendenkennung.",
                       "On the phone also study summary/contact, transfer status and bounded drafts in Android saved instance state (no cloud backup); microphone/location only with permission for a relevant question, no background recording. Answers per entry, linked by a random person identifier (pseudonymous); part, number and day of the "
                       "entry, time of the prompt and of the notification, whether answered after a reminder or without "
                       "a connection, start and end (without a connection: what the phone says), arrival at the server, "
                       "a random identifier of the answer from the app (against storing it twice), time zone; entries "
                       "answered without a connection stay in the app until "
                       "confirmed as stored or the study is removed; the person's quiet hours for random prompts, pauses set by the researchers with the moment of resuming; for the person the "
                       "period, status, when they left or the researchers ended their study, language, time zones with the day of each change, last "
                       "synchronisation, last fetch of the pages for answers without a connection and the hash of their "
                       "app key; with personal codes, which code belongs to which person identifier, the release to "
                       "connect again and when they last connected again. No device identifier. Personal content depends on the questions and the study consent. Person-scoped access revision and hashes of questionnaire links; links are valid for twelve "
                       "hours and expired hashes are deleted during the next maintenance run. Person-scoped offline page "
                       "receipts with version and random order for 30 days; original fields "
                       "of invalid or incompatible submissions for editor review, corrections with clarification, time and editor ID."),
         "recipients": de_en("Beteiligte nach Rolle; veröffentlichte Daten nur mit neu vergebener Personennummer.",
                             "Members by role; published data only with a newly assigned person number."),
         "deletion": de_en("Wie Teilnahmen der Befragung; „Meine Antworten löschen“ in der App und der Löschcode löschen "
                           "alle Einträge der Person, auch ihre Zeilen in gesicherten Exportständen; nie beendete Beitritte nach 7 Tagen auf "
                           "demselben Weg.",
                           "As participations of the survey; “Delete my answers” in the app and the deletion code delete "
                           "all entries of the person, also their rows in saved export states; joins never finished after 7 days in the same "
                           "way."),
         "controller": researchers, "basis": consent},
        {"name": de_en("Einladungen und getrennte Kontaktangaben", "Invitations and separate contact data"),
         "purpose": de_en("Einladen per E-Mail; Kontaktangaben z. B. für Verlosungen getrennt von den Antworten.",
                          "Inviting by email; contact data e.g. for prize draws kept apart from the answers."),
         "subjects": de_en("Eingeladene Personen, Teilnehmende", "Invited people, participants"),
         "data": de_en("E-Mail-Adresse und Name der Einladung (nach Abmeldung nur ein gesalzener Hash); Angaben des "
                       "Kontaktabschnitts ohne Verbindung zur Teilnahme, ohne Zeitstempel.",
                       "Email address and name of the invitation (after opting out only a salted hash); data of the "
                       "contact section without a link to the participation, without a timestamp."),
         "recipients": de_en("Beteiligte mit Verwalten; Mail-Relay.", "Members with Manage; mail relay."),
         "deletion": de_en("Mit der Frist für Kennungen und Kontaktangaben; Postausgang nach dem Versand geleert.",
                           "With the period for identifiers and contact data; outbox emptied after sending."),
         "controller": researchers, "basis": consent},
        {"name": de_en("Eigene Links je Person (Anwerbung in der Lehre)", "Own links per person (recruiting in teaching)"),
         "purpose": de_en("Lehre und Leistungsnachweis: sehen, wie viele Teilnahmen jede werbende Person und jede Gruppe "
                          "gewonnen hat, gegen ein Soll; auf Wunsch nimmt eine Gruppe mit erreichtem Soll niemanden mehr auf.",
                          "Teaching and assessment: seeing how many participations each recruiting person and each group "
                          "gained, against a target; on request a group that reached its target takes nobody more."),
         "subjects": de_en("Werbende Personen, z. B. Studierende eines Seminars", "Recruiting people, e.g. students of a seminar"),
         "data": de_en("Name der Person und ihrer Gruppe, zufälliger Code ihres Links, Zahl der Teilnahmen über den Link "
                       "(begonnen, abgeschlossen, verwertbar) und das Soll; in den Antworten nur der Code, im Datenexport "
                       "weder Namen noch Gruppen.",
                       "Name of the person and of their group, random code of their link, number of participations through "
                       "the link (started, completed, usable) and the target; in the answers only the code, in the data "
                       "export neither names nor groups."),
         "recipients": de_en("Beteiligte mit Bearbeiten oder Admin (Namen, Liste als CSV); der Stand-Link einer Person "
                             "zeigt nur ihre eigene Zahl und die Summe ihrer Gruppe, der Stand-Link einer Gruppe nur deren Summe; "
                             "wer den Link „Stand für alle“ hat, sofern Admins ihn anlegen: Gruppen mit ihren Zahlen und, "
                             "je nach Wahl, Personen mit Namen oder nummeriert, ohne Links und Codes; mit dem Bereich „Teilnahmelinks "
                             "verwalten“ eines Programmzugangs ein Programm oder KI-Agent eines Admins der Befragung und "
                             "dessen KI-Anbieter (Namen, Gruppen, Links, Zahlen unter 5 als „< 5“), auf dessen Veranlassung.",
                             "Members with Edit or Admin (names, list as CSV); a person's status link shows only their "
                             "own number and the sum of their group, a group's status link only its sum; whoever has the link “Status for "
                             "everyone”, if admins create it: groups with their numbers and, as chosen, people with names or "
                             "numbered, without links and codes; with the scope “manage participation links” of a "
                             "program access a program or AI agent of an admin of the survey and its AI provider (names, "
                             "groups, links, numbers under 5 as “< 5”), at that admin's request."),
         "deletion": de_en("Namen mit der Frist für Kennungen und Kontaktangaben (Gruppen heißen dann „Gruppe 1“, …) "
                           "oder mit der Befragung; nicht in Befragungsdateien und Kopien.",
                           "Names with the period for identifiers and contact data (groups are then called “Group 1”, …) "
                           "or with the survey; not in survey files and copies."),
         "controller": researchers,
         "basis": de_en("Aufgabe in der Lehre (Art. 6 Abs. 1 lit. e DSGVO mit dem Hochschulrecht) oder Einwilligung der "
                        "werbenden Personen, festzulegen von den Forschenden",
                        "Task in teaching (Art. 6(1)(e) GDPR with higher-education law) or consent of the recruiting "
                        "people, to be set by the researchers")},
        {"name": de_en("Papierfragebögen (Scans)", "Paper questionnaires (scans)"),
         "purpose": de_en("Auf Papier ausgefüllte Fragebögen einlesen und als Teilnahmen übernehmen.",
                          "Reading questionnaires filled in on paper and taking them over as participations."),
         "subjects": de_en("Teilnehmende auf Papier", "Participants on paper"),
         "data": de_en("Scans der Bögen (Graustufen, ohne Metadaten) mit Kreuzen und Handschrift, daraus gelesene und "
                       "abgetippte Antworten, zufällige Bogennummer; keine Namen (der Bogen bittet darum).",
                       "Scans of the sheets (greyscale, without metadata) with ticks and handwriting, the answers read "
                       "and typed in from them, a random sheet number; no names (the sheet asks for that)."),
         "recipients": de_en("Beteiligte mit Bearbeiten oder Verwalten; die Kreuze erkennt der Server selbst. Nur "
                             "wenn Forschende die Handschrift von der KI lesen lassen: Ausschnitte der Schreibfelder nur über "
                             "ihren eigenen KI-Zugang, nie über den Schlüssel der Plattform, an "
                             "den KI-Dienst (KI-Funktionen).",
                             "Members with Edit or Manage; the server reads the ticks itself. Only when researchers have "
                             "the AI read the handwriting: sections of the writing fields, only over their own AI access and "
                             "never over the platform's key, to the AI service (AI "
                             "functions)."),
         "deletion": de_en("Scans nach Wahl der Forschenden sofort, 30 Tage (Voreinstellung) nach der Übernahme oder "
                           "mit den Antworten; außerdem mit der Teilnahme (Löschanfrage), mit beiden Fristen der "
                           "Befragung und mit der Befragung. Seiten ohne Bogen nach 7 Tagen. Die Papierbögen verwahren "
                           "und vernichten die Forschenden.",
                           "Scans as the researchers choose: at once, 30 days (default) after the takeover or with the "
                           "answers; also with the participation (deletion request), with both periods of the survey "
                           "and with the survey. Pages without a sheet after 7 days. The researchers keep and destroy "
                           "the paper sheets."),
         "controller": researchers, "basis": consent},
        {"name": de_en("Kommentare in Vorschau und Pretest", "Comments in preview and pretest"),
         "purpose": de_en("Fragebogen vor dem Feld prüfen.", "Checking the questionnaire before fieldwork."),
         "subjects": de_en("Testende, Forschende", "Testers, researchers"),
         "data": de_en("Kommentartext, Name falls angegeben, Bildschirmfoto (Metadaten entfernt), grobe Angaben zur "
                       "Umgebung.", "Comment text, name if given, screenshot (metadata removed), coarse environment "
                       "information."),
         "recipients": de_en("Beteiligte der Befragung; über einen Programmzugang mit „Befragungen lesen“ Text, Stelle "
                             "und Stand ohne Namen und Bild an das Programm der Person (bei einem KI-Agenten auch an "
                             "dessen KI-Anbieter).", "Members of the survey; through a program access with “read "
                             "surveys” text, place and state without names or image to the person's program (for an AI "
                             "agent also to its AI provider)."),
         "deletion": de_en("Mit der Befragung oder durch die Forschenden.", "With the survey or by the researchers."),
         "controller": researchers,
         "basis": de_en("Berechtigtes Interesse oder Einwilligung der Testenden, festzulegen von den Forschenden",
                        "Legitimate interest or consent of the testers, to be set by the researchers")},
        {"name": de_en("Rückmeldungen und Beschwerden", "Feedback and complaints"),
         "purpose": de_en("Fehler beheben, Beschwerden von Teilnehmenden bearbeiten.",
                          "Fixing errors, handling complaints of participants."),
         "subjects": de_en("Forschende, Teilnehmende", "Researchers, participants"),
         "data": de_en("Text, Seite, Konto der meldenden Person; bei Rückmeldungen freiwillig ein Bildschirmfoto "
                       "(Metadaten entfernt, app/feedback_shots.py); bei Beschwerden Befragung, freiwillig Name und "
                       "E-Mail-Adresse, die Entscheidung der Admins mit Begründung.",
                       "Text, page, account of the reporting person; for feedback voluntarily a screenshot (metadata "
                       "removed, app/feedback_shots.py); for complaints the survey, voluntarily name and email address, "
                       "the admins' decision with its reasons."),
         "recipients": de_en("Admins; das Bild nur Admins der Plattform, nicht an Slack; Slack (ohne Auszug aus Beschwerden; aus Rückmeldungen nur in der ausführlichen Form), wenn eingeschaltet; bei Beschwerden per E-Mail Eingangsbestätigung "
                             "und Entscheidung an die meldende Person, die Entscheidung über eine Maßnahme an die Admins "
                             "der Befragung (Art. 16, 17 DSA).",
                             "Admins; the image only to admins of the platform, not to Slack; Slack (no excerpt of complaints; of feedback only in the detailed form) when switched on; for complaints by email the confirmation of "
                             "receipt and the decision to the reporting person, a decision on a measure to the admins of "
                             "the survey (Art. 16, 17 DSA)."),
         "deletion": de_en("Bild 30 Tage nach der Erledigung (feedback_shots.run, stündlich), sofort mit dem Löschen des Kontos oder durch Admins („Bild entfernen“). Name und E-Mail-Adresse von Beschwerden drei Jahre nach der Erledigung (feedback.forget_contacts, stündlich); Beschwerde, Entscheidung und Fallnummer bleiben als Nachweis.", "Image 30 days after it was settled (feedback_shots.run, hourly), at once when the account is deleted or by admins (“Remove image”). Name and email address of complaints three years after they were settled (feedback.forget_contacts, hourly); complaint, decision and case number stay as the record."),
         "controller": owner,
         "basis": de_en("Art. 6 Abs. 1 lit. b, c oder e DSGVO, vom Verantwortlichen festzulegen",
                        "Art. 6 (1) (b), (c) or (e) GDPR, to be set by the controller")},
        {"name": de_en("Protokoll datenschutzrelevanter Handlungen", "Log of data-protection actions"),
         "purpose": de_en("Nachweis, wer Rohdaten geladen, Zugriffe geändert oder gelöscht hat.",
                          "Proof of who downloaded raw data, changed access or deleted."),
         "subjects": de_en("Forschende, Admins", "Researchers, admins"),
         "data": de_en("Person, Befragungscode, Aktion, Angaben, Zeit; ohne Antworten und Kontaktdaten.",
                       "Person, survey code, action, details, time; without answers and contact data."),
         "recipients": de_en("Admins.", "Admins."),
         "deletion": de_en("Nach 365 Tagen.", "After 365 days."),
         "controller": owner,
         "basis": de_en("Art. 6 Abs. 1 lit. c oder e i. V. m. Art. 5 Abs. 2 und Art. 32 DSGVO",
                        "Art. 6 (1) (c) or (e) with Art. 5 (2) and Art. 32 GDPR")},
        {"name": de_en("KI-Funktionen", "AI functions"),
         "purpose": de_en("Texte, Übersetzungen, Prüfungen, Bilder und Vorschläge für Forschende.",
                          "Texts, translations, reviews, images and suggestions for researchers."),
         "subjects": de_en("Forschende; bei der KI-Kodierhilfe und beim KI-Lesen von Papierbögen Teilnehmende",
                           "Researchers; for the AI coding help and the AI reading of paper sheets participants"),
         "data": de_en("Eingaben der Forschenden (Fragebogentexte, Ideen, Chat); bei der KI-Kodierhilfe Freitextantworten "
                       "(höchstens 150 je Aufruf, je 300 Zeichen, nur echte Teilnahmen); beim KI-Lesen von "
                       "Papierbögen Bildausschnitte der Schreibfelder eines Bogens (ohne Bogennummer, nur nach "
                       "Bestätigung, dass die Teilnehmenden informiert wurden); Verbrauch je Konto und Tag; "
                       "Protokoll der Aufrufe (Zweck, Modell, Tokens, Erfolg, Person, ohne Inhalte) für die Seiten "
                       "„KI-Nutzung aller Konten“ und „KI-Nutzung“; Schalter „Generative KI nutzen“ je Konto; "
                       "eigener KI-Zugang: Anbieter, Adresse, Modell, Schlüssel (verschlüsselt).",
                       "Researchers' input (questionnaire texts, ideas, chat); for the AI coding help free-text answers "
                       "(at most 150 per call, 300 characters each, real participations only); for the AI reading of "
                       "paper sheets image sections of the writing fields of one sheet (without the sheet number, only "
                       "after confirming that the participants were told); usage per account and "
                       "day; log of the calls (purpose, model, tokens, success, person, no content) for the pages "
                       "“AI consumption” and “AI usage”; switch “Use generative AI” per account; "
                       "own AI access: provider, address, model, key (encrypted)."),
         "recipients": de_en("KI-Anbieter (Abschnitt 5), ohne Speicherung beim Anbieter für späteren Abruf (store=False).",
                             "AI provider (section 5), without storage at the provider for later retrieval (store=False)."),
         "deletion": de_en("Verbrauchsstatistik nach 730 Tagen, der Bezug zur Person mit dem Konto; Ergebnisse mit der "
                           "Befragung; eigener KI-Zugang mit „Entfernen“ oder mit dem Konto.", "Usage statistics after 730 "
                           "days, the link to the person with the account; results with the survey; own AI access with "
                           "“Remove” or with the account."),
         "controller": de_en("Betreiber; für Antworttexte der KI-Kodierhilfe die Forschenden, der KI-Anbieter als "
                             "weiterer Auftragsverarbeiter", "Provider of the platform; for answer texts of the AI coding help the "
                             "researchers, the AI provider as a further processor"),
         "basis": de_en("Konten: wie Konten; Antworttexte: Einwilligung, die Forschenden bestätigen die Information",
                        "Accounts: as accounts; answer texts: consent, the researchers confirm the information")},
        {"name": de_en("Programmzugänge (Schnittstelle /api/v1)", "Program access (interface /api/v1)"),
         "purpose": de_en("Forschende laden mit einem persönlichen Token per Skript oder Programm, was sie auch von Hand "
                          "herunterladen dürften: Befragungen, Fragebögen, Datensätze, Ergebnisse, Metadaten, Interviews, "
                          "Transkripte, Kodierungen und Tonaufnahmen, und mit den schreibenden Bereichen, was sie auch "
                          "von Hand dürften: Entwürfe anlegen und bearbeiten, Transkripte, Texte aus früheren Projekten "
                          "(mit Bestätigung der Rechtsgrundlage) und Tonaufnahmen hochladen, Auswertungen anlegen "
                          "(app/api/, app/api_tokens.py). Dieselben Bereiche gelten für die Agenten-Schnittstelle.",
                          "Researchers load with a personal token by script or program what they could also download by "
                          "hand: surveys, questionnaires, data sets, results, metadata, interviews, transcripts, codings "
                          "and audio recordings, and with the writing scopes what they could also do by hand: create and "
                          "edit drafts, upload transcripts, texts from earlier projects (with the legal basis "
                          "confirmed) and audio recordings, create analyses (app/api/, app/api_tokens.py). The same "
                          "scopes hold for the agent interface."),
         "subjects": de_en("Forschende; Teilnehmende und Interviewte (deren Antworten, Transkripte und Aufnahmen)",
                           "Researchers; participants and interviewees (their answers, transcripts and recordings)"),
         "data": de_en("Token je Person nur als Hash, Name, Bereiche, gewählte Befragungen, Ablauf, letzte Nutzung; "
                       "Zähler der Abrufe je Token und Person und Stunde (ohne Inhalte); Protokolleintrag je Abruf mit "
                       "Token-Name, Bereich und Befragung; registrierte Programme und solche mit Metadaten-Dokument von "
                       "zugelassenen Domains (OAuth), Codes für Minuten, die Schnittstelle, für die ein Token gilt; Webhooks "
                       "je Befragung (Adresse, Ereignisse, Schlüssel verschlüsselt, letzter Stand); bei schreibenden Aufrufen mit "
                       "Idempotency-Key die erste Antwort mit Nummer des Tokens und Prüfsummen (ohne Daten Teilnehmender, ohne "
                       "einmal gezeigte Schlüssel); abgerufen werden die Daten der Befragungen im Rahmen der "
                       "Rolle der Person, nie Kontaktdaten Teilnehmender, IP-Adressen, Schlüssel oder Löschcodes.",
                       "Token per person as a hash only, name, scopes, chosen surveys, expiry, last use; counters of the "
                       "requests per token, person and hour (no content); a log entry per request with the token's "
                       "name, scope and survey; registered programs and those with a metadata document from allowed domains "
                       "(OAuth), codes for minutes, the interface a token holds for; webhooks per survey "
                       "(address, events, key encrypted, last state); for writing calls with an Idempotency-Key the first "
                       "answer with the token's number and digests (no data of participants, no keys shown once); what is fetched is the data of the surveys within the person's role, "
                       "never contact data of participants, IP addresses, keys or deletion codes."),
         "recipients": de_en("Das Programm der Person, auf ihre Veranlassung und in ihrer Verantwortung; ein von den "
                             "Admins registriertes oder über eine zugelassene Domain angemeldetes Programm (OAuth, auch ein "
                             "KI-Agent und dessen KI-Anbieter) nach Zustimmung der Person; bei Webhooks die von den "
                             "Admins der Befragung eingetragene Adresse, die nur das Ereignis erhält.",
                             "The person's program, at their request and under their responsibility; a program "
                             "registered by the admins or signed in through an allowed domain (OAuth, also an AI agent and "
                             "its AI provider) after the person agreed; for webhooks the address the "
                             "survey's admins entered, which receives only the event."),
         "deletion": de_en("Token mit Widerruf, 30 Tage nach Ablauf (Standard 90, höchstens 365 Tage), bei "
                           "Passwortwechsel, „Überall abmelden“ oder mit dem Konto; Zähler nach einer Stunde; erste Antworten "
                           "mit Idempotency-Key nach einem Tag; Protokoll nach 365 Tagen.", "Token when revoked, 30 days "
                           "after expiry (90 by default, at most 365 days), on a password change, “sign out everywhere” or "
                           "with the account; counters after an hour; first answers with an Idempotency-Key after a day; "
                           "log after 365 days."),
         "controller": de_en("Forschende für die abgerufenen Daten der Befragung; Betreiber für Token und Protokoll",
                             "Researchers for the fetched data of the survey; provider of the platform for token and log"),
         "basis": de_en("Art. 6 Abs. 1 lit. b DSGVO (Nutzungsbedingungen); für die Daten der Befragung die Grundlage der "
                        "Befragung", "Art. 6 (1) (b) GDPR (terms of use); for the data of the survey the basis of the "
                        "survey")},
        {"name": de_en("Agenten-Schnittstelle", "Agent interface"),
         "purpose": de_en("Forschende lassen einen selbst gewählten KI-Agenten (etwa einen Programmier-Assistenten) ihre "
                          "Fragebögen, Studienpläne, Präregistrierungen, Codebücher, Feldstände und mit „Daten lesen“ die Ergebnisse je "
                          "Frage und der Hypothesen in Zahlen lesen, "
                          "Entwürfe und ihre Übersetzungen bearbeiten (MCP, app/mcp.py); mit dem eigenen Bereich "
                          "„Antworten und Interviews an KI weitergeben“ (texts:ai) auch den Datensatz, offene Antworten, "
                          "geprüfte Transkripte und Kodierungen geschwärzt und den Ergebnisbericht als PDF lesen, mit „Tonaufnahmen lesen“ auch "
                          "Tonaufnahmen (ungeschwärzt), und Kodier-Vorschläge machen, die ein Mensch übernimmt.",
                          "Researchers let an AI agent of their choice (such as a programming assistant) read their "
                          "questionnaires, research plans, pre-registrations, codebooks, fieldwork counts and, with “read data”, the "
                          "results per question and of the hypotheses in numbers and "
                          "edit drafts and their translations (MCP, app/mcp.py); with the separate scope “pass answers "
                          "and interviews to AI” (texts:ai) also read the data set, open answers, checked transcripts "
                          "and codings, masked, and the results report as PDF, with “read audio recordings” also recordings (unmasked), and make "
                          "coding suggestions a person takes over."),
         "subjects": de_en("Forschende; mit texts:ai Teilnehmende und Interviewte (ihre Antworten, Transkripte und "
                           "Tonaufnahmen)",
                           "Researchers; with texts:ai participants and interviewees (their answers, transcripts and "
                           "recordings)"),
         "data": de_en("Token je Person nur als Hash, Name, Umfang (Befragungen lesen, Entwürfe bearbeiten oder anlegen), ob Bilder erzeugt werden dürfen, gewählte "
                       "Befragungen, Ablauf, letzte Nutzung; Konto-ID; Fragebogen- und Studienplantexte, die der Agent abruft oder "
                       "ändert; Bearbeitungsspuren (Verlauf, Anwesenheit im Editor); Protokolleintrag je Aufruf. Keine "
                       "Antworten einzelner Teilnehmender, nur Zahlen (Zählungen und zusammengefasste Ergebnisse, Zahlen "
                       "von Teilnahmen unter 5 als „< 5“); nur mit texts:ai der Datensatz und offene Antworten (nur echte "
                       "Teilnahmen, E-Mail-Adressen, Telefonnummern und Webadressen unkenntlich, statt Teilnahmenummern "
                       "Platzhalter je Aufruf; Paradaten, IP-Angaben, Zeitpunkte, URL-Parameter, Standort, Postleitzahl, "
                       "persönlicher Code, Sprachaufnahmen und hochgeladene Dateien mit ihren Beschreibungen leer), geprüfte Transkripte und Kodierungen (zusätzlich "
                       "die Namensliste des Teams ersetzt) und, mit „Tonaufnahmen lesen“, Tonaufnahmen von Interviews "
                       "ungeschwärzt, da sich eine Aufnahme nicht schwärzen lässt; nie Kontaktdaten; Kodier-Vorschläge bei den Antworten bzw. "
                       "Interviews; Zahl der übertragenen Texte im Protokoll; Zahl der Aufrufe je Tag und Werkzeug (aufgerufen, abgelehnt, "
                       "Fehler) ohne Person, Token oder Inhalt für die Seite „KI-Nutzung aller Konten“; eine Datei, die für "
                       "eine Antwort zu groß ist (über 8 MB), bis zu 15 Minuten auf der Plattform, so wie der Agent sie "
                       "bekäme (also ebenso geschwärzt), zum einmaligen Abholen mit demselben Token; ein großer "
                       "Datensatz, der als Auftrag läuft, geschwärzt im Auftrag berechnet und bis zu einer Stunde "
                       "bereitgehalten, bis der Agent erneut fragt (der Auftrag nennt Befragung, Konto, Token-Nummer und "
                       "Aufruf, nie das Token).",
                       "Token per person as a hash only, name, scope (read surveys, edit or create drafts), whether images may be generated, chosen surveys, expiry, last "
                       "use; account id; texts of questionnaires and research plans the agent fetches or changes; editing traces (history, "
                       "presence in the editor); a log entry per call. No answers of single participants, only numbers (counts and summarised results, numbers of participations "
                       "under 5 as “< 5”); only with texts:ai the data set and open answers (real participations "
                       "only, e-mail addresses, phone numbers and web addresses made unrecognisable, placeholders per "
                       "call instead of participation numbers; paradata, IP details, times, URL parameters, location, "
                       "postcode, personal code, voice answers and uploaded files with their descriptions empty), checked transcripts and codings (with the "
                       "team's list of names replaced as well) and, with “read audio recordings”, recordings of "
                       "interviews unmasked, as a recording cannot be masked; never contact data; coding suggestions with "
                       "the answers or interviews; the number of texts sent in the log; the number of calls per day and tool (called, "
                       "refused, failed) without person, token or content for the page “AI usage of all accounts”; a file "
                       "too large for an answer (over 8 MB) for up to 15 minutes on the platform, as the agent would get "
                       "it (so masked in the same way), to be fetched once with the same token; a large data set that "
                       "runs as a job computed masked in the job and kept for up to an hour until the agent asks again "
                       "(the job names the survey, the account, the token's number and the call, never the token)."),
         "recipients": de_en("Der Agent der Person und der KI-Anbieter, den sie für ihn wählt, auf ihre Veranlassung, "
                             "mit texts:ai auch mit Datensatz, Antworten, Transkripten, Kodierungen und Tonaufnahmen, oft "
                             "außerhalb der EU; "
                             "auf Seiten der Plattform nur beim Erzeugen eines Bildes, wenn das Token es erlaubt, der Bilddienst, wie beim Knopf im "
                             "Editor; sonst schickt die Plattform nichts an ein Modell.",
                             "The person's agent and the AI provider they choose for it, at their request, with "
                             "texts:ai also with the data set, answers, transcripts, codings and recordings, often outside the EU; on the "
                             "platform's side only the image service when an image is generated with a token that allows it, as with the button "
                             "in the editor; otherwise the platform sends nothing to a model."),
         "deletion": de_en("Token mit Widerruf, 30 Tage nach Ablauf (90 Tage), bei Passwortwechsel oder mit dem Konto; "
                           "Protokoll nach 365 Tagen; Verlauf nach 7 Tagen; Zahl der Aufrufe je Werkzeug nach 400 Tagen; "
                           "eine zu große Datei mit dem Abholen, spätestens nach 15 Minuten; die Datei eines Auftrags "
                           "spätestens eine Stunde nach seinem Ende, die Zeile des Auftrags nach 30 Tagen.",
                           "Token when revoked, 30 days after expiry (90 days), on a password change or with the account; "
                           "log after 365 days; history after 7 days; number of calls per tool after 400 days; a file too "
                           "large for an answer when fetched, at the latest after 15 minutes; the file of a job at the "
                           "latest an hour after it ended, the row of the job after 30 days."),
         "controller": owner,
         "basis": de_en("Art. 6 Abs. 1 lit. b DSGVO (Nutzungsbedingungen Abschnitt 6)",
                        "Art. 6 (1) (b) GDPR (terms of use section 6)")},
        {"name": de_en("Ablage in Forschungsdatenarchiven", "Deposit in research data archives"),
         "purpose": de_en("Veröffentlichung und Archivierung auf Veranlassung der Forschenden.",
                          "Publication and archiving at the researchers' request."),
         "subjects": de_en("Teilnehmende, Forschende", "Participants, researchers"),
         "data": de_en("Exportierte Daten und Metadaten, wie die Forschenden sie wählen.",
                       "Exported data and metadata as the researchers choose them."),
         "recipients": de_en("Zenodo, Coscine.", "Zenodo, Coscine."),
         "deletion": de_en("Nach den Regeln des Archivs; auf der Plattform wie die Befragung.",
                           "By the archive's rules; on the platform as the survey."),
         "controller": de_en("Forschende", "Researchers"), "basis": consent},
        {"name": de_en("Betrieb, Sicherungen und Protokolle des Servers", "Operation, backups and server logs"),
         "purpose": de_en("Verfügbarkeit, Wiederherstellung, Fehlersuche, Schutz vor Überlastung.",
                          "Availability, recovery, troubleshooting, protection against overload."),
         "subjects": de_en("Alle", "Everyone"),
         "data": de_en("Sicherungen der Datenbank und der hochgeladenen Dateien (alle Daten); Webserver-Protokoll nur fehlgeschlagener Anfragen der "
                       "Forschendenseite ohne Adresse und ohne Parameter, bei Adressen mit Zugangsschlüssel (Passwort-, "
                       "Einladungs-, Beitritts-, Bestätigungs- und Löschlinks) ohne den Schlüssel, keines der Teilnahmeseite; Ratenbegrenzung mit "
                       "gesalzenem Hash der IP-Adresse im Arbeitsspeicher, für Codes, Anmeldung, Tokens und Stimmen einer Live-Abstimmung je Netz und Frage, PDFs der Folien mit Notizen je Gerät (eine Minute) sowie gestartete Schätzungen je Konto (Kurzwert der Kontonummer, eine Stunde) in der Datenbank "
                       "(Tabelle rate_hit, Schlüssel wechselt täglich), für neue Teilnahmen, Live-Stimmen, Beschwerden, Nachrichten an einen KI-Chat, den Umfang von Sprachaufnahmen und hochgeladenen Dateien (IPv6 auch je /48) "
                       "und Eingangsbestätigungen je E-Mail-Adresse ebenso (Tabelle rate_count), in nginx je Adresse nur im Arbeitsspeicher; "
                       "Sicherheitsprotokoll in der Containerausgabe (Anmeldungen, Fehlversuche, Sperren, Passwort- und "
                       "Faktoränderungen, hinzugefügte und entfernte Passkeys, Einmal-Links, Einladungen, Beitrittslinks, Ratenbegrenzungen je Minute) mit "
                       "Kontonummer und täglich wechselndem Kurzwert des Netzes, ohne IP-Adresse, Passwörter oder Inhalte; dasselbe Protokoll "
                       "zusätzlich in Tagesdateien im Datenordner des Servers, 90 Tage aufbewahrt.",
                       "Backups of the database and of the uploaded files (all data); web server log of failed requests of the researchers' side only, "
                       "without address and without parameters, for addresses with an access key (password, invitation, join, "
                       "confirmation and deletion links) without the key, none of the participants' side; rate limits with a salted "
                       "hash of the IP address in memory, for codes, sign-in, tokens and votes of a live vote per network and question, PDFs of the slides with notes per device (one minute) and estimations started per account (hash of the account number, one hour) in the database (table rate_hit, key "
                       "changes daily), likewise for new participations, live votes, complaints, messages to an AI chat, the size of voice recordings and uploaded files (IPv6 also per /48) and confirmations of "
                       "receipt per email address (table rate_count), in nginx per address in memory only; security log in the container output (sign-ins, "
                       "failed attempts, locks, changes of password and factor, passkeys added and removed, one-time links, invitations, join links, "
                       "rate limits per minute) with the account number and a daily changing hash of the network, without "
                       "IP address, passwords or contents; the same log also in daily files in the server's data folder, kept "
                       "90 days."),
         "recipients": de_en("Betreibende des Servers.", "The people who run the server."),
         "deletion": de_en("Docker-Betrieb: Sicherungen alle vier Stunden, 14 Tage lang; 5 vor Aktualisierungen (höchstens 30 Tage); "
                           "Containerausgabe (auch das Sicherheitsprotokoll) höchstens 3 × 20 MB; Tagesdateien des "
                           "Sicherheitsprotokolls 90 Tage (SECURITY_LOG_DAYS), bis zu 14 Tage länger in den Sicherungen der "
                           "hochgeladenen Dateien; Hash-Salz bei jedem "
                           "Neustart neu; Zählerzeilen der Ratenbegrenzung nach etwa einer Stunde (rate_hit) bzw. einem Tag "
                           "(rate_count).",
                           "Docker operation: backups every four hours, kept 14 days; 5 before updates (at most 30 days); container output at "
                           "most 3 × 20 MB (the security log too); daily files of the security log 90 days (SECURITY_LOG_DAYS), up to "
                           "14 days longer in the backups of the uploaded files; hash salt new at every restart; counter rows of the rate "
                           "limits after about an hour (rate_hit) or a day (rate_count)."),
         "controller": owner,
         "basis": de_en("Art. 6 Abs. 1 lit. c oder e i. V. m. Art. 32 DSGVO", "Art. 6 (1) (c) or (e) with Art. 32 GDPR")},
        # Administration > Server, "Aktualisierung" (app/updates.py, deploy/docker/update_service.py)
        {"name": de_en("Aktualisierungen der Plattform", "Updates of the platform"),
         "purpose": de_en("Neue Releases nachvollziehbar einspielen: wer was wann angestoßen hat und wie es ausging.",
                          "Bringing in new releases traceably: who started what when and how it ended."),
         "subjects": de_en("Admins der Plattform", "Platform admins"),
         "data": de_en("Aufträge (Prüfen oder Einspielen, Version, Sicherung ja/nein, Zeitpunkt, Konto) und das "
                       "Protokoll je Lauf (Konto, Beginn, Ende, von, nach, Sicherung, Ergebnis, Dauer) in den Tabellen "
                       "update_request und update_run; eine Zeile je Lauf mit Konto-Nummer in ~/askurious-deploys.log "
                       "auf dem Server.",
                       "Requests (check or bring in, version, backup yes/no, time, account) and the protocol per run "
                       "(account, start, end, from, to, backup, result, duration) in the tables update_request and "
                       "update_run; one line per run with the account number in ~/askurious-deploys.log on the server."),
         "recipients": de_en("Admins der Plattform; Betreibende des Servers.", "Platform admins; the people who run "
                             "the server."),
         "deletion": de_en("Das Protokoll bleibt; mit der Löschung eines Kontos verliert es den Bezug zum Konto "
                           "(die Zeile bleibt ohne Person).", "The protocol stays; when an account is deleted it "
                           "loses the link to the account (the row stays without a person)."),
         "controller": owner,
         "basis": de_en("Art. 6 Abs. 1 lit. c oder e i. V. m. Art. 32 DSGVO", "Art. 6 (1) (c) or (e) with Art. 32 GDPR")},
    ]
