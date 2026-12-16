"""The technical and organisational measures of the privacy concept (Art. 32, app/privacy_concept.py), grouped by
the seven protection goals of the SDM 3.1. Built from the code like the rest of the concept."""
from flask import current_app

from app.lang import de_en


def measures():
    """Technical and organisational measures (Art. 32), grouped by the seven protection goals of the SDM 3.1."""
    if current_app.config.get("ADMIN_CODE_AFTER_ORCID", True):
        totp = de_en("Admins der Plattform: Code aus einer Authenticator-App vor der Administration, nach einer "
                     "Anmeldung mit ORCID ebenso wie mit Passwort; Admins einer Organisation: ORCID-Anmeldung oder "
                     "Passwort mit Code.",
                     "Platform admins: a code from an authenticator app before the administration, after an ORCID "
                     "sign-in as well as with a password; admins of an organisation: ORCID sign-in or a password "
                     "with a code.")
    else:
        totp = de_en("Admins: ORCID-Anmeldung oder Passwort mit Authenticator-Code; nach ORCID ist kein zusätzlicher "
                     "App-Code verpflichtend.", "Admins: ORCID sign-in or a password with an authenticator code; an "
                     "ORCID sign-in does not require an additional app code.")
    totp += " " + de_en("Eine Anmeldung mit Passkey zählt wie Passwort mit Code und braucht keinen weiteren Code; wo der "
                        "Code verlangt wird, kann ein Konto mit Passkey stattdessen mit ihm bestätigen.",
                        "A sign-in with a passkey counts like password and code and needs no further code; where the "
                        "code is asked for, an account with a passkey can confirm with it instead.")
    totp += " " + de_en("Site-Admins aus der Serverkonfiguration löschen ihr Konto nicht selbst und setzen ein vergessenes "
                        "Passwort oder entfernen das Passwort nur mit dem zweiten Faktor; Rechte als Admin einer "
                        "Organisation gelten auch außerhalb ihrer Verwaltung nur so, wie deren Seiten sie verlangen. "
                        "Ein Beitrittslink zu einer Organisation gilt einmal (gespeichert wird nur ein Hashwert des "
                        "Links mit Zeitpunkt, höchstens 15 Tage).",
                        "Site admins named in the server's configuration do not delete their own account, and set a "
                        "forgotten password or remove the password only with the second factor; the rights of an "
                        "organisation's admin hold outside its management only as its pages require them. A link to "
                        "join an organisation holds once (only a hash of the link with the time is kept, at most 15 "
                        "days).")
    totp += " " + de_en("Für andere Konten ist 2FA freiwillig, außer ihre Heimatorganisation verlangt sie für alle Konten (dann reicht ein Passwort allein nicht zur Anmeldung, und der Faktor lässt sich nicht ausschalten; ORCID und Passkey bleiben ohne Code); ein eingerichteter Faktor wird bei Passwortanmeldung und Passwort-Reset abgefragt. Passwortwechsel, Kontosperre und Überall abmelden widerrufen Datenzugänge und offene Einladungs-/Beitrittslinks und trennen Zenodo, Coscine und den eigenen KI-Zugang; ein erstes Passwort widerruft nichts. Die Sperre nach 100 Fehlversuchen in Folge hält einen Browser nicht auf, in dem sich das Konto mit seinem aktuellen Passwort schon angemeldet hat (signiertes Cookie, 90 Tage).",
                         "For other accounts, 2FA is optional unless their home organisation asks every account for it (then a password alone does not sign in and the factor cannot be switched off; ORCID and passkey need no code); an enabled factor is required at password sign-in and password reset. Password changes, account blocks and signing out everywhere revoke data access tokens and pending invitations/join links and disconnect Zenodo, Coscine and the own AI access; a first password revokes nothing. The lock after 100 wrong attempts in a row does not hold a browser in which the account signed in with its current password before (signed cookie, 90 days).")
    return [
        (de_en("Vertraulichkeit", "Confidentiality"), [
            (de_en("Verschlüsselte Übertragung, HSTS; Cookies Secure, HttpOnly, Präfix __Host-, SameSite=Lax",
                   "Encrypted transfer, HSTS; cookies Secure, HttpOnly, prefix __Host-, SameSite=Lax"),
             "config.py, app/factory/responses.py"),
            (de_en("Im Browser nur technisch notwendige Cookies und Speicher (§ 25 Abs. 2 Nr. 2 TDDDG, daher kein "
                   "Cookie-Banner): Sitzung (mit CSRF-Schutz und Sprache), „Angemeldet bleiben“ (30 Tage, nur auf Wunsch), "
                   "bekannter Browser nach Passwortanmeldung (90 Tage), Fortschritt einer Ergebnisberechnung (höchstens fünf "
                   "Minuten) und, nur wenn eine Befragung es einschaltet und ihre Einwilligung es nennt, die Marke gegen "
                   "erneute Teilnahme. Im lokalen Speicher: Live-Gerätekennung, Folien-Notizen, Offline-Interviews und "
                   "Tonstücke bis zum Abgleich, Anzeige-Einstellungen; im Sitzungsspeicher des Tabs: Blockantworten bis "
                   "zum Senden, Stelle und Reiter einer Seite. Keine Tracking- oder Analyse-Cookies, keine Skripte "
                   "Dritter",
                   "Only technically necessary cookies and storage in the browser (section 25(2) no. 2 TDDDG, hence no "
                   "cookie banner): session (with CSRF protection and language), “stay signed in” (30 days, only on "
                   "request), known browser after a password sign-in (90 days), progress of a results calculation (at most five "
                   "minutes) and, only when a survey switches it on and its consent names it, the marker against taking "
                   "part again. In local storage: live device identifier, slide notes, offline interviews and audio "
                   "pieces until synced, display settings; in the tab's session storage: block answers until sent, "
                   "position and tab of a page. No tracking or analytics cookies, no third-party scripts"),
             "config.py, app/passwords.py, app/participate.py, app/static/*.js"),
            (de_en("Passwort-Reset über eine dauerhafte verschlüsselte Warteschlange, gleiche Annahme bekannter und unbekannter Adressen; Aufträge eine Stunde gültig, danach Löschung beim nächsten Wartungsdurchlauf. Neue selbst gewählte Anmeldeadressen erst nach Bestätigung im selben angemeldeten Konto; Bestätigungsaufträge 24 Stunden gültig, danach Löschung beim nächsten Wartungsdurchlauf; Link nur als Hash und Passwort-Hash verschlüsselt, kein Klartextpasswort. Bestehende und administrative Zugänge bleiben nutzbar.",
                   "Password resets through a durable encrypted queue, identical submission for known and unknown addresses; jobs valid for one hour, then deleted during the next maintenance pass. New self-chosen sign-in addresses only after confirmation in the same signed-in account; confirmation jobs valid for 24 hours, then deleted during the next maintenance pass; links stored as hashes and password hashes encrypted, no plaintext password. Existing and administrative access remains usable."), "app/account_jobs.py, app/email_confirmation.py"),
            (de_en("KI-Kategorisierung: erkennbare Kontaktdaten vor Versand entfernt, Antworten als fremde Daten behandelt, kleinere Stapel und Prüfung konzentrierter Vorschläge. KI-Übersetzung: bekannte Personenangaben und Kontaktdaten lokal ersetzt und wieder eingesetzt. Keine vollständige Anonymisierung freier Texte.",
                   "AI categorisation: recognisable contact details removed before transmission, answers treated as third-party data, smaller batches and review of concentrated suggestions. AI translation: known personal details and contact details replaced and restored locally. Not complete anonymisation of free text."), "app/ai_privacy.py, app/coding_ai.py, app/translations.py"),
            (de_en("Passwörter als scrypt-Hash; Sperrliste der 10.000 häufigsten Passwörter und naheliegender Wörter; Pause "
                   "nach wiederholten Fehlversuchen je Absender und Konto, Sperre bis zur Freigabe durch Admins nach 100 "
                   "Fehlversuchen in Folge",
                   "Passwords as scrypt hashes; block list of the 10,000 most frequent passwords and obvious words; pause "
                   "after repeated failures per sender and account, lock until an admin releases it after 100 failures "
                   "in a row"), "app/passwords.py"),
            (totp, "app/twofactor.py"),
            (de_en("Passkeys (WebAuthn) als dritter Anmeldeweg neben ORCID und Passwort, freiwillig und immer zusätzlich zu "
                   "einem der beiden: Der Server hält nur den öffentlichen Schlüssel; das Gerät prüft die Person "
                   "(Fingerabdruck, Gesichtserkennung, Geräte-PIN oder Sicherheitsschlüssel, Nutzerprüfung erzwungen), "
                   "deshalb zählt die Anmeldung wie Passwort mit Code, auch für Admins. Gebunden an die Hauptadresse (die "
                   "Adresse der Teilnehmenden kann einen Passkey nicht benutzen; Permissions-Policy erlaubt den Dialog nur "
                   "auf Seiten der Forschenden), Einmalwert je Versuch (5 Minuten, einmal gültig), keine Attestierung, "
                   "höchstens 10 je Konto. Hinzufügen nur mit aktuellem Passwort (und Code, wenn eingerichtet) oder frischer "
                   "Anmeldung; Hinzufügen und Entfernen im Sicherheitsprotokoll und per E-Mail an die Person. Eine "
                   "Kontosperre sperrt auch diesen Weg; Admins können alle Passkeys eines Kontos entfernen. Nach dem "
                   "Zurückspielen eines Dumps werden seither entfernte Passkeys wieder gelöscht. Ein Passkey dient auch als "
                   "Nachweis des angemeldeten Kontos, wo sonst das aktuelle Passwort, ein Code oder eine frische Anmeldung "
                   "verlangt wird (Konto löschen, ORCID verbinden oder trennen, Passwort entfernen, weiterer Passkey, Code "
                   "vor der Administration, Aktionen mit frischer Anmeldung): nur ein Passkey genau dieses Kontos, "
                   "Nutzerprüfung erzwungen, Einmalwert an den Zweck gebunden (5 Minuten, einmal gültig), Fehlversuche "
                   "zählen zur Grenze je Netzwerk, Erfolg und Fehlversuch im Sicherheitsprotokoll; ein Passwort lässt sich "
                   "damit weder setzen noch ändern",
                   "Passkeys (WebAuthn) as a third way to sign in besides ORCID and password, voluntary and always in "
                   "addition to one of the two: the server holds the public key only; the device verifies the person "
                   "(fingerprint, face recognition, device PIN or a security key, user verification required), so the "
                   "sign-in counts like password and code, also for admins. Bound to the main address (the participants' "
                   "address cannot use a passkey; Permissions-Policy allows the dialog on researchers' pages only), a "
                   "one-time value per attempt (5 minutes, valid once), no attestation, at most 10 per account. Adding "
                   "only with the current password (and a code where set up) or a fresh sign-in; adding and removing in "
                   "the security log and by email to the person. Blocking an account blocks this way too; admins can "
                   "remove all passkeys of an account. After a dump is played back, passkeys removed since are deleted "
                   "again. A passkey also serves as proof of the signed-in account where otherwise the current "
                   "password, a code or a fresh sign-in is asked for (deleting the account, connecting or disconnecting "
                   "ORCID, removing the password, a further passkey, the code before the administration, actions that "
                   "need a fresh sign-in): only a passkey of exactly this account, user verification required, the "
                   "one-time value bound to its purpose (5 minutes, valid once), failed tries count toward the limit "
                   "per network, success and failure in the security log; a password can neither be set nor changed "
                   "with it"),
             "app/passkeys.py, app/static/passkey.js, deploy/docker/reapply_erasures.py"),
            (de_en("Aktionen, die Zugänge vergeben oder entziehen, verlangen eine Anmeldung von höchstens 15 Minuten; eine "
                   "ORCID-Anmeldung zählt nur, wenn ORCID dabei das Passwort abgefragt hat (auth_time im ID-Token, dessen "
                   "Signatur mit den öffentlichen Schlüsseln von ORCID geprüft wird). Für den Weg über "
                   "die erneute Anmeldung hält das Sitzungs-Cookie die Eingaben des Formulars verschlüsselt, höchstens "
                   "30 Minuten und ohne Passwörter, Codes und Tokens.",
                   "Actions that grant or remove access require a sign-in of at most 15 minutes ago; an ORCID sign-in "
                   "counts only if ORCID asked for the password during it (auth_time in the ID token, whose signature is checked "
                   "against ORCID's public keys). For the way through signing in "
                   "again, the session cookie holds the form's entries encrypted, for at most 30 minutes and without "
                   "passwords, codes and tokens."), "app/accounts.py, app/auth.py"),
            (de_en("Rollen je Befragung (Ansehen, Bearbeiten, Verwalten); Rohdaten (Download und Ansicht im Browser), "
                   "Befragungsdatei und Duplizieren nur ab Bearbeiten; Administration nur für Admins", "Roles per survey (View, Edit, Manage); raw data (download and view in the browser), the survey "
                   "file and duplicating only from Edit; administration only for admins"),
             "app/surveys/base.py, app/access.py, app/admin/base.py"),
            (de_en("Statistik der Admins (Administration > Befragungen; Verwaltung > Befragungen nur über die eigene "
                   "Organisation) nur als Zählung echter Teilnahmen, keine "
                   "Antworten; Zahlen unter 5 in Aufteilungen nur als „< 5“, Raster nicht feiner als eine Stunde; "
                   "Befragungen, die ihre Forschenden aus der Übersicht heraushalten, zählen mit, werden aber nicht genannt",
                   "Statistics for admins (Administration > Surveys; Management > Surveys only over the own organisation) only "
                   "as counts of real participations, never answers; "
                   "numbers under 5 in breakdowns only as “< 5”, no grid finer than one hour; surveys their researchers "
                   "keep out of the overview are counted but not named"),
             "app/admin/stats.py"),
            (de_en("Befragungstypen je Konto (Aus, Ansehen, Bearbeiten, Anlegen), nur von Admins gesetzt und im "
                   "Sicherheitsprotokoll vermerkt: sie begrenzen die Rolle in jeder Befragung des Typs, „Aus“ blendet ihn "
                   "samt geteilter Befragungen aus, nur „Anlegen“ legt eigene Befragungen des Typs an",
                   "Survey types per account (Off, View, Edit, Create), set by admins only and noted in the security log: "
                   "they cap the role in every survey of the type, “Off” hides it together with shared surveys, only "
                   "“Create” creates own surveys of the type"),
             "app/kind_access.py, app/access.py"),
            (de_en("Nutzertypen mit Laufzeit: Am Ende sperrt die Plattform das Konto sofort (Sitzungen, Tokens und Links "
                   "enden), nach der Löschfrist löscht sie es, wenn nichts zu übergeben ist; Typ, Verlängerung, Ablauf und "
                   "Löschung stehen im Sicherheitsprotokoll, die automatische Löschung im Protokoll. Jede betreuende Person "
                   "(Rolle „Betreuung“, auch mehrere) wird Admin jeder neuen Befragung der Person und bekommt die "
                   "Nachricht vor dem Ende; die Person sieht das auf „Konto“. Ein Nutzertyp ohne Betreuung nimmt alle "
                   "Betreuenden heraus, ihre Admin-Rollen in bestehenden Befragungen bleiben. Trägt sich ein Admin einer "
                   "Organisation selbst als Betreuung ein, ist das nur eine Anfrage: Admin der neuen Befragungen wird "
                   "er erst, wenn die Person auf „Konto“ zustimmt (bei eingeschalteten E-Mails mit Nachricht; Anfrage, "
                   "Zusage und Ablehnung im Sicherheitsprotokoll); beim Hinzufügen, Anlegen oder über einen "
                   "Einladungslink wird er nicht Betreuung, da Admins einer Organisation keine Antworten sehen. Die "
                   "Leitung einer Lehrveranstaltung lädt Adresslisten ein und erzeugt Einmal-Links nur für Konten ihrer "
                   "Lehrveranstaltung ohne ORCID iD. Nutzertypen mit Laufzeit und Löschfrist legt jede Organisation "
                   "selbst fest (Verwaltung > Nutzertypen); jede beginnt mit „Mitarbeitende“ ohne Laufzeit.",
                   "User types with a period: at the end the platform blocks the account at once (sessions, tokens and "
                   "links end), after the deletion period it deletes it if nothing has to be handed over; type, "
                   "extension, end and deletion are in the security log, the automatic deletion in the access log. Every "
                   "supervising person (role “supervisor”, also several) becomes admin of every new survey of the person "
                   "and gets the notice before the end; the person sees this on “Account”. A user type without "
                   "supervision takes all supervisors out; their admin roles in existing surveys stay. If an admin of an "
                   "organisation enters themself as supervisor, it is only a request: they become admin of new "
                   "surveys only once the person agrees on “Account” (with a message when emails are on; request, "
                   "acceptance and refusal in the security log); adding or creating an account or an invitation link "
                   "makes them no supervisor, as admins of an organisation see no answers. The lead of a course invites address lists and creates one-time links only "
                   "for accounts of the course without an ORCID iD. Each organisation sets its own user types with "
                   "period and deletion period (Management > User types); each starts with “Staff” without a period."),
             "app/account_types.py, app/bulk_invites.py, app/joinlinks.py"),
            (de_en("Beitritts- und Leitungslinks von Gruppen nur als Hash gespeichert, befristet und in der Zahl der "
                   "Nutzungen begrenzt; sie ruhen, solange die Person, die sie erzeugt hat, gesperrt ist oder niemanden "
                   "mehr in die Gruppe holen darf; Leitungslinks widerrufbar",
                   "Join and lead links of groups stored as hashes only, limited in time and number of uses; they rest "
                   "while the person who created them is blocked or may no longer bring anyone into the group; lead "
                   "links can be revoked"), "app/joinlinks.py"),
            (de_en("Programmzugänge: ein Token je Zweck nur als Hash, einmal gezeigt, nur im Header (in der Adresse "
                   "abgelehnt), höchstens 365 Tage gültig, widerrufbar; Anlegen nur nach frischer Anmeldung und mit "
                   "Bestätigung der Verantwortung; Bereiche und wahlweise Liste der Befragungen; Rolle bei jedem Abruf "
                   "geprüft, Daten und Tonaufnahmen erst ab „Bearbeiten“; endet mit Sperre, Passwortwechsel, „Überall "
                   "abmelden“, Kontolöschung; Organisations-Admins schalten Programmzugänge ihrer Konten aus; kein Cookie, "
                   "kein CORS, Abrufe von fremden Seiten abgelehnt; Grenzen je Token und Person; nie Kontaktdaten, IP, "
                   "Schlüssel; jeder Abruf im Protokoll",
                   "Program access: a token per purpose as a hash only, shown once, only in the header (refused in "
                   "the address), valid at most 365 days, revocable; created only after a recent sign-in and with "
                   "confirming the responsibility; scopes and optionally a list of surveys; role checked at every "
                   "request, data and recordings only from “Edit” on; ends with a block, a password change, “sign out "
                   "everywhere”, deleting the account; organisation admins switch the program access of their "
                   "accounts off; no cookie, no CORS, requests from pages of other sites refused; limits per token and "
                   "person; never contact data, IP, keys; every request in the log"),
             "app/api_tokens.py, app/api/base.py"),
            (de_en("Webhooks und Programme mit Anmeldung: Webhooks nur von Admins der Befragung, nur https auf öffentliche "
                   "Adressen (kein eigenes Netz, bei jedem Versand geprüft), Meldung ohne Inhalt, HMAC-signiert, Schlüssel "
                   "verschlüsselt und einmal gezeigt; OAuth nur für registrierte Programme oder solche mit Metadaten-Dokument "
                   "auf einer von den Admins zugelassenen Domain (abgerufen mit derselben Prüfung gegen das eigene Netz), "
                   "nur PKCE S256, exakt registrierte Rücksprungadressen, Zustimmung je Person nach frischer Anmeldung, "
                   "Bereiche dabei einzeln abwählbar („Antworten und Interviews an KI weitergeben“ nicht vorgewählt), "
                   "Code für Minuten und einmal, Token an die genannte Schnittstelle gebunden, keine Refresh-Tokens, "
                   "kein Token ohne Person",
                   "Webhooks and programs with sign-in: webhooks only by admins of the survey, only https to public "
                   "addresses (no own network, checked at every delivery), notification without content, HMAC-signed, "
                   "key encrypted and shown once; OAuth only for registered programs or those with a metadata document on "
                   "a domain the admins allowed (fetched with the same check against the own network), PKCE S256 only, "
                   "exactly registered redirect addresses, consent per person after a recent sign-in, scopes there each "
                   "to be unticked (“pass answers and interviews to AI” not preselected), code for minutes "
                   "and once, token bound to the interface named, no refresh tokens, no token without a person"),
             "app/webhooks.py, app/oauth.py, app/oauth_clients.py"),
            (de_en("Agenten-Schnittstelle: Token nur als Hash, nur im Header (in der Adresse abgelehnt), 90 Tage "
                   "gültig, widerrufbar; dieselben Bereiche wie /api/v1 (lesen, bearbeiten, anlegen), wahlweise auf Befragungen begrenzt; Rolle "
                   "in der Befragung bei jedem Aufruf geprüft; ändert nur Entwürfe über dieselben Prüfungen wie der "
                   "Editor, nichts an Feldphase, Daten, Links und Beteiligten; an der Einwilligung eines Entwurfs nur mit der "
                   "Rolle „Admin“ Dauer, eine schon genutzte Kontaktadresse und den Text, ein so geschriebener Text "
                   "sperrt den Start, bis ein Mensch ihn mit „Text geprüft“ bestätigt; keine Antworten, keine "
                   "lizenzpflichtigen Wortlaute; Zahlen von Teilnahmen in Aufschlüsselungen unter 5 als „< 5“; "
                   "Ratenbegrenzung je Token und Änderungen je Befragung und Stunde; jeder Aufruf im Protokoll, die "
                   "letzten 20 je Token für seine Person sichtbar; Antworttexte und Transkripte nur mit dem eigenen "
                   "Bereich texts:ai (eigener Haken, von der Organisation abschaltbar, bei OAuth nur ausdrücklich "
                   "erfragt), ab Rolle „Bearbeiten“, nur bei bestätigter Information der Teilnehmenden über einen "
                   "KI-Agenten bzw. erlaubten KI-Vorschlägen der Auswertung, geschwärzt, ohne Teilnahmenummern, nur "
                   "als Vorschlag zurück, Zahl der Texte im Protokoll; eine für die Antwort zu große Datei nur als Link, "
                   "der einmal, 15 Minuten lang und nur mit demselben Token im Header gilt, mit demselben Inhalt wie "
                   "über MCP (geschwärzt), danach gelöscht, das Abholen im Protokoll; noch wartende Dateien gehen sofort, "
                   "wenn Teilnahmen ihrer Befragung gelöscht werden, die Aufbewahrungsfrist greift oder die Befragung "
                   "gelöscht wird; ein großer Datensatz als Auftrag, "
                   "der dieselben Prüfungen und dieselbe Schwärzung im Auftrag selbst anwendet und das Token beim "
                   "Start erneut prüft",
                   "Agent interface: token as a hash only, only in the header (refused in the address), valid 90 days, "
                   "revocable; the same scopes as /api/v1 (read, edit, create), optionally limited to surveys; role in the survey checked at "
                   "every call; changes drafts only, through the same checks as the editor, nothing of fieldwork, data, "
                   "links and people involved; of the consent of a draft only with the role “Admin” the duration, a contact "
                   "address already in use and the text, and a text written so blocks the start until a person confirms "
                   "it with “Text checked”; no answers, no licensed wordings; numbers of participations in "
                   "breakdowns under 5 as “< 5”; rate limit per token and changes per survey and hour; every call in "
                   "the log, the last 20 per token visible to its person; answer texts and transcripts only with the separate scope "
                   "texts:ai (its own tick, can be switched off by the organisation, asked by name in OAuth), from the "
                   "role “Edit” on, only where the information of the participants about an AI agent was confirmed or the "
                   "analysis allows AI suggestions, masked, without participation numbers, back only as a suggestion, "
                   "number of texts in the log; a file too large for the answer only as a link that holds once, for 15 "
                   "minutes and only with the same token in the header, with the same content as through MCP (masked), "
                   "deleted afterwards, the fetch in the log; files still waiting go at once when participations of their "
                   "survey are erased, the retention period applies or the survey is deleted; a large data set as a job that applies the same checks and "
                   "the same masking in the job itself and checks the token again when it starts"),
             "app/mcp.py, app/agent_tools.py, app/api_queries.py, app/small_cells.py, app/tool_downloads.py"),
            (de_en("Interviewlinks nur als Hash gespeichert, Schlüssel nach „#“ (nicht in Protokollen); je Zugang nur "
                   "eigene Interviews bis zur Übergabe, sonst 404; befristet, Gerätezahl begrenzt, Sperren, neuer Link und "
                   "Geräte abmelden beenden alle Sitzungen sofort; keine Forschenden-Oberfläche ohne Konto",
                   "Interviewer links stored as hashes only, key after “#” (not in logs); per access only own interviews "
                   "until handed over, otherwise 404; limited in time and devices, blocking, a new link and signing out "
                   "devices end every session at once; no researcher interface without an account"), "app/interviewer.py"),
            (de_en("Eigene Adresse für Interviewende ohne Konto (wo eingerichtet): Interviewlinks öffnen sich dort; die "
                   "Adresse beantwortet nur die Seiten, die ein Link öffnen darf, nimmt keine Anmeldung an und hat ein "
                   "eigenes, getrennt signiertes Cookie; ihre Container laden die übrigen Seiten der Forschenden nicht "
                   "und erhalten den Schlüssel der Sitzungen der Forschenden nicht; auf dem Server laufen sie in zwei "
                   "eigenen Containern ohne Netz zum Container der Forschenden und ohne die Zugangsdaten für "
                   "Anmeldung, E-Mail, Archiv und den KI-Dienst der Plattform; Links auf der Hauptadresse leiten "
                   "dorthin weiter",
                   "Own address for interviewers without an account (where set up): interviewer links open there; the "
                   "address answers only the pages a link may open, takes no sign-in and has a cookie of its own, "
                   "signed separately; its containers do not load the researchers' other pages and do not get the key "
                   "of the researchers' sessions; on the server they run in two containers of their own with no network "
                   "to the researchers' container and without the credentials for sign-in, e-mail, the archive and "
                   "the platform's AI service; links on the main address move there"),
             "app/hosts.py, app/cookies.py, deploy/docker/compose.yaml"),
            (de_en("Interviews kodieren: Personen ohne Konto kodieren nur über einen Interviewlink (dessen Schutz "
                   "oben); Interviewende kodieren nur mit dem Recht am Link (aus, bis es gesetzt wird) und Zuweisung je Auswertung, "
                   "eigene oder alle Interviews (fremde nur lesend zum Kodieren); der Server prüft Rechte bei jedem "
                   "Aufruf, ihr Interviewlink selbst bleibt unverändert; Kodierende ändern den Leitfaden nicht und "
                   "sehen keine Aufnahmen; Exporte außer dem Kodierleitfaden nur mit eigener Einstellung der Auswertung, "
                   "auf das Sichtbare beschränkt und mit ausgeblendeten Namen als Voreinstellung; jede Änderung im "
                   "Verlauf mit Namen",
                   "Coding interviews: people without an account code only through an interviewer link (protected as "
                   "above); interviewers code only after "
                   "the right at the link (off until set) and an assignment per analysis, own or all interviews (those of "
                   "others read only, for coding); the server checks rights with every request, their interviewer link "
                   "itself stays unchanged; coders do not change the guide and see no recordings; exports other than the "
                   "coding guide only with a setting of the analysis, limited to what they see and with names hidden by "
                   "default; every change in the history with a name"), "app/transcript_coding/base.py"),
            (de_en("Teilnehmerbildschirm im Interview: Link je Interview mit 256 zufälligen Bits, nur als Hash gespeichert, "
                   "Schlüssel nach „#“ (nicht in Protokollen); ein einziges Gerät, an Sitzung und zufällige Gerätekennung "
                   "gebunden; ungeöffnet 30 Minuten, verbunden höchstens 6 Stunden, endet mit dem Interview, beim Trennen "
                   "und mit einem neuen Link; das Gerät liest nur die gerade freigegebene Aufgabe und sendet nur deren "
                   "Antwort; Fehlversuche und Antworten je Absender begrenzt; Änderungen der Interviewenden markiert",
                   "Participant screen in the interview: link per interview with 256 random bits, stored as a hash only, "
                   "key after “#” (not in logs); one device only, bound to its session and a random device identifier; "
                   "30 minutes unopened, at most 6 hours connected, ends with the interview, on disconnecting and with a "
                   "new link; the device reads only the task released now and sends only its answer; failed attempts and "
                   "answers per sender limited; changes by the interviewers marked"), "app/interview/screen.py"),
            (de_en("Zugangsdaten zu Diensten, Tokens und das TOTP-Geheimnis verschlüsselt gespeichert; Tokens der Programmzugänge nur "
                   "als Hash. Die Schlüssel, die die Teilnahmeseite braucht (Webservices, externe Abschnitte, Panel-Links), "
                   "liegen unter einem eigenen Schlüssel; die Teilnahme-Container bekommen den Schlüssel der Rechenaufträge nicht",
                   "Credentials for services, tokens and the TOTP secret stored encrypted; program access tokens as hashes only. "
                   "The keys the participants' side needs (web services, external sections, panel links) are locked "
                   "with a key of their own; the participation containers do not get the key of the computing jobs"),
             "app/secrets_box.py"),
            (de_en("Dashboard- und Quotenlinks werden über einen Hash nachgeschlagen; ihre Kopie zur Anzeige ist verschlüsselt. "
                   "Öffentliche Dashboards pausieren nach Löschungen bis zu einer neuen ausreichend großen Gruppe. "
                   "Einzelfallfilter, genaue Kartenpositionen und Falllisten erfordern Bearbeiten.",
                   "Dashboard and quota links are looked up by hash; their display copy is encrypted. Public dashboards "
                   "pause after erasure until a new sufficiently large group is available. Individual filters, exact map "
                   "positions and case lists require Edit."), "app/shared_tokens.py, app/boards/compute.py, app/results.py"),
            (de_en("Große Auswertungen und Exporte laufen in eigenen Prozessen. Private Ergebnisdateien sind an Person und "
                   "Ansicht gebunden, werden bei jedem Abruf erneut autorisiert und nach einer Stunde durch die Haushaltung "
                   "entfernt. Die Qualitätswerte je Teilnahme (Bearbeitungszeit, Markierungen) behalten sie signiert in "
                   "einer Datei der Befragung für den nächsten Bericht. Löschungen brechen laufende Berechnungen ab und "
                   "entfernen die gespeicherten Dateien. "
                   "Wartende Daten-API-Abrufe sind gemeinsam und je Token begrenzt; Clients können ohne Warten einen "
                   "Jobverweis ohne Bearer-Geheimnis abrufen.",
                   "Large reports and exports run in separate processes. Private result files are bound to the person and "
                   "view, authorised again on every retrieval, and removed by housekeeping after one hour. They keep the "
                   "quality values per participation (duration, marks) signed in a file of the survey for the next report. "
                   "Erasure cancels "
                   "running calculations and removes stored files. Waiting data API requests are limited jointly and "
                   "per token; clients can retrieve a job reference without a bearer secret without waiting."), "app/report_jobs.py, app/erasure.py"),
            (de_en("Eine private, signierte Exporttabelle dient mehreren Dateiformaten und der Ansicht „Datensatz ansehen“ (ohne "
                   "Zwischenspeichern im Browser, im Protokoll einmal je Person, Befragung und Tag). Sie ist nach einer Stunde ungültig, "
                   "wird durch die Haushaltung entfernt und bei Löschungen sofort verworfen. Datenbankrevisionen erkennen "
                   "Änderungen ohne erneutes Lesen aller Antworten. Papier-Scans werden in getrennten Prozessen verarbeitet.",
                   "A private, signed export table serves several file formats and the view “View data set” (not cached in the "
                   "browser, in the access log once per person, survey and day). It expires after one hour, is removed by "
                   "housekeeping and discarded immediately on erasure. Database revisions detect changes without rereading "
                   "all answers. Paper scans are processed in separate processes."),
             "app/export_tables.py, app/dataset_view.py, app/data_revision.py, app/paper_worker.py, app/housekeeping.py"),
            (de_en("Sicherheitskopfzeilen: CSP ohne Inline-Skripte, Einbettung nur von hier, Bilder auf allen Seiten "
                   "nur von hier und den Kartenservern (Forschende zusätzlich der Statusseite), Formulare der Forschenden "
                   "nur an diese Seite, ORCID und die Teilnahmeadresse, keine Zwischenspeicherung angemeldeter Seiten und "
                   "der Teilnahme; Bilder unter /media nur im Browser zwischengespeichert (privat, einen Tag), nie in "
                   "geteilten Caches", "Security headers: CSP without inline scripts, framing only from here, images on "
                   "all pages only from here and the map tile servers (researchers also from the status page), "
                   "researchers' forms only to this site, ORCID and the participants' address, no caching of signed-in "
                   "pages and participation; images under /media cached only by the browser (private, one day), never "
                   "in shared caches"), "app/factory/responses.py, app/media.py"),
            (de_en("Tokens in Linkpfaden (Dashboards, Einladungen, Vorschau-, Passwort- und Tagebuchlinks) und der "
                   "Cron-Schlüssel in der Adresse im Fehlerprotokoll der App unkenntlich, Zeilenumbrüche und "
                   "Steuerzeichen dort maskiert (keine gefälschten Protokollzeilen); Rechenknecht nur über https oder im "
                   "eigenen Netz, Nachrichten mit Richtung, Methode und Einmalwert signiert (keine Wiedereinspielung)",
                   "Tokens in link paths (dashboards, invitations, preview, password and diary links) and the cron key "
                   "in an address masked in the app's error log, line breaks and control characters escaped there (no "
                   "forged log lines); compute node only over https or inside the own network, messages signed with "
                   "direction, method and a one-time value (no replay)"),
             "app/log_mask.py, app/compute.py"),
            (de_en("Hochgeladene Dateien und Aufnahmen außerhalb der öffentlich erreichbaren Dateien",
                   "Uploaded files and recordings outside the publicly reachable files"), "instance/"),
            (de_en("Datenbankrolle ohne Administratorrechte", "Database role without administrator rights"),
             "deploy/docker/db-app-role.sh"),
            (de_en("Tagebuchlinks und Browserzugänge sind zwölf Stunden gültig, an die aktuelle Zugangsrevision und an "
                   "den Browser gebunden, der den Link zuerst öffnet. "
                   "Austritt, Pause, Beenden und Gerätewechsel widerrufen alte Zugänge; Prüfung vor jedem Zugriff und "
                   "Speichern unter einer Datenbanksperre. Eine neu ausgegebene Abschlussbefragung bleibt möglich.",
                   "Diary links and browser grants are valid for twelve hours and bound to the current access revision "
                   "and to the browser that opens the link first. "
                   "Leaving, pausing, ending and switching devices revoke previous access; each access and write is "
                   "checked under a database lock. A newly issued exit questionnaire remains available."), "app/diary/access.py"),
            (de_en("Ein benutzter persönlicher Tagebuchcode verbindet ein neues Gerät nur nach einer Freigabe durch "
                   "Bearbeitende, einmal und zwei Stunden lang; das bisherige Gerät verliert dann den Zugang.",
                   "A used personal diary code connects a new device only after a release by editors, once and for two "
                   "hours; the earlier device then loses access."), "app/diary/base.py"),
            (de_en("Wird eine Person einer Tagebuchstudie gelöscht, wird ihr Einladungscode im selben Schritt von ihr "
                   "entkoppelt (auch seine Freigabe endet); eine spätere Person kann nie über diesen Code verbunden "
                   "werden.",
                   "When a person of a diary survey is deleted, their invitation code is detached from them in the same "
                   "step (its release ends too); a later person can never be connected through that code."),
             "app/models/events.py, app/diary/base.py"),
            (de_en("Frei gewählte Webservice- und KI-Ziele dürfen die eigenen Netze des Betreibers (PROTECTED_NETS, "
                   "instance_overlay/protected_nets.txt) nicht erreichen. Prüfung aller DNS-Adressen einschließlich "
                   "IPv4 in IPv6; Verbindung nur zur geprüften Adresse. Zusätzliche Netze können gesperrt werden; "
                   "die festen KI-Anbieter (KI:connect.nrw, OpenAI) und administrativ freigegebene KI-Hosts sind "
                   "ausdrückliche Ausnahmen.",
                   "Freely chosen web-service and AI targets cannot reach the operator's own networks (PROTECTED_NETS, "
                   "instance_overlay/protected_nets.txt). Every DNS address is checked, including IPv4 embedded in IPv6; "
                   "connections use the checked address. Further networks may be blocked; the fixed AI providers "
                   "(KI:connect.nrw, OpenAI) and administratively allowed AI hosts are explicit exceptions."), "app/webservice.py, app/ai_access.py, config.py"),
            (de_en("Im Docker-Produktivbetrieb aktiviert: eingeschränkte Datenbankrolle für die Laufzeit, separate "
                   "Migrationsjobs mit Eigentümerrechten und getrennte Docker-Netze; nginx, Status und Rechenknecht "
                   "haben keinen Datenbankzugang, die Teilnahme-Container kein gemeinsames Netz mit dem Container der "
                   "Forschenden (den Abbruch einer Transkription nach einer Löschung reichen sie als Auftragsnummer über "
                   "die Datenbank an die Haushaltung weiter). Die Statusseite prüft den Rechenknecht indirekt über die App; "
                   "sie erhält nur den Gesundheitszustand, keine Auftragsdaten oder Rechenknecht-Zugangsdaten. "
                   "Für den lokalen Transkriptionsdienst speichert und zeigt sie nur, ob der Dienst läuft, gestört oder abgeschaltet ist, "
                   "keine Auftragszahlen, Kennungen, Audioinhalte, Transkripte oder Zugangsdaten. Diese Betriebsmessungen werden sieben "
                   "Tage gespeichert; die öffentliche Statusseite zeigt 24 Stunden",
                   "Enabled in Docker production: a restricted database role for runtime, separate migration jobs "
                   "with owner privileges and separate Docker networks; nginx, status and compute have no database access, "
                   "the participation containers share no network with the researchers' container (they hand the "
                   "cancel of a transcription after a deletion on as a job number through the database to the "
                   "housekeeping). "
                   "The status page checks compute indirectly through the app; it receives only health status, "
                   "no job data or compute credentials. For the local transcription service it stores and shows only whether "
                   "the service runs, is disrupted or is switched off, no job counts, identifiers, audio, transcripts or credentials. These operational "
                   "measurements are retained for seven days; the public status page shows 24 hours"),
             "deploy/docker/isolation/README.md"),
            (de_en("Vorbereitet, aber aus: eine eigene Datenbankrolle für die Teilnahme-Container, die nur die "
                   "Tabellen lesen und schreiben darf, die die Teilnahme braucht (Befragung, Antworten, Quoten, "
                   "Live-Abstimmung, Tagebuch, Löschcodes, Beschwerden, öffentliche Dashboards; von den Konten die Kontozeile "
                   "(Name, Zugehörigkeit, ORCID iD) für die Einwilligung); Anmeldedaten (Passwort, zweiter Faktor), Sitzungen, "
                   "Zugangsschlüssel, Protokolle und die Arbeit im Editor bleiben ihr verschlossen. Ein Einbruch auf der "
                   "Teilnahmeseite erreicht sie so nicht über die Datenbank. Von einer Befragung ändert sie nur den "
                   "Status und die Zahl der Ablehnungen, nicht Ablauf, Datenpool oder Einstellungen; Teilnahmen löscht "
                   "sie nur über eine Datenbankfunktion, die den Nachweis prüft (Löschcode, Teilnahme im Browser, "
                   "Schlüssel der Tagebuch-App, Ablehnung, Testdaten). Von einer Einladungsliste liest sie weder "
                   "Adresse noch Name: sie findet den Eintrag über den Prüfwert des persönlichen Links, vermerkt "
                   "begonnen oder teilgenommen und leert bei „keine weiteren E-Mails“ Adresse und Name. Was eine "
                   "Löschung mit dem Code außerhalb ihrer Rechte nach sich zieht (Ankerbeispiele im Kodierleitfaden, "
                   "die die gelöschte Antwort zitieren; Memos und Beispiele der Auswertung eines gelöschten Interviews; "
                   "der Platz eines Offline-Pakets), vermerkt sie als Aufräumschritt ohne Inhalt (Art, Befragung, "
                   "Nummern und Prüfwerte), den der Wartungsdienst innerhalb etwa einer Minute ausführt; die Teilnahme "
                   "selbst, ihre Dateien und Nachrichten sind sofort gelöscht. Neue "
                   "Tabellen bleiben zu, bis sie ausdrücklich eingeordnet sind",
                   "Prepared but off: a database role of its own for the participation containers, which may read and "
                   "write only the tables participation needs (survey, answers, quotas, live voting, diary, deletion "
                   "codes, complaints, public dashboards; of the accounts the account row (name, affiliation, ORCID iD) for the consent); "
                   "sign-in data (password, second factor), sessions, access keys, logs and the work in the editor stay closed "
                   "to it. A break-in on the participants' side thus does not reach them through the database. Of a "
                   "survey it changes only the status and the number of declines, not the flow, the data pool or the "
                   "settings; it deletes participations only through a database function that checks the proof "
                   "(deletion code, the participation in the browser, the diary app's key, a decline, test data). Of an "
                   "invitation list it reads neither address nor name: it finds the entry by the digest of the personal "
                   "link, notes begun or taken part, and empties address and name on “no further emails”. What a "
                   "deletion with the code entails beyond its rights (anchor examples in the coding guide that quote "
                   "the deleted answer; memos and examples of the analysis of a deleted interview; the place of an "
                   "offline pack) it notes as a clean-up step without content (kind, survey, numbers and digests), "
                   "which the housekeeping carries out within about a minute; the participation itself, its files and "
                   "messages are deleted at once. New "
                   "tables stay closed until they are classified explicitly"),
             "app/participant_grants.py, app/participant_erase.py, deploy/docker/participant-db-role.sh"),
            (de_en("Vorbereitet, aber aus: eine eigene Datenbankrolle für die Container der Interviewenden ohne Konto "
                   "(eigene Adresse, siehe oben), die nur die Tabellen lesen und schreiben darf, die die Seiten eines "
                   "Interviewlinks brauchen (Leitfaden, Interviews mit Aufnahmen und Transkripten, der Link selbst, "
                   "„Interviews kodieren“; von den Konten die Kontozeile mit dem Namen); Anmeldedaten, Sitzungen, "
                   "Organisationen, Protokolle, KI-Zugänge und alle anderen Befragungsarten bleiben ihr verschlossen. "
                   "Vom Leitfaden ändert sie nur seine Interview-Einstellungen und den Löschcode, vom Link nur Geräte "
                   "und letzte Nutzung. Neue Tabellen bleiben zu, bis sie ausdrücklich eingeordnet sind",
                   "Prepared but off: a database role of its own for the containers of the interviewers without an "
                   "account (own address, see above), which may read and write only the tables the pages of an "
                   "interviewer link need (guide, interviews with recordings and transcripts, the link itself, "
                   "coding interviews; of the accounts the account row with the name); sign-in data, sessions, "
                   "organisations, logs, AI accesses and all other survey types stay closed to it. Of the guide it "
                   "changes only its interview settings and the deletion code, of the link only devices and last use. "
                   "New tables stay closed until they are classified explicitly"),
             "app/interviewer_grants.py, deploy/docker/participant-db-role.sh"),
            (de_en("Jeder Container erhält nur die Geheimnisse, die er braucht (die Teilnahme-Container keine Zugänge zu "
                   "ORCID, Zenodo, KI-Diensten, kein Passwort des Mailservers und kein Datenbank-Superuser; ihre E-Mails, "
                   "etwa die Eingangsbestätigung einer Beschwerde, warten in der Mail-Warteschlange, bis die Wartung sie "
                   "binnen etwa einer Minute verschickt, danach bleiben Adresse und Text nicht gespeichert; mit eigenem "
                   "Schlüssel der Forschenden-Sitzungen können sie keine Sitzung der Forschenden ausstellen); "
                   "App-Container ohne Sonderrechte und mit nur lesbarem Dateisystem; der Webserver (nginx) nur mit "
                   "den vier Sonderrechten, die er braucht, der Zertifikatsdienst ohne Sonderrechte und mit nur "
                   "lesbarem Dateisystem",
                   "Each container gets only the secrets it needs (the participation containers no access to ORCID, "
                   "Zenodo, AI services, no password of the mail server and no database superuser; their emails, such "
                   "as the confirmation of receipt of a complaint, wait in the mail queue until the housekeeping sends "
                   "them within about a minute, after which address and text are not kept; with an own key for the "
                   "researchers' sessions they cannot issue a researcher's session); app containers without special "
                   "rights and with a read-only file system; the web server (nginx) with only the four special rights "
                   "it needs, the certificate service without special rights and with a read-only file system"),
             "deploy/docker/compose.yaml, app/mail.py, app/cookies.py"),
            (de_en("Einzelne E-Mails (Einmal-Links, Hinweise an Konten) warten wie die Einladungen einer Serie in der "
                   "Mail-Warteschlange, bis sie verschickt sind, gewöhnlich wenige Sekunden; so geht keine mit einem "
                   "Neustart verloren. Nach dem Versand bleiben Adresse und Text nicht gespeichert; was sieben Tage "
                   "lang nicht verschickt werden konnte, wird gelöscht",
                   "Single emails (one-time links, notices to accounts) wait like the invitations of a series in the "
                   "mail queue until they are sent, usually a few seconds; so none is lost with a restart. After "
                   "sending, address and text are not kept; what could not be sent for seven days is deleted"),
             "app/mail.py, app/mailqueue.py"),
            (de_en("Arbeit, die eine Seite hinterlässt (Nachricht an Slack, Ablage in Coscine, Mediendatei aus "
                   "Coscine, Prüfung und Zeitstempel einer Siegelkette), steht als Auftrag in einer Tabelle und wird "
                   "von einem eigenen Container erledigt; so geht sie mit einem Neustart nicht verloren. Ein Auftrag nennt Art, Befragung, Konto und Zustand, nie einen Schlüssel "
                   "oder ein Token; der Text einer Slack-Nachricht steht dort nur, bis sie verschickt ist (höchstens "
                   "drei Versuche innerhalb weniger Minuten), danach wird er geleert. Erledigte Aufträge werden nach "
                   "30 Tagen gelöscht",
                   "Work a page leaves behind (a message to Slack, an upload to Coscine, a media file from Coscine, the check "
                   "and the timestamp of a seal chain) is kept as a job in a table and carried out by a container of its own; so it is not lost with a restart. A job "
                   "names kind, survey, account and state, never a key or a token; the text of a Slack message stays "
                   "there only until it is sent (at most three attempts within a few minutes) and is emptied "
                   "afterwards. Finished jobs are deleted after 30 days"),
             "app/background_jobs.py, app/notify.py, app/coscine.py, app/seal.py"),
            (de_en("Schlüssel beim Start auf Länge, Zufall und ratbare Wörter geprüft: Ein zu kurzer oder zufallsloser "
                   "verhindert den Start, ein schwacher wird bei jedem Start gemeldet; eigene, per HKDF abgeleitete "
                   "Schlüssel je Zweck für neue Zwecke; Wechsel eines Schlüssels mit dem alten als Rückfall, gespeicherte "
                   "Geheimnisse werden neu verschlüsselt; eine unverschlüsselte Mail-Anmeldung wird laut gemeldet",
                   "Keys checked for length, randomness and guessable words at the start: one too short or without "
                   "randomness stops the start, a weak one is reported at every start; keys of their own per purpose, "
                   "derived by HKDF, for new purposes; a key is changed with the old one as a fallback, stored secrets "
                   "are encrypted anew; an unencrypted mail login is reported loudly"),
             "app/key_strength.py, app/subkeys.py, app/key_rotation.py, app/mail.py"),
        ]),
        (de_en("Integrität", "Integrity"), [
            (de_en("Aktualisierungen der Plattform nur aus signierten Releases (Manifest mit SHA-256 des Quellpakets, "
                   "Signatur gegen die hinterlegten Schlüssel des Servers geprüft); ein getrennter Dienst auf dem Server "
                   "spielt sie ein, die Web-App schreibt nur einen Auftrag (kein Zugriff auf Docker, keine Schlüssel); "
                   "nur Admins der Plattform mit frischer Anmeldung, nur mit UPDATE_FROM_WEB=1; jeder Lauf im Protokoll",
                   "Updates of the platform only from signed releases (manifest with the SHA-256 of the source package, "
                   "signature checked against the keys kept on the server); a separate service on the server brings "
                   "them in, the web app only writes a request (no access to Docker, no keys); only platform admins with "
                   "a fresh sign-in, only with UPDATE_FROM_WEB=1; every run in the protocol"),
             "deploy/docker/update_service.py, app/updates.py"),
            (de_en("Schutz vor seitenübergreifenden Anfragen (CSRF) für jedes Formular; das Token angemeldeter Forschender "
                   "gilt 12 Stunden (CSRF_HOURS) und wird bei jeder Anmeldung neu vergeben",
                   "Protection against cross-site requests (CSRF) for every form; the token of signed-in researchers is "
                   "valid for 12 hours (CSRF_HOURS) and renewed with every sign-in"), "app/extensions.py, app/factory/database.py"),
            (de_en("Siegelkette der Teilnahmen mit Zeitstempel des DFN (öffentlich nur Hashwerte, Fallzahlen und "
                   "Löschwege; nach Löschung durch die Plattform oder mit dem Konto ohne Titel der Befragung); "
                   "Präregistrierung als ZIP mit SHA-256",
                   "Seal chain of participations with DFN time stamps (public: hash values, case counts and ways of "
                   "deletion only; after a deletion by the platform or with the account without the survey's title); "
                   "pre-registration as ZIP with SHA-256"),
             "app/seal.py, app/prereg.py"),
            (de_en("Signierte Rückwege (externer Abschnitt) und signierte Nachrichten zum Rechenknecht (HMAC)",
                   "Signed return links (external section) and signed messages to the compute node (HMAC)"),
             "app/external.py, app/compute.py"),
            (de_en("Bearbeitungsspuren und Rückgängig je Änderung", "Editing traces and undo per change"),
             "app/models/platform.py (EditMark, EditStep)"),
        ]),
        (de_en("Verfügbarkeit und Belastbarkeit", "Availability and resilience"), [
            (de_en("Datenbank und Dateien werden im Linux-Docker-Betrieb in einem gemeinsamen Sicherungsfenster geschützt; Antworttransaktionen und Dateioperationen beim Abschluss warten während dieses Fensters, eine Anfrage höchstens einige Sekunden (STORAGE_GATE_WAIT), danach bittet die Seite, sie erneut zu senden; nichts davon wird halb gespeichert. Die Sperre endet vor einer externen Übertragung.",
                   "On the Linux Docker server, database and files share a protected backup window; answer transactions and their commit file operations wait during that window, a request at most a few seconds (STORAGE_GATE_WAIT), after which the page asks to send it again; nothing of it is stored halfway. The gate ends before any offsite transfer."),
             "app/storage_guard.py, tools/storage_backup_lock.py, deploy/docker/backup.sh"),
            (de_en("Sicherung der Datenbank alle vier Stunden (14 Tage) und vor jeder Aktualisierung; hochgeladene "
                   "Dateien alle vier Stunden als Schnappschuss, nur neue oder geänderte Inhalte kosten Platz (14 Tage); "
                   "auf dem Server selbst. Mit BACKUP_ENCRYPT_KEY liegen die regelmäßigen Dumps und die "
                   "Upload-Schnappschüsse nur verschlüsselt da (GPG oder age, öffentlicher Schlüssel; der private nur "
                   "offline bei den Betreibern); die Dumps vor einer Aktualisierung gleich nach einem gelungenen Deploy. "
                   "Kopie außerhalb (verschlüsselt) vorbereitet, aber aus",
                   "Database backup every four hours (14 days) and before every update; uploaded files every four "
                   "hours as a snapshot, only new or changed contents take space (14 days); on the server itself. With "
                   "BACKUP_ENCRYPT_KEY the regular dumps and the upload snapshots lie encrypted only (GPG or age, public "
                   "key; the private one offline with the operators only); the dumps before an update right after a "
                   "deploy that went through. A copy off the server (encrypted) prepared but off"),
             "deploy/docker/backup.sh, snapshot_uploads.py, lock_uploads.sh, offsite.sh"),
            (de_en("Die Sicherungen liegen außerhalb der Container der App; Admins der Plattform sehen unter "
                   "Administration > Server nur ihre Liste (Name, Größe, Zeitpunkt). Herunterladen, Zurückspielen und "
                   "Löschen geht nur auf dem Server selbst, so führt eine übernommene Admin-Anmeldung nicht an die Daten "
                   "der Sicherungen",
                   "The backups lie outside the app's containers; platform admins see only their list (name, size, "
                   "time) under Administration > Server. Downloading, restoring and deleting happen on the server "
                   "itself only, so a taken-over admin sign-in does not lead to the data in the backups"),
             "deploy/docker/backup.sh (backups.json), app/backups.py"),
            (de_en("Teilnahme, Einstellung „Schneller blättern, auch bei schwachem Netz“: Die Antworten des laufenden "
                   "Blocks liegen nur im Sitzungsspeicher des Tabs (sessionStorage), bis der Server sie bestätigt; jede "
                   "Seite geht einzeln mit CSRF-Schutz an den Server, doppelte Sendungen ändern nichts, am Blockende "
                   "prüft der Server alles erneut; der Speicher endet mit dem Tab, kein Cookie, keine Kennung",
                   "Participation, setting “Page through faster, even on a weak connection”: the answers of the current block "
                   "stay only in the tab's session storage (sessionStorage) until the server confirms them; each page goes "
                   "to the server on its own with CSRF protection, sending it twice changes nothing, at the end of the block "
                   "the server checks everything again; the storage ends with the tab, no cookie, no identifier"),
             "app/blockload.py, app/static/participant.js"),
            (de_en("Zwei Container für die Teilnahme, nacheinander neu gestartet; getrennte Container für Forschende",
                   "Two containers for participation, restarted one after the other; separate containers for researchers"),
             "deploy/docker/compose.yaml"),
            (de_en("Speicher- und Prozessgrenzen je Container: Eine ausufernde Anfrage oder Schätzung reißt die Datenbank "
                   "nicht mit", "Memory and process limits per container: a runaway request or estimation does not take "
                   "the database down"), "deploy/docker/compose.yaml"),
            (de_en("Ratenbegrenzungen für Anmeldung (nur Fehlversuche zählen), Teilnahme, Löschcodes, Tokens, "
                   "Kommentare, E-Mails; die für Codes, Anmeldung und Tokens für alle Prozesse in der Datenbank; dazu eine "
                   "Bremse je Adresse in nginx",
                   "Rate limits for sign-in (only failed attempts count), participation, deletion codes, tokens, "
                   "comments, mails; those for codes, sign-in and tokens for all processes in the database; and a brake "
                   "per address in nginx"),
             "config.py, app/limits.py, deploy/docker/nginx"),
            (de_en("Sicherheitsprotokoll: Anmeldungen, Fehlversuche, Sperren, Passwort- und Faktoränderungen, Passkeys, Einmal-Links, "
                   "Einladungen und Beitrittslinks, Ratenbegrenzungen; ohne IP-Adresse und ohne Geheimnisse",
                   "Security log: sign-ins, failed attempts, locks, changes of password and factor, passkeys, one-time links, "
                   "invitations and join links, rate limits; without IP address and without secrets"),
             "app/security_log.py"),
            (de_en("Kosten- und Lastgrenzen der KI: Tagesbudget der Plattform, gleichzeitige Aufrufe, Ausgabelimit",
                   "Cost and load limits of the AI: daily budget of the platform, calls at the same time, output limit"),
             "app/limits.py, app/ai.py"),
            (de_en("Speicherplatz je Befragung und Konto für hochgeladene Dateien, Mindestplatz auf der Platte; Prüfung "
                   "und Schreiben unter einer gemeinsamen Sperre über Prozesse, Container und Server hinweg (Datenbank und "
                   "Dateisperre). Eine lokale "
                   "Belegungskarte hält vorhandene Dateipfade und Größen sowie laufende Reservierungen; Änderungen "
                   "werden unter der Sperre nachgeführt und regelmäßig mit den Dateien abgeglichen. Unbekannte "
                   "Schreibwege werden vollständig nachgezählt. Verwaiste Belegungseinträge entfernt der Hintergrundabgleich.",
                   "Storage room per survey and account for uploaded files, minimum free space on the disk; admission "
                   "and writing under a shared lock across processes, containers and servers (database and file lock). "
                   "A local inventory holds "
                   "existing file paths and sizes and outstanding reservations; changes are recorded under the lock "
                   "and regularly reconciled with the files. Unknown writers use full physical counting. "
                   "Background reconciliation removes orphaned inventory entries."),
             "app/media.py, app/storage_room.py, app/locks.py, app/storage_usage.py"),
            (de_en("Große Exporte teilen sich eine Lastgrenze; ZIP-Bilder werden stückweise gelesen, JSON und ZIP haben "
                   "Größenbudgets. Zu große JSON-Downloads wechseln auf ZIP.",
                   "Large exports share a work limit; ZIP images are read in chunks, JSON and ZIP have size budgets. "
                   "Oversized JSON downloads switch to ZIP."), "app/heavy.py, app/transfer.py, app/survey_files.py"),
        ]),
        (de_en("Nichtverkettung", "Unlinkability"), [
            (de_en("Organisationen als logische Trennung in einer Datenbank: Gruppen teilen nur innerhalb ihrer "
                   "Organisation, die Personensuche findet nur Personen der eigenen Organisationen und gemeinsamer "
                   "Befragungen; über den Zaun nur die persönliche Einladung in eine Befragung. Je Organisation lässt "
                   "sich festlegen, dass nur ihre Admins oder nur die Plattform Personen von außen hereinholen, und dass "
                   "sich ihre Mitglieder nur als „Mitglied 12“ sehen (ohne Name und ORCID iD; Namen sehen Admins und "
                   "Gruppenleitungen, Teilnehmende die Verantwortlichen). "
                   "Plattform-Admins und der Serverbetrieb sehen alle Organisationen",
                   "Organisations as a logical separation in one database: groups share only within their "
                   "organisation, the people search finds only people of one's own organisations and shared surveys; "
                   "across the fence only the personal invitation to a survey. Per organisation it can be set that "
                   "only its admins or only the platform bring in people from outside, and that its members see each other "
                   "only as “Member 12” (without name and ORCID iD; admins and group leads see names, participants "
                   "the people responsible). Site admins and server "
                   "operation see all organisations"), "app/orgs.py, app/access.py, app/surveys/people.py"),
            (de_en("Kontaktabschnitt ohne Verbindung zur Teilnahme, ohne Zeitstempel", "Contact section without a link "
                   "to the participation, without a timestamp"), "app/models/questionnaire.py (ContactEntry)"),
            (de_en("Ersatzkennungen in der gemeinsamen Auswertung mit eigenem Schlüssel", "Substitute identifiers in the "
                   "pooled analysis with a key of its own"), "app/constructs.py (POOL_KEY)"),
            (de_en("Getrennte Adressen und Container für Teilnehmende und Forschende (wenn eingerichtet)",
                   "Separate addresses and containers for participants and researchers (when set up)"), "app/hosts.py"),
            (de_en("Rechenknecht erhält nur pseudonymisierte Modelldaten", "The compute node only gets pseudonymised "
                   "model input"), "app/compute.py"),
            (de_en("Dashboard- und Quotenlinks zeigen nur zusammengefasste Zahlen", "Dashboard and quota links show "
                   "aggregated figures only"), "app/boards/"),
            (de_en("Tagebuchstudien: ein zufälliger Schlüssel je Studie, auf dem Server nur als Hash; keine Gerätekennung; "
                   "die App leert vor jedem Eintrag Cookies und Speicher der WebView, zwei Studien eines Telefons lassen "
                   "sich nicht verbinden; Nutzungsstatistik der WebView an Google abgeschaltet, Fragebögen vom Autofill "
                   "ausgenommen; veröffentlichte Daten mit neu vergebener Personennummer. Offlineantworten liegen "
                   "einzeln mit AES-GCM verschlüsselt in einer privaten SQLite-Datenbank. Kennungen und UTC-Tage werden "
                   "nur als HMAC-Suchwerte mit zufälligem, verschlüsselt abgelegtem Schlüssel indiziert; Gleichheit und "
                   "Anzahlen bleiben erkennbar, Inhalte und genaue Zeiten verschlüsselt. Die Übernahme der alten Queue "
                   "wird vollständig bestätigt, bevor deren Ablage entfernt wird; defekte Datenbanken werden nicht "
                   "automatisch gelöscht. Löschung einzelner Antworten überschreibt nicht die gesamte Warteschlange.",
                   "Diary surveys: one random key per diary survey, on the server only as a hash; no device identifier; the app "
                   "clears cookies and storage of the WebView before every entry, two diary surveys on one phone cannot be "
                   "linked; the WebView's usage statistics to Google switched off, questionnaires excluded from autofill; published data with a newly assigned person number. Offline answers are individually AES-GCM "
                   "encrypted in a private SQLite database. Identifiers and UTC days are indexed only as HMAC lookup "
                   "values with a random, encrypted key; equality and counts remain visible, contents and exact times "
                   "stay encrypted. Migration of the old queue is fully committed before its source is removed; corrupt "
                   "databases are not automatically deleted. Erasing individual answers does not rewrite the entire "
                   "queue."), "app/diary/api.py, app/export.py"),
        ]),
        (de_en("Transparenz", "Transparency"), [
            (de_en("Datenschutzseite der Plattform und je Befragung; Standardabsätze der Einwilligung je eingeschalteter "
                   "Funktion", "Privacy page of the platform and per survey; standard paragraphs of the consent per "
                   "feature switched on"), "app/templates/public/privacy.html, app/items/consent.py"),
            (de_en("Nachweis der Rechtsgrundlage hochgeladener Texte: Wer Transkripte oder andere Texte aus einem "
                   "früheren Projekt hochlädt („Texte hochladen“), bestätigt je Upload, dass eine Rechtsgrundlage "
                   "vorliegt und die Texte pseudonymisiert sind; ohne die Bestätigung wird nichts übernommen. Jeder "
                   "Text behält, wer das wann bestätigt hat. Von einer PDF-Datei wird nur der Text gelesen, die Datei "
                   "nicht gespeichert; eine verschlüsselte Datei wird abgewiesen",
                   "Proof of the legal basis of uploaded texts: whoever uploads transcripts or other texts from an "
                   "earlier project (“Upload texts”) confirms with each upload that there is a legal basis and that the "
                   "texts are pseudonymised; without the confirmation nothing is taken. Each text keeps who confirmed "
                   "this and when. Of a PDF file only the text is read, the file is not stored; an encrypted file is "
                   "refused"), "app/interview/texts.py, app/upload_check.py"),
            (de_en("Nachweis der Einwilligung (Art. 7 Abs. 1 DSGVO): Je Fragebogen-Fassung ist festgehalten, welche "
                   "Bestätigungen gefragt wurden, und jeder Wortlaut der Einwilligung, dem jemand zustimmen konnte, mit "
                   "dem Zeitpunkt, ab dem er galt (beim Start und bei jeder Korrektur im Feld). Der Export nennt je "
                   "Teilnahme die Fassung und bei mehreren Wortlauten die Nummer dessen, den die Seite beim Zustimmen "
                   "zeigte (wurde er seit dem Anzeigen korrigiert, kommt die Seite erneut); die Wortlaute stehen im "
                   "Fragebogen-Dokument der Exporte. Für Befragungen, die vor dem 27.11.2026 begonnen haben, ist der "
                   "Wortlaut ab diesem Tag festgehalten",
                   "Proof of consent (Art. 7 (1) GDPR): for each questionnaire version it is recorded which "
                   "confirmations were asked, and every wording of the consent someone could agree to, with the time "
                   "from which it applied (at the start and with every correction in the field). The export names the "
                   "version of each participation and, with several wordings, the number of the one the page showed "
                   "at the agreement (if it was corrected since it was shown, the page comes again); the wordings are in the "
                   "questionnaire document of the exports. For surveys that started before 27 November 2026 the "
                   "wording is recorded from that day on"), "app/items/consent.py, app/lifecycle.py, app/export.py"),
            (de_en("Pflichtangaben nach Art. 13 DSGVO: Der Standardtext der Einwilligung nennt Empfänger (Server der "
                   "Plattform, Betreiber als Auftragsverarbeiter, KI-Dienst nach Bestätigung), Speicherdauer oder ihre "
                   "Kriterien, Rechtsgrundlage und Widerruf mit Wirkung für die Zukunft; die Datenschutzseite je "
                   "Befragung nennt Verantwortliche, Datenschutzbeauftragte (Angabe der Forschenden oder der "
                   "Installation), die Rechte nach Art. 15 bis 21 und die Aufsichtsbehörde",
                   "Information under Art. 13 GDPR: the standard consent text names the recipients (the platform's "
                   "server, the operator as processor, the AI service once confirmed), the retention period or its "
                   "criteria, the legal basis and withdrawal with effect for the future; the privacy page of each survey "
                   "names the controller, the data protection officer (as entered by the researchers or set by the "
                   "installation), the rights under Art. 15 to 21 and the supervisory authority"),
             "app/items/consent.py, app/templates/participant/privacy.html, instance_overlay/README.md"),
            (de_en("Gestufte Darstellung der Einwilligung (Art. 12 Abs. 1 DSGVO; Leitlinien WP260 zur Transparenz): Mit dem "
                   "Häkchen „Gestufte Darstellung“ (für neue Befragungen an) zeigt die Teilnahmeseite bis zum Kontakt alles "
                   "offen, was für die Entscheidung nötig ist: Zweck mit Ethikvotum, Ablauf mit Vergütung, Freiwilligkeit, "
                   "Anonymität mit Speicherdauer und einer Zeile zu allem, was zusätzlich erfasst wird (Cookie, IP-Region, "
                   "Prüffelder und Ähnliches), Verwendung, Widerruf und Löschen, Rechte mit Link zur Datenschutzseite, "
                   "Verantwortliche samt Verantwortlichem im Sinne der DSGVO und Kontakt. Nur die Einzelheiten der "
                   "zusätzlich erfassten Angaben und die getrennten Angaben lassen sich danach aufklappen. Der "
                   "gespeicherte Wortlaut, dem zugestimmt wird, Druck und Exporte bleiben vollständig",
                   "Layered display of the consent (Art. 12 (1) GDPR; WP260 guidelines on transparency): with the tick "
                   "\"Layered display\" (on for new surveys) the participant page shows, up to the contact, everything "
                   "needed to decide: purpose with ethics review, procedure with compensation, voluntariness, anonymity "
                   "with the retention period and a line on everything also recorded (cookie, IP region, check fields and "
                   "the like), use, withdrawal and deletion, rights with a link to the privacy page, the people "
                   "responsible with the controller under the GDPR, and the contact. Only the details of what is also "
                   "recorded and the separate details can be unfolded after it. The stored wording agreed to, printing "
                   "and the exports stay complete"),
             "app/items/consent.py, app/templates/items/consent/participant.html"),
            (de_en("Besondere Kategorien (Art. 9 DSGVO): Schalter je Befragung; der Standardtext nennt Art. 9 Abs. 2 lit. a, "
                   "Teilnehmende willigen mit einem eigenen Häkchen ausdrücklich ein; Einstellungen und Startprüfung "
                   "weisen auf eine Datenschutz-Folgenabschätzung durch die Forschenden hin. Tonaufnahmen "
                   "(Sprachnachricht) mit eigenem Häkchen; sie werden nicht veröffentlicht. Welche Bestätigungen eine "
                   "Befragung verlangt, steht ab dem Start fest",
                   "Special categories (Art. 9 GDPR): a switch per survey; the standard text names Art. 9(2)(a), "
                   "participants give explicit consent with a tick of its own; the settings and the pre-launch check "
                   "point the researchers to a data protection impact assessment. Audio recordings (voice message) with "
                   "a tick of their own; they are not published. Which confirmations a survey asks is fixed from its "
                   "start"), "app/items/consent.py, app/design.py, app/lifecycle.py"),
            (de_en("Dateien der Teilnehmenden (Element „Datei hochladen“, experimentell): Bilder werden auf dem Server neu "
                   "geschrieben, ohne Metadaten (kein EXIF, keine GPS-Position, keine Kamera), höchstens 2560 Pixel, mit "
                   "einer Grenze für Pixelzahl und Speicherbedarf vor dem Lesen; PDF-Dateien werden vor dem Speichern "
                   "geprüft (jedes Objekt, auch komprimierte Teile) und mit Skripten, eingebetteten Dateien, Formular- "
                   "oder Startaktionen oder Verschlüsselung abgelehnt, sonst neu geschrieben: nur die Seiten, ohne "
                   "Dokumentangaben wie Autor oder Programm; nie eingebettet angezeigt, nur heruntergeladen; kein "
                   "eigener Virenscan. Grenzen je Datei (8 MB), Seite, Befragung (FILES_MAX_MB) und Absender (Platz "
                   "und Leseaufwand), höchstens zwei Dateien werden je Server zugleich gelesen; Ablage außerhalb der "
                   "öffentlich erreichbaren Dateien; nie an KI, KI-Agenten oder Programmschnittstellen; Löschung mit der "
                   "Teilnahme, der Frist „Antworten“ und der Befragung",
                   "Participants' files (element “File upload”, experimental): images are written anew on the server, "
                   "without metadata (no EXIF, no GPS position, no camera), at most 2560 pixels, with a bound on the "
                   "pixel count and the memory needed before reading; PDF files are checked before they are stored "
                   "(every object, compressed parts too) and refused with scripts, embedded files, form or launch "
                   "actions or encryption, otherwise written anew: the pages alone, without document information such "
                   "as author or program; never shown embedded, only downloaded; no virus scan of its own. Bounds per "
                   "file (8 MB), page, survey (FILES_MAX_MB) and sender (room and the work of reading), at most two "
                   "files are read at a time per server; kept outside the publicly reachable files; never to AI, AI agents or program interfaces; "
                   "deleted with the participation, the period “answers” and the survey"),
             "app/items/file_upload.py, app/upload_check.py, app/api/tools_page.py"),
            (de_en("Datenfluss je Befragung als Word (Daten › Dokumentation): die Schritte von Abschnitt 4 mit den "
                   "Einstellungen der Befragung, für das Verzeichnis der Forschenden; ohne Antworten",
                   "Data flow per survey as Word (Data › Documentation): the steps of section 4 with the settings of the "
                   "survey, for the researchers' record; without answers"), "app/data_flow_docx.py"),
            (de_en("Nutzungsbedingungen mit Versionsstand und Zustimmung je Fassung", "Terms of use with a version and "
                   "acceptance per version"), "licence.md, app/terms.py"),
            (de_en("Protokoll datenschutzrelevanter Handlungen; KI-Nutzung je Zweck; dieses Konzept",
                   "Log of data-protection actions; AI usage per purpose; this concept"), "app/audit.py, app/ai_stats.py"),
            (de_en("Seite „KI-Nutzung“: Jede Person sieht ihre KI-Aufrufe der letzten 30 Tage und welcher Zugang "
                   "benutzt wird", "Page “AI usage”: every person sees their AI calls of the last 30 days and which "
                   "access is used"), "app/ai_access.py, app/templates/accounts/ai.html"),
        ]),
        (de_en("Intervenierbarkeit", "Intervenability"), [
            (de_en("Teilnehmende löschen selbst: 15 Minuten nach Ende im Browser, danach mit Löschcode (sofern eingeschaltet); Löschanfragen auf der Seite "
                   "„Export“", "Participants delete themselves: 15 minutes after completion in the browser, then with the deletion code (if switched on); "
                   "deletion requests on the page “Export”"), "app/erasure.py, app/public.py"),
            (de_en("Beschwerdeformular auf der Datenschutzseite; Admins können Befragungen pausieren und löschen",
                   "Complaint form on the privacy page; admins can pause and delete surveys"),
             "app/feedback.py, app/platform_erase.py"),
            (de_en("Konten löschen sich selbst oder werden von Admins gelöscht", "Accounts delete themselves or are "
                   "deleted by admins"), "app/accounts.py"),
            (de_en("Schalter „Generative KI nutzen“ je Konto: aus, schickt Askurious nichts der Person an KI-Dienste",
                   "Switch “Use generative AI” per account: off, Askurious sends nothing of the person to AI services"),
             "app/ai_access.py, app/ai.py"),
        ]),
        (de_en("Datenminimierung", "Data minimisation"), [
            (de_en("Keine IP-Adressen gespeichert; Land und Bundesland nur auf Wunsch, aus einer Tabelle auf dem Server",
                   "No IP addresses stored; country and federal state only on request, from a table on the server"),
             "app/geoip.py"),
            (de_en("Funktionssuche: gezählt wird nur, welche Funktion gewählt wurde, je Organisation, ohne Person und "
                   "ohne Zeitpunkt; Befragungen, Konstrukte und Fragen als Treffer sieht nur, wer sie öffnen darf, und "
                   "sie werden nie gezählt",
                   "Function search: only which function was picked is counted, per organisation, without the person "
                   "and without a time; surveys, constructs and questions appear as results only to those who may open "
                   "them, and they are never counted"), "app/find.py"),
            (de_en("Geräteangaben nur in Klassen, nie die Kennung des Browsers", "Device information in classes only, "
                   "never the browser's user agent"), "app/paradata.py"),
            (de_en("Standort voreingestellt gerundet; nach der Frist für Kennungen vergröbert", "Location rounded by "
                   "default; coarsened after the period for identifiers"), "app/items/geolocation.py, app/retention.py"),
            (de_en("Aufbewahrungsfristen je Befragung, voreingestellt; Löschungen nur als Anzahl je Tag gezählt",
                   "Retention periods per survey, preset; deletions counted only as a number per day"),
             "app/retention.py, app/erasure.py"),
            (de_en("Löschungen gehen bis zu Ende: die Fristen jeder Befragung für sich (ein Fehler hält keine andere auf), "
                   "und Dateien gelöschter Befragungen und Teilnahmen werden in jeder Haushaltsrunde erneut entfernt, "
                   "bis nichts mehr übrig ist",
                   "Deletions are carried through: the periods of each survey on their own (an error holds up no "
                   "other), and files of deleted surveys and participations are removed again in every housekeeping "
                   "round until nothing is left"), "app/retention.py, app/cleanup.py, app/lifecycle.py"),
            (de_en("Papierfragebögen: Scans in Graustufen ohne Metadaten, nicht öffentlich abrufbar, nach der Übernahme "
                   "gelöscht (voreingestellt 30 Tage); Seiten anderer Befragungen werden nicht gespeichert; die PDFs der "
                   "Druckaufträge (Bogennummern mit Löschcodes) gehen mit derselben Frist, sobald alle Bögen erledigt "
                   "sind, spätestens mit den Aufbewahrungsfristen der Befragung",
                   "Paper questionnaires: scans in greyscale without metadata, not publicly reachable, deleted after "
                   "the takeover (30 days by default); pages of other surveys are not stored; the PDFs of the print "
                   "runs (sheet numbers with deletion codes) go after the same time once all sheets are done, at the "
                   "latest with the survey's retention periods"), "app/paper.py"),
            (de_en("Randomisierte Antworttechnik (Element „Heikle Frage (Kreuzmodell)“): gespeichert wird nur, ob beide "
                   "oder keine von zwei Aussagen zutreffen oder genau eine; die harmlose Aussage wird nie einzeln erfragt, "
                   "eine einzelne Antwort sagt über die heikle Aussage nichts aus; ausgewertet wird nur der Anteil in der "
                   "Stichprobe, kein Wert je Person. Für Programme und KI-Agenten bleiben seine Spalten leer; in "
                   "Tagebuchstudien wird das Element nicht angeboten",
                   "Randomized response technique (element “Sensitive question (crosswise model)”): only whether both or "
                   "neither of two statements apply, or exactly one, is stored; the innocuous statement is never asked on "
                   "its own, a single answer says nothing about the sensitive statement; only the share in the sample is "
                   "analysed, no value per person. Its columns stay empty for programs and AI agents; diary studies do "
                   "not offer the element"), "app/items/crosswise.py, app/rrt.py"),
            (de_en("Listen-Experiment (Element „Heikle Frage (Listen-Experiment)“): gespeichert wird nur, wie viele "
                   "Aussagen einer Liste zutreffen, nie welche; ob die Liste die heikle Aussage enthielt, wird zufällig "
                   "gezogen; ausgewertet wird nur der Anteil in der Stichprobe, kein Wert je Person. Für Programme und "
                   "KI-Agenten bleiben seine Spalten leer; in Tagebuchstudien wird das Element nicht angeboten",
                   "List experiment (element “Sensitive question (list experiment)”): only how many statements of a list "
                   "apply is stored, never which; whether the list held the sensitive statement is drawn at random; only "
                   "the share in the sample is analysed, no value per person. Its columns stay empty for programs and AI "
                   "agents; diary studies do not offer the element"), "app/items/list_experiment.py, app/listexp.py"),
            (de_en("KI-Kodierhilfe: nur echte Teilnahmen, gekürzte Texte, keine Speicherung beim Anbieter",
                   "AI coding help: real participations only, shortened texts, no storage at the provider"),
             "app/coding_ai.py"),
            (de_en("Webserver protokolliert keine Adressen und keine Teilnahmeseiten", "The web server logs no addresses "
                   "and no participation pages"), "deploy/docker/nginx"),
        ]),
    ]
