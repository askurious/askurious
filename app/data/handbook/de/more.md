# Weitere Seiten

Seiten außerhalb einer Befragung: Konstrukte, Gruppen, Designs, Stichprobengröße, Konto, Elementtypen und die Funktionssuche, dazu die Lernhilfen.

## 20. Seiten außerhalb einer Befragung

### Konstrukte

![Konstrukte: validierte Skalen und Standardfragen mit Filtern nach Art, Quelle und Thema](img/constructs.jpg)

Der Bestand an validierten Skalen und Standardfragen (z. B. BFI-10, Technikakzeptanz), durchsuchbar nach Name, Autorinnen und Autoren, Jahr und Wortlaut, mit Filtern nach Art, Quelle (z. B. GESIS ZIS, APA PsycTests) und Fach.
Mit Stern markierte Konstrukte erscheinen in der Seitenleiste des Editors.
„In Befragung einfügen“ an jeder Karte führt zur Wahl des Entwurfs und des Blocks. Kurz- und Langfassungen desselben Instruments sind verknüpft: Die Karte nennt die weiteren Fassungen, die Seite des Konstrukts vergleicht sie unter „Fassungen“ (Admins legen die Familie unter Administration › Konstrukte fest).
Forschende können neue Konstrukte vorschlagen.

**Katalog (Administration › Konstrukte).**
Die Konstrukte kommen aus dem offenen Katalog [askurious-constructs](https://github.com/askurious/askurious-constructs). Jede Nacht holt die Installation das neueste signierte Release und legt es unter Administration › Konstrukte › Katalog zur Freigabe vor („wartet auf Freigabe“); die Admins der Plattform sehen die Änderungen an und übernehmen es. Dann kommen neue Konstrukte hinzu, korrigierte bekommen ihre neue Fassung, zurückgezogene lassen sich nicht mehr einfügen, bleiben aber in den Befragungen, die sie nutzen. Befragungen behalten immer die Fassung, die sie haben.
Der Abschnitt „Katalog“ zeigt Stand, Quelle, letzten Abgleich und die Änderungsliste. „Jetzt abgleichen“ holt das neueste Release und zeigt zuerst, was sich ändert; „Manifest-Datei hochladen“ nimmt für Installationen ohne Netz Manifest und Signatur eines Releases. „Rückgängig auf …“ stellt den Stand davor wieder her und legt ihn fest, bis „Pin lösen“ den Abgleich wieder freigibt.
Lizenzierte Skalen (z. B. GESIS/ZIS) haben im Katalog nur Struktur und einen Hash ihres Wortlauts; die Installation nutzt ihren eigenen Wortlaut nur, wenn er zu diesem Hash passt.
Konstrukte des Katalogs ändert man im Katalog, nicht auf der Installation. Wurde eines hier doch geändert, steht es unter „Hier geändert“: Ein Abgleich überschreibt es nicht; „Als eigenes Konstrukt behalten“ legt die Änderung als Kopie unter einem eigenen Key ab, „Katalogfassung übernehmen“ verwirft sie. Familien (Kurz- und Langfassungen) kommen ebenfalls aus dem Katalog; eine hier gesetzte Familie geht vor, und „Familien als Datei für den Katalog“ liefert sie für einen Pull Request.

**Eigene Konstrukte der Organisation (Verwaltung › Konstrukte).**
Admins einer Organisation legen über „Konstrukt anlegen“ Konstrukte an, die nur die Mitglieder der Organisation in „Konstrukte“ und im Fragebogen-Editor finden, mit dem Namen der Organisation am Eintrag. Grundlage ist ein verknüpftes Element; der Dialog fragt Beschreibung, Quelle, Auswertung, Lizenz des Wortlauts und die Bestätigung der Nutzungsrechte ab. Mitglieder schlagen auf der Seite eines eigenen verknüpften Elements „Der Organisation vorschlagen“ vor; die Admins übernehmen oder lehnen ab. Solche Konstrukte gehen nicht in die gemeinsame Auswertung der Plattform. „Bearbeiten“ ändert Name, Texte, Quelle, Lizenz und die englischen Angaben (die Fragen selbst bleiben die des verknüpften Elements); „Entfernen“ (oder „Ausblenden“, wenn Befragungen es nutzen) nimmt es aus „Konstrukte“, Befragungen behalten es, und „Wieder zeigen“ unter „Ausgeblendet“ macht das rückgängig.
„Als Datei für Pull Request“ liefert ein ZIP mit der construct.yaml für das Konstrukt-Repository askurious-constructs (bei offener Lizenz mit dem Wortlaut), damit alle Installationen es bekommen können; dasselbe gibt es bei angenommenen Einreichungen unter Administration › Konstrukte.

**Warum.**
Validierte Instrumente wiederzuverwenden ist bessere Wissenschaft, als neue Fragen zu schreiben, und jede Befragung, die ein Konstrukt nutzt, trägt zu seiner gemeinsamen Reliabilität über Studien hinweg bei.
Die gemeinsamen Daten sind je Studie und Person pseudonym, und die Nutzungsbedingungen nennen diese Verwendung.

### Gruppen

![Gruppen: Befragungen und Designs mit einem Team teilen](img/groups.jpg)

Eine Gruppe ist eine Liste von Menschen, mit denen man regelmäßig arbeitet (ein Lehrstuhl, ein Projekt).
Sie teilt Befragungen und Designs auf einmal statt Person für Person.
Eine Gruppe besitzt nichts: Wer geht, verliert nur, was über die Gruppe geteilt war (Entscheidung vom 2026-10-01).

„Neue Gruppe …“ öffnet überall denselben Dialog: unter Gruppen, unter Verwaltung > Gruppen und unter Administration > Gruppen. Name und Beschreibung trägt jede Person ein; wer die Gruppe anlegt, leitet sie. Admins der Organisation sehen im selben Dialog zusätzlich, wer die Gruppe leitet (dann werden sie selbst nicht Mitglied), ob alle, die dazukommen, „Anlegen“ bekommen, und ob die Gruppe eine Lehrveranstaltung ist (Nutzertyp und Ende für neue Konten). Die Gruppe gehört zur Organisation der Seite, unter Gruppen zur eigenen Stammorganisation.

Die Leitung nimmt unter „Person hinzufügen“ Mitglieder auf: vorhandene Konten über die Suche, Personen ohne Konto mit „Per E-Mail einladen …“ (wenn die Plattform E-Mails verschickt), mit denselben Regeln wie bei den Beteiligten einer Befragung: Link 14 Tage und einmal gültig, Passwort oder ORCID gleichwertig, und wer nicht einladen darf, sieht den Grund. Wer von einer anderen Person in eine Gruppe aufgenommen oder an einer Befragung beteiligt wird, sieht auf der nächsten Seite einmal einen kurzen Hinweis mit Name, Rolle und Link; wer selbst über einen Beitrittslink oder eine Einladung beitritt, nicht.

**Plätze der Organisation (Verwaltung › Personen).**
Jedes Konto, dessen Heimat die Organisation ist, belegt einen Platz.
Oben auf der Seite steht, wie viele Plätze die Organisation hat und wie viele frei sind; Einladungen per Link gehen nur, solange Plätze frei sind.
„Mehr Plätze beantragen …“ fragt eine kurze Begründung ab und schickt den Antrag an die Admins der Plattform, auf Wunsch auch per Slack.
Site-Admins sehen offene Anträge unter Administration › Organisationen und auf der Seite der Organisation unter „Plätze“; dort nehmen sie den Antrag mit einer neuen Zahl an (vorgeschlagen ist das Doppelte, -1 heißt unbegrenzt) oder lehnen ihn ab.
Die Entscheidung steht danach 30 Tage lang bei den Plätzen.

### Designs

![Designs der Plattform, eigene Designs und geteilte Designs](img/designs.jpg)

Gespeicherte Erscheinungsbilder für die Seiten der Teilnehmenden: Designs der Plattform (mit eigenen Farben und Schriften, auch dunkle), eigene Designs und mit der Person geteilte.
Eine Befragung bekommt immer ihre eigene Kopie, sodass eine spätere Änderung an einem Design keine laufende Befragung verändert.

### Stichprobengröße

![Der Rechner für die Stichprobengröße](img/sample-size.jpg)

Zu finden im Menü „Hilfe und Werkzeuge“ der Kopfzeile, aus dem Studienplan und vom Start einer Befragung. Ein Rechner für die grobe Planung: was verglichen wird (zwei Gruppen, Korrelation, Anteile, …), Effektgröße, α, Power, Verhältnis der Gruppen, ein- oder zweiseitig, erwartete Ausschlüsse.
Er beantwortet „Wie viele Teilnehmende brauche ich?“ und kann das Ergebnis als Stichprobenziel einer Befragung übernehmen.

### Konto

![Konto, Seite „Profil und Anmeldung“: Angaben aus ORCID, Anmeldung, Sitzungen](img/account.jpg)

Das Konto hat vier Seiten, alle im Menü am Namen unter der Überschrift **Konto**; über dem Titel jeder dieser Seiten steht klein „Konto“. **Profil und Anmeldung**: Angaben, Zugang, Anmeldung und Sicherheit (Passwort, zweiter Faktor, Sitzungen), experimentelle Funktionen; „Konto löschen“ steht zuletzt. **Verbindungen**: alles, wofür ein Schlüssel oder Token hinterlegt ist: die Programmzugänge (Tokens für Skripte, Programme und KI-Agenten, angelegt über den Knopf „Token anlegen“ in einem Dialog mit Name, Laufzeit, Bereichen und Befragungen; siehe [Programmzugänge](api.md)), Zenodo, Coscine, der eigene KI-Zugang und die KI-Agenten-Schnittstelle. **Anzeige und Sprache**: hell oder dunkel, Stil, Textgröße und Sprache der Oberfläche, E-Mails, Lernhilfen. **KI-Nutzung**: ob generative KI genutzt wird, die eigenen KI-Aufrufe und die Modelle der Plattform. Designs und Gruppen stehen im Menü darüber, unter „Meine Sammlungen“: Designs gelten für Befragungen, die Anzeige nur für den eigenen Bildschirm.
Jedes Konto kennt zwei Anmeldearten, auf denen es steht: ORCID sowie E-Mail-Adresse und Passwort. Je nachdem, wie man dazugekommen ist, ist zuerst die eine oder die andere aktiv; unter **Anmeldung** lässt sich die zweite ergänzen. Mit ORCID verbunden kommen Name und Einrichtung aus dem öffentlichen ORCID-Eintrag; die iD lässt sich wieder trennen, solange E-Mail-Adresse und Passwort hinterlegt sind, und E-Mail-Adresse und Passwort lassen sich entfernen, solange ORCID verbunden ist. Befragungen, Gruppen und Freigaben hängen am Konto, nicht an der Anmeldeart, und bleiben dabei. Wer per ORCID iD hinzugefügt wird, bevor er sich je angemeldet hat, steht bis zur ersten Anmeldung als „noch nicht angemeldet“ in den Listen. Wer mit ORCID verbunden ist und sein Passwort vergessen hat, meldet sich neu mit ORCID an und setzt unter „Passwort vergessen?“ ein neues, ohne das alte. Ein zweiter Faktor lässt sich ebenfalls einschalten.
Dazu kommt als dritter Weg der **Passkey**: Anmelden mit Fingerabdruck, Gesichtserkennung, Geräte-PIN oder Sicherheitsschlüssel, ohne Passwort. Unter **Anmeldung** öffnet „Passkey hinzufügen …“ einen Dialog mit einem Namen für den Passkey und dem aktuellen Passwort (mit eingerichtetem zweiten Faktor auch einem Code; ohne Passwort genügt eine frische Anmeldung); danach fragt der Browser nach Fingerabdruck, Gesicht, PIN oder Schlüssel. Die Liste zeigt je Passkey Name, Datum des Anlegens, letzte Verwendung und ob er synchronisiert ist oder nur auf einem Gerät liegt, mit „Umbenennen …“ und „Entfernen“; ein Konto hat höchstens zehn. Ein Passkey ist immer ein Zusatz: ORCID oder E-Mail-Adresse und Passwort bleiben, und ein neues Passwort oder „Alle anderen Sitzungen beenden“ lassen die Passkeys bestehen. Auf der Anmeldeseite steht dafür der Kasten „Mit Passkey“; die Anmeldung beginnt erst mit dem Knopf „Mit Passkey anmelden“. Sie zählt wie Passwort mit Code, auch für Admins der Plattform, die danach keinen Code aus der Authenticator-App brauchen. Geht ein Gerät verloren, entfernt man seinen Passkey hier; Admins der Plattform können auf der Seite eines Kontos alle Passkeys der Person entfernen.
Wer einen Passkey hat, kann mit ihm auch bestätigen: Wo eine Seite das aktuelle Passwort, einen Code aus der Authenticator-App oder eine frische Anmeldung verlangt (Konto löschen, ORCID verbinden oder trennen, E-Mail-Adresse und Passwort entfernen, einen weiteren Passkey hinzufügen, der Code vor der Administration, Aktionen der Admins), steht zusätzlich der Knopf „Mit Passkey bestätigen“. In einem Formular ersetzt die Bestätigung das Passwortfeld, die Aktion selbst löst danach ihr eigener Knopf aus; verlangt eine Aktion eine frische Anmeldung, führt eine Seite „Bestätigen“ mit dem Passkey oder einer neuen Anmeldung zurück zur Aktion. Admins der Plattform, die nach einer Anmeldung mit ORCID vor der Administration nach dem Code gefragt werden, kommen mit dem Passkey durch, auch ohne eingerichtete Authenticator-App. Ein Passwort setzen oder ändern lässt sich mit einem Passkey nicht: Dafür bleibt das aktuelle Passwort oder eine frische Anmeldung mit ORCID nötig.
Nach der ersten Anmeldung, ob mit ORCID, über einen Einladungslink oder über den Link eines Admins, führt ein **Einrichtungsassistent** einmal durch vier Schritte: Angaben und Sprache, zweite Anmeldeart, eigener KI-Zugang (wie unter Verbindungen) und Lernhilfen. Jeder Schritt lässt sich überspringen, „Einrichtung beenden“ beendet ihn ganz; alles steht danach auch auf den Seiten des Kontos.

Was Admins einer Organisation und der Plattform an Konten anderer Personen tun, steht unter [Verwaltung](#verwaltung) und [Administration](#administration).

### Elementtypen

![Alle Elementtypen mit dem, was jeder kann, filterbar nach Design](img/itemtypes.jpg)

Ein Verzeichnis aller 38 Elementtypen, filterbar nach Studiendesign (Querschnittsbefragung, Framing-Experiment, Vignettenstudie, Wahlexperiment, Echtzeit-Delphi, …), jeder mit dem, was er kann, und wie viele der eigenen Befragungen ihn verwenden.

### Funktionssuche

Der Knopf **Suchen** in der Kopfzeile öffnet die Funktionssuche; schneller geht es mit **Strg K** (auf dem Mac **⌘ K**), auch aus einem Eingabefeld heraus, oder mit **/**, wenn gerade kein Feld den Cursor hat. Gefunden wird, was man in Askurious tun kann:

- **Seiten** wie Meine Befragungen, Konstrukte, Designs oder Profil und Anmeldung; Administration und Organisationsverwaltung nur für die, die sie öffnen dürfen, experimentelle Funktionen nur für die, bei denen sie freigeschaltet sind.
- In einer offenen Befragung ihre **Reiter**, die **Blöcke** der Einstellungen (zum Beispiel „Logo“ findet das Erscheinungsbild) und **Elemente**: einzelne Bedienelemente wie „Teilnahmelink kopieren“ und, wer bearbeiten darf, die Elementtypen des Fragebogens.
- Dazu die eigenen **Befragungen** (eigene, geteilte und über Gruppen zugängliche, wie unter „Meine Befragungen“), die **Konstrukte**, die die Seite Konstrukte zeigt (nach Name, Kurzform, Variablenname, Autorinnen und Autoren, Jahr und dem Wortlaut ihrer Items; ein Treffer im Wortlaut nennt das Item in der zweiten Zeile), und in einer offenen Befragung ihre **Fragen** mit Fragetext und Variablenname.

Groß- und Kleinschreibung spielen keine Rolle, „ae“ findet „ä“, ein Tippfehler ab fünf Buchstaben wird verziehen, und die englischen Namen finden die Funktion ebenfalls. Je Gruppe stehen drei Treffer, „weitere zeigen“ klappt den Rest auf. Mit ↑ ↓ wählen, mit Enter öffnen, mit Strg + Enter in einem neuen Tab; Esc schließt. Ein Block der Einstellungen öffnet sich aufgeklappt, ein Element wird kurz umrandet.

Ohne Eingabe zeigt die Suche, was in der eigenen Organisation am häufigsten gewählt wird. Gezählt wird dafür nur, welche Funktion gewählt wurde, je Organisation, ohne Person und ohne Zeitpunkt; Befragungen, Konstrukte und Fragen werden nie gezählt.

### Verwaltung

Die Verwaltung einer Organisation erreichen deren Admins im Menü am Namen unter „Organisationsverwaltung“, mit einem Eintrag je Organisation. Ihre Reiter: Befragungen und Konstrukte, Personen, Gruppen und Nutzertypen, Design.

Admins einer Organisation finden unter Verwaltung > Personen auf der Seite eines Kontos „Konto löschen …“: Das Konto wird sofort gesperrt und nach 30 Tagen gelöscht, bis dahin lässt es sich zurücknehmen. Befragungen und Designs, die nur dieser Person gehören, gehen an eine Person der Organisation oder werden mitgelöscht (eine Voreinstellung für alle, jede Zeile änderbar). Gehört die Person auch zu einer anderen Organisation, wird sie stattdessen in der Liste mit × entfernt.
Wer schon ein Konto hat, wird unter Verwaltung > Personen mit „Person hinzufügen“ nicht sofort Mitglied: Der Admin sieht einmalig einen Einladungslink (14 Tage gültig, nur für dieses Konto) und gibt ihn der Person; sie tritt angemeldet mit „Beitreten“ selbst bei, ein Gast bekommt die Organisation dabei als Heimat. Unter der Liste stehen die offenen Einladungen: freigegebene ORCID iDs ohne Konto, vor der ersten Anmeldung eingetragene iDs (als Admin oder in einer Gruppe) und noch gültige Einmal-Links von Konten ohne ORCID, je mit Datum, wer eingeladen hat, und Ende; der rote Papierkorb zieht eine Einladung zurück (ein Konto ohne ORCID bleibt, nur sein Link endet). Konten mit Rollen außerhalb der Organisation (Admin oder Mitglied einer anderen Organisation, in deren Gruppen oder Befragungen) verwaltet ein Admin der Plattform; Admins der Organisation können sie weder sperren, ändern, löschen noch per Einmal-Link übernehmen, aber mit × aus der Organisation entfernen. Ist kein E-Mail-Versand eingerichtet, stehen Anfragen „Passwort vergessen?“ von Konten, die die Admins der Organisation verwalten, über der Liste unter „Passwort vergessen“ (die Zahl am Reiter „Personen“ nennt sie, in der Liste trägt die Person die Marke „Passwort vergessen“): „Einmal-Link erzeugen“ beantwortet die Anfrage: Der Link erscheint einmal. Hat das Konto schon ein Passwort, gibt es den Link nur zu dieser Anfrage der Person; die Erzeugung wird protokolliert, und die Person liest beim nächsten Anmelden, wer von welcher Organisation den Link erzeugt hat. „Erledigt“ schließt die Anfrage ohne Link. Mit E-Mail-Versand geht der Einmal-Link nur per E-Mail an die Adresse des Kontos und wird nie angezeigt. Die Admins der Plattform sehen alle Anfragen unter Administration › Personen. Ebenso macht die Leitung eines Kurses Einmal-Links nur für Kurskonten ohne Rollen außerhalb des Kurses. Ändern Admins der Organisation unter Verwaltung > Nutzertypen einen Typ, gilt das nur für Konten, die sie verwalten: „Auf die Konten übertragen“ lässt Admins der Organisation, Konten mit Heimat anderswo und Konten mit Rollen außerhalb aus, und solche Konten löscht die Plattform nach dem Ende nicht von selbst (sie stehen als „Löschung fällig“ bei den Admins der Plattform); die Seite des Typs nennt ihre Zahl.
Admins der Organisation ernennen unter Verwaltung > Personen weitere Admins: Der Stern in der Zeile einer Person der Organisation macht sie nach einer Rückfrage zum Admin, derselbe Knopf in der Zeile eines Admins entzieht die Adminrechte; die Person bleibt Mitglied. Die eigenen Rechte entzieht ein anderer Admin, der letzte Admin der Organisation bleibt, und die Rolle eines Admins der Plattform ändern nur Admins der Plattform (Administration > Organisationen). Beides verlangt eine frische Anmeldung und steht im Sicherheitsprotokoll.
Hat ein Konto einen Nutzertyp mit Betreuung, wählen Admins der Organisation auf seiner Seite unter **Betreuung** Personen der Organisation; jede wird Admin jeder Befragung, die die Person neu anlegt. Das ist zunächst nur eine Anfrage (in der Liste „angefragt“, mit × zurückzunehmen), ob der Admin sich selbst oder jemand anderen wählt: Die Person sieht auf „Konto“ unter **Zugang** „… möchte Sie betreuen“ und entscheidet mit „Bestätigen …“ (Annehmen oder Ablehnen); bei eingeschalteten E-Mails bekommt sie eine Nachricht. Erst nach dem Annehmen ist die gewählte Person in ihren neuen Befragungen. Wählt ein Admin der Plattform, gilt die Betreuung sofort.
Unter Verwaltung > Personen legt der Block **Personen von außen** fest, wer Personen, die noch nicht zur Organisation gehören, in sie, ihre Gruppen und Befragungen holen darf: alle, die Befragungen anlegen dürfen (Standard), nur Admins der Organisation oder nur Admins der Plattform. Die Admins der Plattform setzen unter Administration > Organisationen › Grenzen und Schalter die lockerste Stufe; die Admins der Organisation können es nur strenger stellen. Personen der Organisation hinzufügen dürfen weiter alle. Wer niemanden mehr hereinholen darf, sieht „Link erzeugen“ und „Adressliste einladen …“ ausgegraut mit dem Grund; seine offenen Beitrittslinks und Einladungen per E-Mail ruhen, und „Alle zurückziehen“ beendet sie.

In „Person hinzufügen“ gibt es unter Administration > Forschende und Verwaltung > Personen drei Wege: „ORCID iD freischalten“, „Link schicken, die Person wählt selbst“ und „Konto mit E-Mail-Adresse anlegen“. Berechtigungen, Nutzertyp und Laufzeit sind bei allen dreien gleich.
Mit dem **Link für eine Person** wählt die Person selbst: ORCID oder E-Mail-Adresse und neues Passwort, beide gleichwertig.
Der Link wird einmal angezeigt, gilt einmal und nur für ein neues Konto, und unter „Offene Einladungen“ lässt er sich zurückziehen.

Unter Verwaltung > Personen schaltet der Block **Programmzugänge** die Tokens der Konten aus, die in der Organisation zu Hause sind: Ausgeschaltet funktionieren ihre Tokens nicht mehr, und es lassen sich keine neuen anlegen (siehe [Programmzugänge](api.md)).

Unter Verwaltung > Design legen die Admins einer Organisation neben dem Logo das **Organisationsdesign** fest, hell und nach Wunsch dunkel: als Designdatei hochgeladen, aus einem Farbschema oder einem ihrer Designs übernommen oder mit „Bearbeiten“ direkt im Designeditor gestaltet, mit Vorschau und Kontrastprüfung. Es ist der Standard der Organisation: Neue Befragungen beginnen damit, mit einem dunklen dazu wechseln sie nach der Einstellung des Geräts. Alle Mitglieder finden es oben im Erscheinungsbild ihrer Befragungen; ändern können sie nur ihre Kopie. „Herunterladen“ gibt jede Seite als Designdatei aus.
Auf derselben Seite steht unter „Befragungstypen“ je Art eine von vier Stufen: „Aus“ (die Art erscheint nirgends), „Ansehen“ (geteilte Befragungen höchstens ansehen), „Bearbeiten“ (an geteilten Befragungen mitarbeiten, keine eigenen anlegen) und „Anlegen“ (auch eigene Befragungen der Art anlegen). Wer bei irgendeiner Art „Anlegen“ hat, legt auch Gruppen und eigene Designs an. „Überall anlegen“ und „Nirgends anlegen“ setzen alle Arten auf „Bearbeiten“ auf einmal um. Eine Gruppe mit „Beim Eintritt „Anlegen““ gibt diese Stufe einmal, wenn jemand dazukommt; wer die Gruppe verlässt, behält sie.

### Administration

Admins der Plattform erreichen die Administration über „Administration“ in der Kopfzeile. Ihre Reiter stehen in drei Gruppen: Inhalte, Personen und Organisationen, Betrieb.

Admins der Plattform legen unter Administration > Forschende im Block **Einladungslinks** mit „Einladungslink anlegen …“ einen Link an, über den sich eine gewählte Zahl neuer Personen mit ORCID registriert (1 bis 250 oder ohne Grenze), auch wenn die Anmeldung nur mit Einladung geht: Im Fenster wählen sie Organisation, Nutzertyp (die Liste zeigt nur die Typen der gewählten Organisation), Laufzeit der Konten (wie der Nutzertyp, 30, 60, 90 oder 180 Tage, 12 Monate, bis zu einem Datum oder ohne Ende), wie lange der Link gilt (1 bis 90 Tage oder ohne Ablauf) und eine Notiz. Ein Link ohne Grenze und ohne Ablauf ist die offene Anmeldung in eine bestimmte Organisation. Die Laufzeit beginnt mit der Registrierung. Der Link erscheint nur einmal zum Kopieren; die Liste zeigt je Link Organisation, Typ und Laufzeit, „3 von 20“ genutzt, das Ende und die Konten, die über ihn kamen, und „Widerrufen“. Bestehende Konten ändert der Link nicht, und er hält die Höchstzahl Konten der Organisation ein. Darüber steht der Block **Anmeldung mit ORCID** mit einem Schalter: „nur mit Einladung“ (Registrierungslink, „Person hinzufügen“, Befragung oder Gruppe) oder „jede Person mit ORCID iD“ (neue Konten kommen in die Hauptorganisation). Wer sich angemeldet hat, solange jede Person durfte, kommt auch nach dem Umschalten weiter herein; Zugang nehmen geht mit „Sperren“ am Konto. Mit ORCID hinzugefügte Personen, die sich noch nicht angemeldet haben, stehen unter Verwaltung > Personen bei den **Offenen Einladungen** ihrer Organisation und lassen sich dort zurückziehen.

Unter Administration > Organisationen legen Admins der Plattform mit „Gründungslink anlegen …“ einen **Gründungslink** an: Eine neue Person nennt ihre Organisation, meldet sich mit ORCID an und ist dann deren Admin.
Der Link gilt standardmäßig 28 Tage, nur für Personen ohne Konto und bis die Organisation angelegt ist.
Die Organisation startet mit höchstens 100 Konten, und nur ihre Admins holen Personen von außen herein; beides ändern Admins der Plattform auf ihrer Seite.

Unter Administration > **Einladungen** stehen alle offenen Einladungen der Plattform, getrennt nach Organisationen, Gruppen und Personen, je Teil mit 10, 20 oder 50 Zeilen.
Die Seite listet nur; „Verwalten“ führt dorthin, wo sich eine Einladung zurückziehen lässt.
Unter Administration > Organisationen › Grenzen und Schalter legen Admins der Plattform fest, ob sich die Mitglieder einer Organisation mit **Namen** sehen: sichtbar (Standard), verborgen oder „Admins der Organisation entscheiden“ (dann unter Verwaltung > Personen im Block **Namen der Mitglieder**). Verborgen heißt: Wer seine Heimat in der Organisation hat, erscheint anderen Forschenden überall als „Mitglied 12“ (eine feste Nummer je Organisation; außerhalb mit ihrem Kurznamen), ohne ORCID iD und ohne E-Mail-Adresse, und ist in der Personensuche nicht über den Namen zu finden. Namen sehen die Person selbst, Admins der Organisation und der Plattform und die Leitungen ihrer Gruppen in der Organisation; auf „Konto“ steht, als welches Mitglied andere einen sehen. Teilnehmende sehen die Verantwortlichen einer Befragung weiter mit Namen, ebenso die Präregistrierung beim Feldstart.
Admins der Plattform geben einem Konto unter Administration > Forschende auf seiner Seite eine andere Heimat-Organisation („Heimat ändern“): Deren Admins verwalten es dann, die bisherige Heimat bleibt eine Mitgliedschaft, ein Nutzertyp der bisherigen Organisation wird der gleichnamige der neuen (sonst ihr Standardtyp); Laufzeit, Befragungstypen und Anlegerecht bleiben im Rahmen der neuen Organisation.
Eine neue Organisation legen Admins der Plattform unter Administration > Organisationen mit dem Knopf „Neue Organisation …“ an, der wie „Person hinzufügen …“ ein Fenster öffnet: Kurzname, nach Wunsch ausführlicher Name, Beschreibung und eine erste Admin-Person (ORCID iD oder E-Mail-Adresse eines Kontos). Aus einer bestehenden Gruppe wird eine Organisation unter Administration > Gruppen mit „Zur Organisation machen …“. Die Organisationen stehen dort als Tabelle (Suche, Sortierung, 10, 20 oder 50 Zeilen): „Personen“ zählt Konten, wer eingetragen ist und sich noch nie angemeldet hat, steht als „eingeladen“ daneben; dazu Heimat, Gruppen, Befragungen und Admins. Der Stift öffnet die Seite der Organisation in Blöcken: Namen, Admins (auch per ORCID iD oder E-Mail-Adresse, ohne Konto), Grenzen und Schalter mit „Organisation löschen“ (nur leer) und zuletzt „Design der Einrichtung“.
Unter **Design der Einrichtung** können Admins der Plattform je eine Designdatei (JSON) für hell und für dunkel als Designvorschlag hochladen, damit die Admins der Organisation nicht bei null anfangen; das ist freiwillig. Hat die Organisation noch kein Design dieser Seite, wird der Vorschlag zum Organisationsdesign, sonst sehen ihre Admins „Designvorschlag übernehmen“.

Unter Administration > Server führt der Verweis **Programme mit Anmeldung (OAuth)** zu den Programmen, die Personen um einen Programmzugang bitten dürfen: Admins der Plattform registrieren sie mit Name, Rücksprungadressen und erlaubten Bereichen und schalten sie aus; darunter lassen sie Domains zu, deren Programme (etwa KI-Agenten) sich über ein Metadaten-Dokument ohne Registrierung anmelden dürfen (siehe [Programmzugänge](api.md)).

Unter Administration > KI-Nutzung zeigt der Block **Werkzeuge der KI-Agenten**, wie oft KI-Agenten im gewählten Zeitraum welches Werkzeug der Agentenschnittstelle aufgerufen haben, wie oft eines abgelehnt wurde (Rolle, Bereich, Grenze oder ein falscher Wert) und wie oft ein Fehler des Servers dazwischenkam. Gezählt wird je Tag und Werkzeug, ohne Konto, Token, Befragung oder Inhalt; wer was aufgerufen hat, steht wie bisher im Protokoll. Die Zahlen bleiben gut ein Jahr.

#### Hintergrundarbeiten

Admins der Plattform sehen unter Administration > Hintergrundarbeiten, was der Server gerade im Hintergrund tut: laufende Schätzungen und große Berichte je Befragung (seit wann, letztes Lebenszeichen, Fortschritt, ob der Rechenknecht oder dieser Server rechnet), wartende E-Mails und Kontoaufträge, Hintergrundaufträge (Nachrichten an Slack, Ablagen in Coscine, Mediendateien aus Coscine, Prüfungen und Zeitstempel der Siegelketten: was wartet, läuft oder in den letzten 30 Tagen fehlgeschlagen ist), laufende Transkriptionen und ob die Haushaltung läuft. Fett steht, was kein Lebenszeichen mehr gibt. Die Seite zeigt nur an; Befragungen, die ihre Forschenden vor den Admins ausblenden, erscheinen ohne Titel. Darunter stehen der Zustand des Rechenknechts, die Prüfung, ob der Server eigene Prozesse leben lässt, und der Transkriptionsserver; diese Blöcke standen früher unter Administration > Server.

#### Server: Aktualisierung

Ganz oben unter Administration > Server steht der Abschnitt „Aktualisierung“ (nur im Docker-Aufbau). Er sagt, welches Release der Plattform läuft („Läuft“: ein Release oder ein Stand nach einem Release, mit Commit und Zeitpunkt) und ob es ein neueres gibt („Neu“, mit Link zu den Änderungen). Dazu kommen der Weg dorthin (mehrere übersprungene Releases gehen Schritt für Schritt), was die Datenbank bekommt (Migrationen, ob sie rollend laufen), die zu erwartende Pause und ob neue Nutzungsbedingungen oder ein neues WhisperX-Image kommen. Angeboten wird nur ein signiertes Release, das neuer ist als der laufende Stand und ihn enthält, nie ein älteres. Ein Dienst auf dem Server fragt die Liste einmal am Tag bei GitHub ab und meldet ein neues Release einmal in Slack; mit `UPDATE_CHECK=0` in der .env fragt er nie. Ein Banner oder ein Einspielen von selbst gibt es nicht.

Ist auf dem Server `UPDATE_FROM_WEB=1` gesetzt, können Admins der Plattform (aus der Konfiguration, nach frischer Anmeldung) mit „Prüfen“ einen Auftrag hinterlassen: Der Dienst prüft dann innerhalb einer Minute, ohne etwas zu ändern, Signatur und Prüfsumme jedes Pakets auf dem Weg, ob das Release den laufenden Stand enthält, den freien Platz, ob die Migrationen rollend einzuspielen sind, die Version von PostgreSQL, Zusatzmodule und Einrichtungsdateien, ob gerade ein Neustart läuft und wie viele Hintergrundarbeiten laufen. Die Liste steht danach im Abschnitt; darunter das Protokoll der letzten Läufe.

Ist die Prüfung bestanden, erscheint „Aktualisieren …“ mit dem Häkchen „Vorher sichern (Datenbank und Uploads)“, voreingestellt an. Ein Dialog fasst zusammen, was geschieht (Sicherung, Migrationen, Pause, neue Nutzungsbedingungen, Rückweg); erst „Jetzt aktualisieren“ hinterlässt den Auftrag. Der Dienst prüft noch einmal, sichert, wenn gewünscht, und spielt dann Release für Release ein: neuer Code-Ordner mit den Einrichtungsdateien und Modulen des Servers, Neustart wie bei einem Deploy (Forschende etwa eine Minute Wartungsseite, die beiden Teilnahme-Container nacheinander), Prüfung, dass der neue Stand läuft. Die Schritte stehen während des Laufs im Abschnitt. Scheitert ein Schritt vor einer Migration, geht der Dienst von selbst auf den Stand davor zurück; ist eine Migration schon gelaufen, hält er an und meldet in Slack, welche Sicherung der Rückweg ist. Jeder Lauf steht im Protokoll (wer, wann, von, nach, Sicherung, Ergebnis, Dauer).

---

## 21. Lernhilfen

![Eine geöffnete „Warum?“-Erklärung an einem Element: die Abwägung der Antwortmodi mit ihrer Quelle](img/learning-aid.jpg)

**Was es ist.**
Kleine „Warum?“-Erklärungen neben methodischen Entscheidungen, unter anderem zu Antwortmodus, Skalenpunkten, Aufmerksamkeitsprüfungen, Quoten, Stichprobengröße, Conjoint-Aufgaben, Sprung oder Bedingung und der Wahl des Tests; gegliedert sind sie nach den Phasen Planen, Erheben und Analyse.
Jede Erklärung benennt die Abwägung in zwei oder drei Sätzen und gibt die Quelle an.
Alle Hilfen („Warum?“, „Mehr dazu“, „Wie gerechnet?“, „Was zählt hier?“) stehen als Link mit kleinem „i“ da; ein Klick öffnet sie als Popup darunter, eine lange Erklärung, die höher wäre als gut die Hälfte des Fensters, als Seitenleiste rechts, auf dem Telefon als Blatt von unten. Ein Klick daneben, Esc oder × schließt sie; beim Drucken stehen sie ausgeschrieben.
Das **Glossar der Kennzahlen** erklärt jede Kennzahl (n, M, SD, KI, α, ω, d, r, p, RSI, Teilnutzen, …) mit einem Beispiel; die Fragezeichen neben Kennzahlen führen dorthin. Darunter stehen alle „Warum?“ als „Entscheidungen“, gegliedert nach Planen, Erheben und Analyse.
Schwer aufzubauende Elemente (Side-by-Side-Matrix, Drill-down, Lückentext, IAT, Belohnungsaufschub, Assoziation, Bild markieren) erklären im Editor unter „So funktioniert es“ ihren Aufbau mit einem kleinen Beispiel.
An einem Eingabefeld steht das Fragezeichen neben der Beschriftung, nicht in ihr, damit das Feld für Screenreader seinen Namen behält.

![Das Glossar der Kennzahlen](img/stats-glossary.jpg)

**Warum.**
Askurious ist auch ein Werkzeug für die Lehre: Studierende lernen die Gründe dort, wo sie die Entscheidung treffen, nicht in einem eigenen Handbuch.
Die Lernhilfen sind für neue Konten eingeschaltet und lassen sich unter Konto › Anzeige und Sprache abschalten, wenn man sie nicht mehr braucht (Entscheidung vom 2026-10-05).
