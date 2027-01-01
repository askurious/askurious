# Programmzugänge (Schnittstelle)

Mit einem Programmzugang lädt ein Skript oder Programm Befragungen, Datensätze, Interviews und Metadaten direkt von Askurious, ohne dass Sie jedes Mal von Hand herunterladen. Die Schnittstelle liegt unter `/api/v1`, spricht JSON und liefert dieselben Dateien wie die Knöpfe unter „Export“. Ihre Beschreibung steht maschinenlesbar unter [/api/v1/openapi.json](/api/v1/openapi.json) (OpenAPI 3.1) und unten als Referenz; beide entstehen aus derselben Liste der Abrufe.

## 1. Token anlegen

Unter Konto › Verbindungen › **Programmzugänge (MCP)** öffnet „Token anlegen“ einen Dialog: ein Name (wofür), die Laufzeit (Standard 90 Tage, höchstens 365), die **Bereiche** und die Befragungen (alle oder nur ausgewählte). Dazu bestätigen Sie, dass über das Token Daten die Plattform verlassen und Sie für das Programm verantwortlich sind. Das Anlegen verlangt eine frische Anmeldung.

Unter jedem Token klappt **Letzte Aufrufe** die letzten 20 Abrufe und Werkzeugaufrufe aus dem Zugriffsprotokoll auf: Zeit, Art, Befragung und Bereich oder Werkzeug.

Das Token (es beginnt mit `askpt_`) wird genau einmal angezeigt; Askurious speichert nur einen Prüfwert. Legen Sie es als Umgebungsvariable ab, etwa `ASKURIOUS_TOKEN` in der Datei `.Renviron`, nicht im Skript. Neben dem Token stehen dort, was ein Programm sonst braucht: die Adresse für KI-Agenten (`…/mcp`), die Adresse für Skripte (`…/api/v1`) und die Kopfzeile `Authorization: Bearer <Token>`, dazu zum Kopieren eine MCP-Konfiguration als JSON, der Befehl für Claude Code und ein Abruf mit curl, jeweils mit dem Token darin.

Ein Token steht für Ihre Person: Es liest, was Sie lesen dürfen, und nie mehr. Die Rolle in jeder Befragung wird bei jedem Abruf geprüft. Das Token endet mit seinem Ablauf, beim Widerrufen, beim Ändern des Passworts, mit „Überall abmelden“, mit der Sperre oder dem Ende des Kontos, mit dem Löschen des Kontos und wenn die Admins Ihrer Organisation Programmzugänge ausschalten.

## 2. Bereiche

Ein Bereich sagt, was ein Token darf, nicht durch welche Tür: Dieselben Bereiche gelten für Skripte über `/api/v1` und für KI-Agenten über die Agenten-Schnittstelle (MCP). Im Dialog stehen sie als Tabelle: Befragungen, Daten, Interviews und Tonaufnahmen je mit „lesen“, „bearbeiten“ und „anlegen“, wo es das gibt; darunter zwei eigene Haken für das, was die Plattform verlässt oder kostet („Bilder erzeugen“, „Antworten und Interviews an KI weitergeben“), und für Admins „Monitoring lesen“. Voreingestellt ist nur „Befragungen lesen“.

| Bereich | erlaubt | Rolle in der Befragung |
|---|---|---|
| `surveys:read` | Liste, Angaben, Fragebogen, Spalten, Metadaten (DDI, CDIF), Stand der Datenerhebung, Teilnahmelink, Prüfung vor dem Start, Übersetzungen lesen; die Angaben des Editors für einen Agenten | Ansehen (Fragebogen als Datei: Bearbeiten) |
| `surveys:write` | Entwürfe bearbeiten: Übersetzungen, Blöcke, Elemente, Konstrukte, Ablauf, Einstellungen, Sprachen, Bildstil, Leitfadenthemen und -fragen, Fragen und Folien von Live-Abstimmungen, Rückgängig und Wiederholen, Dummy-Daten | Bearbeiten |
| `surveys:create` | neue Entwürfe anlegen: Befragungsdateien und Leitfäden einlesen; leere Entwürfe jeder Art (Fragebogen, Tagebuchstudie, Leitfaden, Live-Abstimmung); schließt `surveys:write` und `surveys:read` ein; nur in Tokens ohne Beschränkung auf Befragungen | Bearbeiten (und das Recht, Befragungen anzulegen) |
| `data:read` | Datensatz (JSON, CSV, .rds, .sav, .dta), Codebuch, Ergebnistabellen, Ergebnisse je Frage in Zahlen (`results/summary`; Zahlen unter 5 als „< 5“), Modellergebnisse in Zahlen (`results/models`: Teilnutzen und Wichtigkeiten der HB-Schätzungen, Güte des Strukturgleichungsmodells, Zahlen der Qualitätssicherung, soweit die Seite „Ergebnisse“ sie berechnet hat; unter 5 Personen „< 5“), Kreuztabellen mit Signifikanzbuchstaben (`results/crosstabs`, Werkzeug `get_crosstabs`: bis zu drei Gruppenvariablen nebeneinander mit „Gesamt“, ungewichtet; Zahlen unter 5 als „< 5“) | Bearbeiten |
| `interviews:read` | Interviews, Transkripte, Auswertungen „Interviews kodieren“ | Bearbeiten |
| `interviews:write` | Transkripte zu Interviews hochladen | Bearbeiten |
| `audio:read` | Tonaufnahmen von Interviews | Bearbeiten |
| `audio:write` | Tonaufnahmen zu Interviews hochladen | Bearbeiten |
| `images` | Bilder für Bild-Elemente erzeugen; der Prompt geht an das Bildmodell der Plattform; nur zusammen mit `surveys:write` | Bearbeiten |
| `texts:ai` | „Antworten und Interviews an KI weitergeben“: über MCP den Datensatz (mit `data:read`), offene Antworten, geprüfte Transkripte und Kodierungen (mit `interviews:read`) geschwärzt lesen, mit `audio:read` auch Tonaufnahmen ungeschwärzt, und Kodierungen vorschlagen; die Daten gehen an den KI-Anbieter des Programms, oft außerhalb der EU; eigener Haken mit Bestätigung, von der Organisation abschaltbar, siehe [KI in Askurious](ai.md) | Bearbeiten |
| `links:write` | „Teilnahmelinks verwalten“: eigene Links für Personen mit Namen anlegen (auch während der Erhebung), umbenennen, in Gruppen ordnen, Soll je Person und Höchstzahl je Link setzen, Dashboards je Link und den Link „Stand für alle“ anlegen; die Links mit Adressen, Dashboard-Adressen und Zahlen (unter 5 als „< 5“) lesen. Die Namen gehen an das Programm und seinen KI-Anbieter. Links entfernen geht nur in der Oberfläche | Admin |
| `monitoring:read` | Nutzung als Zählungen (`GET /api/v1/monitoring`: 31 Tage, 168 Stunden, 96 Viertelstunden, laufende Teilnahmen, derselbe Tag vor einer Woche bis zur selben Uhrzeit; für die ganze Plattform auch die offenen Rückmeldungen je Art und die neuen der letzten 7 Tage, nur als Zahlen) und Zustand der Dienste, etwa für ein Tischdisplay, dazu die Organisationen, die die Person administriert: Admins der Plattform sehen die ganze Plattform (mit `?org=` eine Organisation), Admins einer Organisation ihre Organisation; nur in eigenen Tokens, nie über OAuth; beim Anlegen zeigt die Seite einmal einen QR-Code, mit dem sich die Android-App „Askurious Dashboard“ einrichtet | keine (Admin der Plattform oder einer Organisation) |

Tokens, die vor dem 12.12.2026 angelegt wurden, und Programme mit Anmeldung behalten alles, was sie konnten: Ein Bereich mit altem Namen zählt wie die neuen, für die er steht (`agent:read` wie `surveys:read`; `agent:edit` wie `surveys:write`; `agent:create` wie `surveys:create`; `drafts:write` wie `surveys:create`, `interviews:write` und `audio:write`; `agent:images` wie `images`; `agent:data` wie `texts:ai`). Die Liste unter Konto › Verbindungen und `GET /api/v1/me` nennen die neuen Namen.

Die KI-Agenten-Schnittstelle (MCP) nimmt dieselben Tokens mit denselben Bereichen; die Referenz unten nennt das Werkzeug beim Abruf, der dieselbe Frage beantwortet. Mit `surveys:write` ändert ein Agent Fragebögen und Interviewleitfäden im Entwurf; jede Änderung ist ein Schritt im Verlauf mit dem Namen des Tokens, und das Werkzeug `undo` nimmt den letzten Schritt zurück, solange er von diesem Token stammt, im Fragebogen wie im Leitfaden. `redo` stellt einen so zurückgenommenen Schritt wieder her, solange danach nichts geändert wurde. Schritte von Personen nimmt man im Editor bzw. auf der Leitfadenseite zurück; laufende Leitfäden ändert ein Agent nicht. Mit `surveys:create` legt `create_survey` einen Fragebogen an, mit `kind` auch eine Tagebuchstudie (`diary`), einen Interviewleitfaden (`interview_guide`) oder eine Live-Abstimmung (`live_poll`), so wie die Seite „Neu“ der jeweiligen Art. Mit `texts` legt `create_survey` einen Leitfaden zum Auswerten vorhandener Texte an, wie die Startkarte „Vorhandene Texte auswerten“; `upload_text` (`POST …/interviews/texts`, Bereich `interviews:write`, mit der Bestätigung von Rechtsgrundlage und Pseudonymisierung) lädt dann je Text ein Interview mit geprüftem Transkript, und `create_coding` legt die Auswertung an. Bei einer Live-Abstimmung fügt ein Agent Fragen und Folien hinzu und ändert, verschiebt und löscht sie (`add_item`, `update_item`, `move_item`, `delete_item`, `apply_changes`, `undo`, `redo`; die Typen nennt `list_element_types`), aber nicht, solange eine Runde läuft, also eine Frage auf dem Bildschirm steht oder ein Block läuft: dann lehnt die Schnittstelle jede Änderung ab, lesen geht weiter. Mit `apply_changes` macht ein Agent bis zu 50 Änderungen eines Fragebogens auf einmal: ganz oder gar nicht, und im Verlauf als ein Schritt, den `undo` als Ganzes zurücknimmt. Um einen Entwurf zu prüfen, füllt `generate_dummies` einen Entwurf im Hintergrund mit Dummy-Teilnahmen (wie „Dummy-Daten erzeugen“ auf der Seite Datenerhebung, mit denselben Grenzen); `dummy_progress` sagt, wie weit er ist. Mit `add_language` fügt ein Agent einem Entwurf eine Sprache hinzu (Rolle Admin, wie die Einstellungen), die er danach mit `set_translation` füllt. Ein Agent liest den Wortlaut von Instrumenten ohne allgemeine Veröffentlichungserlaubnis nicht, und kleine Zahlen von Teilnahmen in Aufschlüsselungen sieht er als „< 5“. Ein Agent ändert eine Befragung höchstens 300-mal in der Stunde, über alle Tokens zusammen. Außer den Werkzeugen bietet die Schnittstelle Ressourcen an (Handbuch und Glossar in Ihrer Sprache, die Elementtypen, Fragebogen und Codebuch einer Befragung unter `askurious://surveys/{id}/questionnaire` und `/codebook`, mit denselben Prüfungen wie die Werkzeuge) und fünf Vorlagen für Anweisungen: Fragebogen prüfen, Übersetzen, Leitfaden aus Forschungsfrage, Ergebnisse zusammenfassen, Hypothesen aus Forschungsfrage (schlägt zu Forschungsfrage und Fragebogen Hypothesen vor und trägt sie erst ein, wenn Sie zustimmen).

**Studienplan.** `get_study_plan` (`GET …/plan`) liest den Studienplan einer Befragung in der Gliederung von „study_plan“ der Befragungsdatei: Forschungsfrage, Ziele, Design, Stichprobe, Hypothesen mit ihren Variablennamen, Ausschlussregeln, Holm-Korrektur, Einstellungen der Modelle und die Abweichungen nach dem Start (ohne die Namen der Personen, die sie verursacht haben). Was Askurious daraus berechnet, steht getrennt unter `computed`: je Hypothese die Beschriftungen ihrer Variablen, das vorgeschlagene Verfahren, die nötige Fallzahl und was noch fehlt, für den ganzen Plan die größte nötige Fallzahl mit und ohne erwartete Ausschlüsse, die Befunde der Prüfung vor dem Start und der Stand der Power-Simulationen. Die Modellzeichnung gibt die Schnittstelle nicht aus. `list_preregistrations` (`GET …/preregistrations`) nennt die beim Start eingefrorenen Präregistrierungen mit Fassung, Zeit, SHA-256, ob der Zeitstempel da ist, und was sich seitdem geändert hat; die ZIP-Datei holt ein Programm mit `GET …/preregistrations/{snapshot}`, ein KI-Agent bekommt sie nur als einmaligen Link und nicht bei lizenzierten Instrumenten. `start_power_simulation` (`POST …/plan/simulation`, Rolle Bearbeiten, Bereich `surveys:write`) startet die Simulation der Power wie „Power per Simulation prüfen“ auf der Seite Studienplan, für das Strukturgleichungsmodell (`sem`) oder das Panelmodell (`panel`), auch nach dem Start, denn sie ändert den Plan nicht; höchstens 20 Starts je Person und Tag. Im Entwurf ändern `update_study_plan` (`PATCH …/plan`), `add_hypothesis` (`POST …/plan/hypotheses`), `update_hypothesis` und `delete_hypothesis` (`PATCH` und `DELETE …/plan/hypotheses/{hid}`) den Plan (Rolle Bearbeiten, Bereich `surveys:write`): nur was angegeben ist, nach denselben Regeln wie die Befragungsdatei; ein Variablenname, den der Plan nicht nennen kann, wird mit der Liste der möglichen abgelehnt. Jede Änderung ist ein Schritt, den `undo` zurücknimmt, und alle vier gehen auch in `apply_changes`. Die Zielgröße der Stichprobe ist `sample.target`. Nach dem Start ändert sich der Plan nur auf der Seite Studienplan, wo jede Änderung als Abweichung von der Präregistrierung steht. `get_hypothesis_results` (`GET …/results/hypotheses`, mit „Daten lesen“, Rolle Bearbeiten) gibt die Ergebnisse der Hypothesen so, wie die Ergebnisseite sie für den gespeicherten Datenpool testet: je Hypothese Urteil, Verfahren, n, p und Holm-korrigiertes p, Effekt, Bayes-Faktor BF10, Äquivalenztest, die verglichenen Gruppen und den Satz im APA-Stil; nach dem Start ergänzte Hypothesen sind als explorativ markiert. Gruppen unter 5 Teilnahmen stehen als „< 5“ ohne Kennwerte da. Große Befragungen rechnet der Server im Hintergrund wie bei `get_results`.

Nie über die Schnittstelle: Kontaktdaten Teilnehmender, IP-Adressen, Schlüssel und Tokens, Löschcodes, die Personen hinter Interviewlinks. **Gleichzeitig bearbeiten.** Jedes Lesen eines Entwurfs, Elements, Leitfadens, Dashboards oder einer Quote nennt dessen Version (`version`; bei `/api/v1` auch als Header `ETag`, beim Fragebogen und Leitfaden nur dort), und jede Antwort einer Änderung nennt die neue. Jedes schreibende Werkzeug, das eine Befragung nennt, nimmt die Version, auf der es aufbaut: als MCP-Angabe `if_version`, bei `/api/v1` als Header `If-Match` (oder im JSON-Objekt). Gemeint ist immer das Genaueste, das der Aufruf nennt: Dashboard, Quote, Element, sonst die Befragung. Hat es sich inzwischen geändert, etwa weil jemand im Editor gespeichert hat, ändert sich nichts: `/api/v1` antwortet 412 mit der aktuellen Version im Feld `version` und im `ETag`, MCP mit einem Fehler, der sie nennt (auch unter `_meta`, `de.askurious/version`). Dann neu lesen und entscheiden. Ohne Version wird wie bisher geändert.

**Sicher wiederholen.** Jeder schreibende Aufruf nimmt einen selbst gewählten Schlüssel für genau diese Änderung, etwa eine UUID: bei `/api/v1` den Header `Idempotency-Key`, bei MCP die Angabe `idempotency_key`. Kommt derselbe Schlüssel vom selben Token innerhalb von 24 Stunden mit denselben Angaben noch einmal, etwa weil die erste Antwort verloren ging, gibt Askurious die gespeicherte erste Antwort zurück (mit `"replayed": true`) und ändert nichts ein zweites Mal; derselbe Schlüssel mit anderen Angaben wird abgelehnt (422). Eine Ablehnung und ein Probelauf werden nicht gespeichert, ein Schlüssel einer neuen Webhook-Adresse steht nur in der ersten Antwort. Ohne Schlüssel läuft jeder Aufruf wie bisher.

**Probelauf.** Jedes schreibende Werkzeug und jeder seiner Abrufe nimmt `dry_run: true` (im JSON-Objekt, als MCP-Angabe oder als `?dry_run=true`, das auch bei `DELETE`): Dieselbe Funktion läuft mit denselben Prüfungen, danach wird alles zurückgerollt. Nichts bleibt, es entsteht kein Rückgängig-Schritt, nichts wird gestartet, und im Protokoll steht der Aufruf als „Probelauf“. Die Antwort ist die, die die Änderung gäbe, mit `"dry_run": true` und, wenn es um eine Befragung geht, unter `changes` den Stellen des Fragebogens (wie `get_survey` ihn liest), die sich änderten, je mit `path`, `before` und `after` (höchstens 200). Eine Ablehnung kommt wie sonst als 422. Keinen Probelauf haben die Werkzeuge, die selbst etwas außerhalb der Datenbank anstoßen: Dummy-Daten, Bilder erzeugen, KI-Vorschläge der Kodierhilfe und Duplizieren.

Feldphase starten oder beenden, Löschen, Einwilligung und Beteiligte gehen nur in der Oberfläche.

## 3. Anmeldung, Grenzen, Fehler

Das Token steht im Header `Authorization: Bearer askpt_…`. Ein Token in der Adresse wird abgewiesen (400), ebenso ein Abruf aus einer Webseite einer anderen Adresse (403). Die Schnittstelle liest keine Cookies.

Je Token und je Person ist die Zahl der Abrufe pro Stunde begrenzt (standardmäßig 1000 je Token und 3000 je Person). Wird sie überschritten, antwortet die Schnittstelle mit 429 und nennt im Header `Retry-After` die Sekunden bis zum nächsten Versuch.

Fehler kommen als Problem Details nach RFC 9457 (`application/problem+json`) mit `status`, `title` und `detail` in der Sprache Ihres Kontos: 400 ungültige Angabe, 401 kein gültiges Token, 403 Bereich oder Rolle fehlt, 404 nicht da oder außerhalb dessen, was das Token erreicht, 429 zu viele Abrufe.

## 4. Seitenweise Listen und große Abrufe

Listen kommen seitenweise: `{"items": [...], "next": "…"}`. Den Wert von `next` geben Sie als `cursor` an die nächste Anfrage; ist er `null`, ist die Liste zu Ende. `limit` wählt 1 bis 200 Einträge je Seite (Standard 50).

Den Datensatz einer großen Befragung berechnet der Server als Auftrag. Mit dem Header `Prefer: respond-async` antwortet er sofort mit 202 und einer Adresse im Header `Location`, die Sie wieder abrufen, bis die Datei da ist; ohne den Header wartet die Anfrage eine Weile. Die Ergebnisse je Frage (`results/summary`, das Werkzeug `get_results`) einer großen Befragung rechnet der Server im Hintergrund: Bis sie fertig sind, sagt die Antwort `computed: false`, wie weit der Auftrag ist (`job`: `waiting`, `running` oder `failed`) und nach wie vielen Sekunden Sie wieder fragen (`retry_after`).

## 5. Schreiben

Mit den schreibenden Bereichen legt ein Programm Entwürfe an und ergänzt sie, über dieselben Wege wie die Knöpfe (`surveys:create` zum Einlesen, `surveys:write` für Übersetzungen, `interviews:write` für Transkripte, `audio:write` für Tonaufnahmen): `POST /api/v1/surveys` liest eine Befragungsdatei (JSON, wie „Als Datei exportieren“ sie schreibt) oder eine ZIP-Datei mit Befragungsdateien als neue Entwürfe ein, auch Interviewleitfäden und Fragebögen aus LimeSurvey (.lss), Qualtrics (.qsf) und SoSci Survey (XML, Content-Type `application/xml`), die wie beim Hochladen übersetzt werden (was angepasst wurde, steht in `notes`); der Titel darf keiner anderen Ihrer Befragungen gehören (sonst einen eigenen mit `?title=` angeben). `GET` und `PUT /api/v1/surveys/{survey_id}/translations/{lang}` lesen und schreiben die Texte einer Übersetzung, geschrieben wird nur in Entwürfe. Mit `?format=xlsx` oder `?format=xliff` liefert `GET` dieselbe Datei wie „Exportieren“ im Reiter Übersetzung (Rolle Bearbeiten, `scope=all` für alle Texte); dieselbe Datei nimmt `PUT` mit ihrem Content-Type wie „Einlesen“ zurück und nennt je Zeile, was geschieht; mit `?dry_run=1` speichert es nichts, das geht auch bei laufenden Befragungen. Zu einem Interview lädt `POST …/interviews/{rid}/transcript` ein Transkript hoch (Formularfeld `file`) und `POST …/interviews/{rid}/audio` eine Tonaufnahme in Stücken von höchstens 4 MB; dabei bestätigt `consent=all`, dass alle Sprechenden der Aufnahme und ihrer Übertragung zugestimmt haben.

Alles, was ein KI-Agent über MCP an einem Entwurf ändert, kann ein Programm ebenso über `/api/v1` (Abschnitt „Befragungen“ der Referenz): `POST /api/v1/drafts` legt einen leeren Entwurf an (`kind`: `survey`, `diary`, `interview_guide`, `live_poll`), und unter `/api/v1/surveys/{survey_id}` liegen Blöcke (`/blocks`), Elemente (`/blocks/{block_id}/items`, `/items/{item_id}`), Konstrukte, der Ablauf (`/flow`), Titel und Beschreibung (`PATCH`), Sprachen, Bildstil, Bilder, Leitfadenthemen und -fragen (`/guide/…`), mehrere Änderungen auf einmal (`/changes`), Rückgängig und Wiederholen (`/undo`, `/redo`) und Dummy-Daten (`/dummies`). Jeder dieser Abrufe nimmt ein JSON-Objekt mit den Angaben des gleichnamigen MCP-Werkzeugs (außer denen im Pfad) und führt dieselbe Funktion mit denselben Prüfungen aus: Bereich, Liste der Befragungen, Rolle, nur Entwürfe, dieselben Grenzen; eine Ablehnung kommt als 422 mit dem Grund. Nur die Regel, dass der Wortlaut lizenzierter Instrumente nicht weitergegeben wird, gilt allein für MCP, weil er dort an ein KI-Modell geht. Umgekehrt ist jeder Abruf von `/api/v1` auch ein MCP-Werkzeug (die Referenz nennt es), mit denselben Prüfungen; eine Datei kommt dort als eingebettete Ressource, ein Upload als `content_base64`. Ist eine Datei für eine Antwort zu groß (über 8 MB), nennt das Werkzeug statt der Ressource unter `download` einen Link: Er gilt einmal und 15 Minuten lang, nur mit demselben Token im Header „Authorization: Bearer …“ (`GET /mcp/files/…`), und liefert genau die Datei, die das Werkzeug gegeben hätte, also Angaben über Personen ebenso geschwärzt; danach ist sie gelöscht, das Abholen steht im Protokoll. Die Leseangaben des Editors (`GET …/items/{item_id}`, `…/element-types`, `/constructs`) und die Kodierhilfe (`…/coding/…`, Bereich `texts:ai`) gibt es ebenso als Abrufe. Angaben über Personen (Datensatz in jedem Format, Ergebnistabellen, Transkripte, Tonaufnahmen, Kodierungen, Kategoriensystem) geben die Werkzeuge nur mit dem Haken „Antworten und Interviews an KI weitergeben“ (`texts:ai`) weiter, denn über MCP gehen sie an ein KI-Modell. Dann nur echte Teilnahmen, statt Teilnahmenummern Platzhalter (`P1`, `P2` …), Paradaten, IP-Angaben, Zeitpunkte, URL-Parameter, Standort, Postleitzahl, persönlicher Code und Sprachaufnahmen leer, Texte geschwärzt (E-Mail-Adressen, Telefonnummern, Webadressen, bei Interviews auch die Namensliste des Teams). Der Datensatz geht nur, wenn unter „Kategorisieren“ für den Empfänger „KI-Agent über MCP mit dem Datensatz“ bestätigt ist, dass die Teilnehmenden informiert sind; Transkripte, Tonaufnahmen und Kodierungen nur, wenn eine Auswertung KI-Vorschläge erlaubt, Transkripte nur geprüfte. Eine Tonaufnahme lässt sich nicht schwärzen: Sie geht so, wie sie ist. Ein großer Datensatz, der auch über `/api/v1` als Auftrag läuft (ab 5000 Teilnahmen oder bei hohem Rechenaufwand), läuft über MCP ebenso als Auftrag, mit denselben Prüfungen und derselben Schwärzung im Auftrag selbst: Das Werkzeug antwortet `{"job": "running", "retry_after": …}`, und derselbe Aufruf mit denselben Angaben gibt, sobald die Datei fertig ist, den einmaligen Link unter `download`. Die fertige Datei wartet darauf höchstens eine Stunde.

Feldphase starten oder beenden, Löschen, die Einwilligung und die Beteiligten bleiben auch mit diesen Bereichen in der Oberfläche.

## 6. Webhooks

Ein Webhook meldet einem Programm, dass in einer Befragung etwas geschehen ist, damit es nicht ständig nachfragen muss. Die Admins einer Befragung legen ihn unter „Export › Webhooks“ an: die Adresse des Programms (nur https) und die Ereignisse `response.completed` (Teilnahme abgeschlossen), `survey.closed` (Datenerhebung beendet, auch wenn Stichprobe oder Quoten erfüllt sind) `transcript.done` (Transkript fertig), `quota.full` (eine Teilquote hat ihr Soll erreicht), `comment.new` (neuer Kommentar in der Vorschau) und `report.ready` (ein als Auftrag berechneter Ergebnisbericht ist fertig). Askurious schickt dann einen POST mit `{"event", "survey_id", "occurred_at", "delivery"}`, nie Antworten; die Daten holt das Programm danach mit seinem Token. Mehrere Ereignisse kurz hintereinander kommen als eine Meldung.

Jede Meldung ist signiert: Der Header `Askurious-Signature: t=<Zeit>,v1=<Prüfwert>` enthält HMAC-SHA256 über `<Zeit>.<Rumpf>` mit dem Schlüssel, der beim Anlegen einmal angezeigt wird. Prüfen Sie den Prüfwert und verwerfen Sie Meldungen mit einer Zeit, die mehr als fünf Minuten abweicht. Antwortet die Adresse nicht mit 2xx, versucht Askurious es bis zu fünfmal mit wachsendem Abstand. Adressen im eigenen Netz des Servers sind nicht erlaubt.

## 7. Programme mit Anmeldung (OAuth)

Ein Programm, das die Admins der Plattform registriert haben, kann Personen zur Anmeldung hierher schicken (OAuth 2.1, Authorization Code mit PKCE S256, ohne Geheimnis des Programms). Die Person sieht, welches Programm mit welchen Bereichen zugreifen möchte, nimmt Bereiche weg, die es nicht bekommen soll, wählt die Befragungen und stimmt zu; das Programm bekommt dann ein Token in ihrem Namen, das unter „Konto › Verbindungen“ mit dem Namen des Programms steht und sich dort widerrufen lässt. Die Adressen stehen in `/.well-known/oauth-authorization-server`: `/oauth/authorize` und `/oauth/token`. Ein Token für eine Organisation ohne Person gibt es nicht, ebenso keine Refresh-Tokens.

KI-Agenten (MCP-Clients) melden sich ebenso an. Ohne Registrierung geht das, wenn das Programm als Kennung die https-Adresse eines Metadaten-Dokuments über sich nennt (`client_id`, mit `client_name` und `redirect_uris`) und dieses Dokument auf einer Domain liegt, die die Admins der Plattform unter Administration › Programme zugelassen haben. Alle Bereiche außer `monitoring:read` lassen sich ebenso erfragen, auch mit ihren alten Namen; `texts:ai` (Antworten und Interviews an KI weitergeben) nur, solange Ihre Organisation ihn nicht abgeschaltet hat, und nur, wenn das Programm ihn ausdrücklich nennt. Nennt das Programm mit `resource` die Schnittstelle (`…/mcp` oder `…/api/v1`), gilt das Token nur dort. Wie sich `/mcp` und `/api/v1` beschreiben, steht in `/.well-known/oauth-protected-resource/mcp` und `…/api/v1`; die Antwort 401 von `/mcp` nennt diese Adresse und mit `scope` die Bereiche ihrer Werkzeuge ohne den zum Kodieren von Antworttexten. Die Seite der Zustimmung sagt, dass Abgerufenes an den Anbieter des Programms geht, bei einem KI-Agenten auch an dessen KI-Anbieter.

## 8. Versionen

Die Adresse nennt die Version (`/api/v1`). In Version 1 kommt nur hinzu: neue Abrufe, neue Angaben mit Standardwert, neue Felder in Antworten. Fällt etwas weg, kündigen die Header `Deprecation` und `Sunset` das mindestens sechs Monate vorher an.

Agenten-Tokens von früher (`askat_…`) nimmt die Agenten-Schnittstelle nicht mehr an; die Lese-Tokens einer Befragung von früher gibt es nicht mehr. Neue Tokens sind immer Programmzugänge.

## 9. Beispiele

R, mit dem Paket httr2:

```
library(httr2)
base <- "https://askurious.de/api/v1"
token <- Sys.getenv("ASKURIOUS_TOKEN")
surveys <- request(paste0(base, "/surveys")) |>
  req_auth_bearer_token(token) |>
  req_perform() |>
  resp_body_json()
id <- surveys$items[[1]]$id
file <- tempfile(fileext = ".rds")
request(paste0(base, "/surveys/", id, "/data.rds")) |>
  req_auth_bearer_token(token) |>
  req_perform(path = file)
data <- readRDS(file)
```

Python, mit dem Paket requests:

```
import os, requests

base = "https://askurious.de/api/v1"
s = requests.Session()
s.headers["Authorization"] = "Bearer " + os.environ["ASKURIOUS_TOKEN"]
rows, cursor = [], None
while True:
    r = s.get(f"{base}/surveys/12/data", params={"cursor": cursor} if cursor else {}, timeout=300)
    r.raise_for_status()
    page = r.json()
    rows += page["items"]
    cursor = page["next"]
    if not cursor:
        break
```

Ersetzen Sie die Adresse durch die Ihrer Plattform und 12 durch die Nummer Ihrer Befragung (sie steht in der Adresse der Befragung und in `/api/v1/surveys`).

**KI-Agent anbinden.** Die Agenten-Schnittstelle hat die Adresse `https://askurious.de/mcp` (MCP über Streamable HTTP). In einem MCP-Client, der Server mit Adresse und Headern einträgt, steht das Token aus Konto › Verbindungen als Bearer:

```
{
  "mcpServers": {
    "askurious": {
      "type": "http",
      "url": "https://askurious.de/mcp",
      "headers": { "Authorization": "Bearer askpt_…" }
    }
  }
}
```

Wie die Felder heißen (`mcpServers`, `type`), hängt vom Client ab; Adresse und Header bleiben dieselben. Ohne Token geht es per Anmeldung (OAuth, siehe [Abschnitt 7](#7-programme-mit-anmeldung-oauth)), wenn die Admins der Plattform das Programm zugelassen haben: Dann steht nur die Adresse in der Konfiguration, der Client öffnet die Anmeldung, und Sie wählen Bereiche und Befragungen. Das Token gehört weder in die Adresse noch in Dateien, die andere sehen.

**Nur einen Teil der Werkzeuge laden.** Ein Client, der nicht alle Werkzeuge braucht, nennt die Gruppen in der Adresse, zum Beispiel `https://askurious.de/mcp?tools=read,design`. Dann bietet die Schnittstelle nur deren Werkzeuge an, dazu die Ressourcen, die zu ihnen gehören, und die Vorlagen, deren Werkzeuge alle darin liegen; ein Werkzeug außerhalb wird abgelehnt. Ohne `tools` gibt es wie bisher alle Werkzeuge, die die Bereiche des Tokens erlauben. Die Gruppen engen nur ein, sie geben kein Recht dazu:

| Gruppe | Werkzeuge |
|---|---|
| `read` (auch `lesen`) | Befragungen, Fragebogen, Codebuch, Stand der Datenerhebung, Prüfung, Übersetzung lesen, Ergebnisse, Modellergebnisse, Teilnahmelink und QR-Code, Metadaten (DDI, CDIF), Angaben zum Token, Beschreibung der Schnittstelle, Monitoring (Admins), Stichprobengröße und Power planen, Marktsimulator (mit „Daten lesen“), Studienplan und Präregistrierungen, Ergebnisse der Hypothesen (mit „Daten lesen“), Ergebnisbericht als PDF (`GET …/results/report.pdf`, mit „Daten lesen“; über MCP als Werkzeug `get_results_report` der Gruppe `daten`) |
| `design` (auch `entwerfen`) | Fragebogen und Ablauf im Entwurf bearbeiten, Bausteine und Konstrukte, Übersetzung schreiben, Bildstil und Bilder, `apply_changes`, `undo`, `redo`, neuer Entwurf, Befragungsdatei einlesen, Befragung duplizieren, Kommentare der Vorschau lesen und erledigen, Quoten lesen und im Entwurf anlegen, ändern, löschen, Webhooks auflisten, anlegen und entfernen (Admins der Befragung), Dashboards auflisten, anlegen, ändern und löschen (öffentliche Links legt nur ein Mensch auf der Seite an), Power-Simulation des Studienplans starten, Studienplan und Hypothesen im Entwurf ändern |
| `guide` (auch `leitfaden`) | Interviewleitfaden lesen und im Entwurf bearbeiten |
| `test` (auch `testen`) | Dummy-Teilnahmen erzeugen und ihren Fortschritt sehen |
| `data` (auch `daten`) | Kodierhilfe: offene Antworten und Transkripte; Datensatz in jedem Format und Ergebnistabellen, geschwärzt (eigener Bereich) |
| `interviews` (auch `gespraeche`) | Interviews und Teile ihrer Tonaufnahmen auflisten, Auswertungen auflisten, Transkripte und Tonaufnahmen hochladen; mit dem Haken „Antworten und Interviews an KI weitergeben“ Transkripte, Kodierungen und Kategoriensystem geschwärzt, Tonaufnahmen ungeschwärzt lesen |
| `links` (auch `teilnahmelinks`) | Eigene Links für Personen, ihre Gruppen, Soll, Höchstzahl und Dashboards (Bereich „Teilnahmelinks verwalten“, Admins der Befragung) |

Ein Agent, der Entwürfe bearbeitet, braucht meist `read,design`; `undo` und `redo` gehören zu `design`, auch für Leitfäden. Ein unbekannter Gruppenname wird mit der Liste der Gruppen abgelehnt. Das Token und die Anmeldung gelten für `…/mcp` mit jeder Auswahl.

## 10. Referenz

Jeder Abruf mit seinem Bereich und seinen Angaben; `{survey_id}` ist die Nummer der Befragung oder des Leitfadens.

{api:reference}
