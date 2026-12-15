# Auswerten

Diese Seite beschreibt die Ergebnisse, die Dashboards und den Export.

## 13. Ergebnisse

![Ergebnisse je Hypothese: Test, Ergebnis, Satz für den Bericht und was der Test hätte finden können](img/results-hypotheses.jpg)

**Was es ist.**
Die Ergebnisse auf der oben gewählten Grundlage, laufend aktuell, während Daten eingehen.
Oben steht **Grundlage und Ansicht**: eine Zeile nennt, worauf die Zahlen beruhen; der Knopf „Datenpool …“ öffnet in einem Dialog, was für die Befragung gespeichert ist (Datenquellen, markierte Teilnahmen, Gewichtung), und die Seite rechnet nach dem Schließen neu. „Nur diese Ansicht“ darunter ändert nur diese Seite: Markierte einbeziehen, gewichtet, nach Gruppen aufteilen, nur zeigen.
Die Reihenfolge darunter ist fest: Ergebnisse je Hypothese, Analysen, Skalen im Überblick, Skalen nach Gruppen, dann die Fragen (anfangs aufgeklappt). Quoten mit Soll und Ist stehen unter „Ablauf“ › „Quoten“, nicht mehr hier; der PDF-Ergebnisbericht enthält sie weiter.

Im Einzelnen:

- **Ergebnisse je Hypothese** aus dem Studienplan: der Test und warum er gewählt wurde, gestützt oder nicht, der Satz für den Bericht im APA-Stil und **was der Test hätte finden können** mit dem tatsächlichen n (eine Sensitivitätsanalyse), damit „nicht gestützt“ nicht als „kein Effekt“ gelesen wird, wenn die Stichprobe zu klein war.
- **Je Element**: n, M, SD, Median, Konfidenzintervalle, Verteilungen; bei Skalen Cronbachs α und McDonalds ω mit Intervallen sowie eine Itemanalyse.
- **Skalen im Überblick**: alle Skalenwerte mit α, ω und ihren Korrelationen, als Tabelle für Manuskripte (Word, Deutsch oder Englisch).
- **Nach Gruppen aufteilen**, z. B. nach Versuchsbedingung; bei zufälliger Zuteilung ist der Unterschied als Wirkung lesbar.
- **Analysen**: Jede Frage der Conjoint-Familie steht hier als Zeile mit ihrem Stand und öffnet ihre eigene Seite (siehe „Conjoint-Auswertung“ unten).
- **Wahlmodelle** (auf der Seite der Conjoint-Auswertung): Zählwerte, aggregiertes Logit und Hierarchical Bayes (HB) je Person, Wichtigkeit und Teilnutzen, Zahlungsbereitschaft, Segmente (Latent-Class-Analyse), Wechselwirkungen zwischen Merkmalen, ein Marktsimulator.
- **Längsschnitt über die Wellen** (mit verknüpften Wellen, auf einer eigenen Seite): Mittelwerte je Welle, Messinvarianz über die Zeit, Wachstumskurven und das Cross-Lagged-Panel-Modell (ab drei Wellen das RI-CLPM), gerechnet auf Knopfdruck über alle verknüpften Personen; sichtbar mit Leserecht in jeder Welle.
- **Offene Antworten kategorisieren** (experimentell, Knopf „Kategorisieren“ an der Frage): Die Reihenfolge der eigenen Kategorien bestimmt die Tasten 1 bis 9, die Ergebnisse und die Spalten im Export; ändern lässt sie sich am Griff ⋮⋮ per Ziehen (mit dem Finger auf dem Griff) oder mit Alt+↑ und Alt+↓ auf dem Griff. Sie gilt sofort, die Codes bleiben, „Sonstiges“ und „nicht verwertbar“ bleiben am Ende. Auf die Mitte einer anderen Kategorie gezogen, fragt ein Dialog, ob die beiden zusammengelegt werden sollen; ohne Maus geht das wie bisher mit „Kategorien zusammenlegen oder teilen“. Umsortieren und Zusammenlegen nimmt **Rückgängig** zurück (in der Meldung bzw. über den Kategorien), solange die Kategorien seither nicht geändert wurden; Zuordnungen, die inzwischen neu gesetzt wurden, bleiben dabei, wie sie sind.

![Skalen im Überblick: Skalenwerte mit α, ω und Korrelationen](img/results-overview.jpg)

![Ergebnisse eines Online-Experiments: Welchs t-Test für die Hypothese und die Verteilung der Antworten](img/results-experiment-a.jpg)

![Ergebnisse eines Conjoints: Wichtigkeit der Merkmale und Teilnutzen](img/results-conjoint-a.jpg)

| Wahl | Abwägung |
|---|---|
| Welcher Test | Folgt aus dem Messniveau: Pearson für zwei metrische Variablen, Spearman, wenn eine nur geordnet ist; Welchs t-Test oder Welchs Varianzanalyse für Gruppen, die keine gleichen Streuungen annehmen (Delacre et al., 2017); Rangtests für ordinale Punkte; χ² für zwei nominale Variablen. |
| Aggregiertes Logit oder HB | Das Logit beschreibt die Stichprobe als Ganzes in Sekunden; HB schätzt Werte je Person, zeigt so, wie verschieden die Vorlieben sind, und speist den Simulator, braucht aber Tausende Ziehungen. Wichtigkeiten können deutlich abweichen, wenn Menschen ein Merkmal gegensätzlich bewerten. |
| Ketten und Konvergenz bei HB | Jede HB-Schätzung rechnet vier unabhängig gestartete Ketten nebeneinander, jede mit dem vollen Burn-in (Standard 5.000 Iterationen) und einem Viertel der Iterationen (Standard je 5.000); zusammen behält sie so viele Ziehungen wie früher eine Kette. Konvergiert heißt: R̂ über alle Ketten unter 1,01 und ESS ab 400; die Linien der Ketten im Verlauf der Log-Likelihood liegen dann übereinander. Sonst „Neu schätzen mit doppelter Länge“. Ältere Schätzungen mit einer Kette bleiben gültig und werden wie bisher beurteilt. |
| Priori der Streuung bei HB | Je Frage im HB-Block wählbar; Standard ist die weite Priori, damit eine erste Schätzung den Voreinstellungen gängiger HB-Programme entspricht. Die feste Priori zieht die Streuung zwischen Personen bei kleinen Stichproben zu einem festen Wert; die hierarchische Priori (Huang & Wand, 2013) lernt sie aus den Daten, beim Conjoint je Merkmal; die weite Priori (Skala = Freiheitsgrade × Priori-Kovarianz, Rossi et al., 2005) lässt größere Unterschiede zu und zieht die Werte weniger zum Mittel, neigt bei wenigen Aufgaben je Person aber zur Überanpassung (Hein et al., 2019). Ein Wechsel schätzt neu; die Ergebnisse weichen meist nur wenig ab. |
| HB-Teilnutzen roh oder normiert | Umschalter über den Teilnutzen von CBC und ACBC, Standard ist „normiert“. Rohwerte stehen auf der Logit-Skala; Personen, die sehr folgerichtig wählen, haben dort größere Werte und ziehen die Mittel stärker. Normiert multipliziert alle Nutzen einer Person mit einem Faktor, sodass ihre Spannweiten zusammen 100 × Zahl der Merkmale ergeben: Jede Person zählt gleich. Nur eine Anzeige; Wichtigkeit, Simulator und Schätzung bleiben gleich, der Export bekommt die normierten Spalten dazu (`…_hb_norm_…`). |
| Wechselwirkungen zwischen Merkmalen | Block unter dem HB-Block von CBC und ACBC, „Suche starten“. Für jedes Merkmalspaar ein Test im gepoolten Logit („p einfach“) und, mit aktueller HB-Schätzung, mit dem HB-Nutzen jeder Person als Grundlage („p nach HB“); Holm korrigiert über alle Paare (Holm, 1979). Paare unter 0,05 werden gegengeprüft: an Holdout-Aufgaben, sonst standardmäßig „jede Aufgabe einmal“ (Kreuzvalidierung, jede Aufgabe jeder Person einmal zurückgehalten; Stone, 1974; bestätigt bei positivem Gewinn je Person und einseitigem t-Test über die Personen p < 0,05) oder schneller in 3 oder 5 zufälligen Aufteilungen (Picard & Cook, 1984; bestätigt, wenn die Wechselwirkung im Mittel und meist besser vorhersagt). „Tabelle“ zeigt die Werte je Stufenkombination mit „?“ zum Lesen jeder Tabelle und einen Formulierungsvorschlag für den Ergebnisteil (mit Kopierknopf; auch im Methodentext und Bericht); ein bestätigtes Paar lässt sich „Ins HB-Modell übernehmen“ (fester Parameter für alle, danach neu schätzen). Simulator, Export (`…_hb_ww_…`) und Bericht rechnen sie mit, die Wichtigkeiten nicht. Die Suchtabelle gibt es als CSV. |
| Zahl der Segmente | Das BIC schlägt eine Zahl vor; wählen Sie auch nach Inhalt: Segmente, die sich deutlich unterscheiden, sich benennen lassen und Holdout-Aufgaben besser vorhersagen. |
| HB-Nutzen je Segment | Klappblock unter den Segmenten von CBC, ACBC und MaxDiff, sobald eine aktuelle HB-Schätzung derselben Personen vorliegt. Jede Person zählt in ihrem wahrscheinlichsten Segment (wie die Datensatzspalte `…_lk`); je Segment stehen Mittelwert, Standardabweichung (in Klammern) und n im Spaltenkopf. Die Teilnutzen folgen der Anzeige des HB-Blocks (normiert oder Rohwerte), MaxDiff zeigt die Wahrscheinlichkeits-Scores. Am Ende der Tabelle stehen, wenn die Frage sie hat, der Preiskoeffizient (linearer Preis) und die Konstante „Keine davon“ (bei ACBC die Schwelle „kommt nicht infrage“), auf derselben Skala. Darunter die HB-Wichtigkeiten je Merkmal und Segment. Der Block hilft beim Benennen; die Segmente selbst kommen aus dem Latent-Class-Modell, und die harte Zuordnung verwischt Unterschiede etwas. Auch im PDF-Bericht und in den Ergebnistabellen (`segmente_parameter.csv`, art `hb_mittel`, `hb_preis`, `hb_konstante` und `hb_wichtigkeit`, dort beide Skalen). |
| Was gewichtet wird | Anteile, Mittelwerte und ihre Intervalle werden gewichtet; Fallzahlen, Reliabilität, Skalenwerte und Wahlmodelle bleiben ungewichtet. |

**Warum.**
Ergebnisse sollen von sich aus richtig sein und auch ohne Statistikstudium lesbar: Der Test wird aus dem Plan gewählt, jede Kennzahl hat ein Fragezeichen, das zum Glossar der Kennzahlen führt, und jede Seite nennt ihre Literatur.
Die Reliabilität wird als α und ω mit Intervallen berichtet (Hayes & Coutts, 2020), weil α allein annimmt, dass alle Aussagen gleich gut messen.

### Conjoint-Auswertung

Jede Frage der Conjoint-Familie (Conjoint, ACBC, Adaptive Conjoint, Bewertungs-Conjoint, MaxDiff, Paarvergleich) hat ihre Auswertung auf einer eigenen Seite unter „Ergebnisse“.
Dorthin führen der Abschnitt **Analysen** der Ergebnisseite (eine Zeile je Frage mit dem Stand: HB aktuell, veraltet, läuft oder noch nicht geschätzt, Zahl der Segmente) und der Knopf „Zur Conjoint-Auswertung“ an der Frage selbst; an der Frage bleiben die Zeile zu Personen und Aufgaben und die Wichtigkeit als Balken.

Die Seite hat flache Abschnitte in fester Reihenfolge, je nachdem, was das Verfahren hat:

- **Wichtigkeit und Teilnutzen**: mit aktueller HB-Schätzung die individuellen Nutzen, sonst das aggregierte Logit-Modell; hier starten Sie die HB-Schätzung, rechnen länger und wählen die Priori. Darunter die Wechselwirkungen zwischen Merkmalen.
- **Marktsimulator** (bei MaxDiff „Auswahl aus Aussagen“) mit „Produkt optimieren“ und gespeicherten Szenarien.
- **Reichweite (TURF)** bei MaxDiff, unter „Auswahl aus Aussagen“: welche Auswahl von Aussagen die meisten Personen erreicht. „Erreicht“ heißt wahlweise Nutzen über der Schwelle der Ankerfrage, unter den k höchsten Nutzen der Person (k = 1 bis 3) oder eine gewichtete Wahrscheinlichkeit; gerechnet wird über die Ziehungen der HB-Schätzung, je Person ihr Anteil, dann über die Personen, mit 95-%-Intervall. Aussagen lassen sich in die eigene Auswahl nehmen, festhalten oder ausschließen. „Reichweite berechnen“ zeigt die eigene Auswahl, die beste Auswahl der gewählten Größe mit fast gleich guten anderen und die Leiter der besten Auswahl je Größe von 1 bis 10 mit ihrem Zuwachs; bis 200 000 Kombinationen werden alle durchgerechnet, darüber wird schrittweise mit Austausch gesucht (die Seite nennt den Weg). Gewichtung und Segmente gelten wie im Simulator; Szenarien lassen sich speichern und stehen in der Word-Tabelle, den Ergebnistabellen und im Ergebnisbericht; „Herunterladen (CSV)“ nimmt die angezeigte Berechnung. Bei einer **Mehrfachauswahl** öffnet der Knopf „Reichweite (TURF)“ unter der Frage auf der Ergebnisseite dasselbe als Dialog: erreicht ist, wer mindestens eine Option der Auswahl angekreuzt hat. Reichweite zählt Vorlieben, keine Käufe.
- **Segmente**: Stand, Lösungen und Größe, Teilnutzen je Segment; Zahlungsbereitschaft, HB-Nutzen je Segment, „Segmente beschreiben“ und Kovariaten sind je ein Klappblock.
- **Modellgüte**: Holdout-Aufgaben, Anpassung je Person, Konvergenz der Kette.
- **Details**: Zählwerte und das aggregierte Logit-Modell im Detail.
- **Herunterladen**: das Langformat der Frage, Szenarien als Word-Tabelle, die Tabelle der Wechselwirkungen.

Datenpool und Ansicht gelten wie auf der Ergebnisseite; die Zeile unter der Überschrift nennt die Grundlage und führt zum Ändern dorthin zurück.
Knöpfe rechnen an Ort und Stelle mit Fortschrittsbalken, die Seite lädt nicht neu. Adressen der Ergebnisseite, die früher an eine Stelle der Conjoint-Auswertung führten, leiten auf die neue Seite weiter.

### Modelle auf eigenen Seiten

Auch das **Strukturgleichungsmodell** (ohne Hypothesen: das Messmodell aller Skalen), der **Längsschnitt über die Wellen** und die **Vignetten** haben je eine eigene Seite unter „Ergebnisse“ und stehen im Abschnitt **Analysen** der Ergebnisseite als Zeile mit ihrem Stand (zum Beispiel „Version 3 · aktuell“, „läuft“, „noch nicht geschätzt“) und dem Knopf „Öffnen“.
„Ergebnisse je Hypothese“ bleibt als kurze Tabelle auf der Ergebnisseite.

- **Strukturgleichungsmodell**: Schätzung und Modellgüte, Schritt 1 (Messmodell), Schritt 2 (Strukturmodell mit Pfaddiagramm, Pfaden, Moderationen, indirekten Effekten, Konkurrenzmodell, Messinvarianz), Details (Versionen des Modells, Rechenweg, lavaan-Syntax, Vorhersagekraft) und Herunterladen (Word-Tabellen, Konstruktwerte). Bootstrap und Schätzung laufen im Hintergrund, die Seite zeigt den Balken.
- **Längsschnitt über die Wellen**: Mittelwerte je Welle, Messinvarianz über die Zeit, Wachstumskurven und das Cross-Lagged-Panel-Modell; „Längsschnitt rechnen“ startet die Rechnung, am Ende stehen die Word-Tabellen.
- **Vignetten**: je Schleife und Frage die Mittelwerte je Stufe und die Regression mit nach Person geclusterten Standardfehlern; am Ende das Langformat als CSV.

Adressen der Ergebnisseite, die früher an eine Stelle dieser Abschnitte führten (zum Beispiel `#sem-versions`), leiten auf die neue Seite weiter.

---

## 14. Dashboards

![Dashboards: ein Feldbericht, ein Ergebnisbericht oder ein leeres](img/dashboards.jpg)

**Was es ist.**
Seiten mit Ergebnissen, Quoten und Kennzahlen der Datenerhebung, die sich per Link ohne Konto weitergeben lassen: an Auftraggebende, Projektpartner oder einen Hörsaal.
Vorlagen: Feldbericht (Teilnahmen, Verlauf und Quoten), Ergebnisbericht (alle Fragen), leer.

**Warum.**
Ein Dashboard zeigt nur zusammengefasste Zahlen: keine Freitexte, keine Antworten einzelner Personen, Ergebnisse erst ab 10 Antworten (je Dashboard einstellbar), und Antworten, die weniger als 5-mal genannt wurden, werden zusammengefasst.
Solange die Befragung läuft, zeigt ein Link neue Zahlen erst nach jeweils 5 weiteren Teilnahmen, damit sich eine einzelne neue Teilnahme nicht an der Änderung ablesen lässt.
Die Abwägung: weniger Einzelheiten für die Lesenden, dafür Schutz der Teilnehmenden.

---

## 15. Export und offene Daten

![Export: Datenpool, Export der Antworten, Methodenteil, Formate](img/export.jpg)

**Was es ist.**
Alles, was die Plattform verlässt. Wie Metadaten, Archivierung und Veröffentlichung zusammenhängen, beschreibt das Kapitel [Metadaten, Archivierung und Veröffentlichung](metadata.md).

- **Antworten** als CSV (Komma oder Semikolon), SPSS/JASP (.sav), jamovi (.omv), R (.rds), mit **Codebuch**; auf Wunsch mit Skalenwerten.
- Ein Satz oben in der Karte verweist auf die **Papierfragebögen zum Ausdrucken** unter Datenerhebung › Papierfragebogen, wo auch der Fragebogen für Papier als Word steht; Konstrukte und **Literatur** (.bib, .ris).
- **Ergebnisbericht** als PDF, ohne KI erstellt, nach APA 7: alle berechneten Ergebnisse des gespeicherten Datenpools mit Datengrundlage, Inhaltsverzeichnis, Stichprobe, je Frage nummerierten Abbildungen und Tabellen (Nummer und Titel darüber, Anmerkung darunter), Quoten, Hypothesen des Studienplans, Skalen, Wahlexperimente mit Segmenten und Marktsimulator, Strukturgleichungs- und Panelmodellen und den zitierten Quellen; Freitexte stehen nicht darin. Daneben **Tabellen (ZIP)**: dieselben Ergebnisse maschinenlesbar als CSV-Dateien im Langformat für R, Python und Excel, ungerundet und mit festen Datei- und Spaltennamen (Häufigkeiten, Kennwerte, Skalen, Wahlmodelle mit Hierarchical Bayes und Wechselwirkungen, Segmente), dazu im Ordner `wie_angezeigt` jede Tabelle der Ergebnisseite, wie sie dort steht; `README.txt` erklärt jede Datei. Und **Tabellen (Excel)**: dieselben Tabellen als eine Excel-Datei (.xlsx) mit einem Blatt je Tabelle; die Blätter heißen wie die Dateien im ZIP, Zahlen stehen als Zahlen und ungerundet, das erste Blatt `Übersicht` nennt Befragung und Datengrundlage und führt als Inhaltsverzeichnis mit einem Klick zu jedem Blatt, das Blatt `README` erklärt alle Blätter und Spalten, das Blatt `tabellen` listet sie für Programme.
- **Modellwerte je Person**: Die Werte aus Hierarchical Bayes (Teilnutzen, Wichtigkeiten, RLH) und die Segmentzugehörigkeit stehen als Spalten im Datensatz (`…_hb_…`, `…_lk…`), solange die Schätzung aktuell ist. Die Zeile unter dem Datenpool nennt, was gerade enthalten ist und welche Schätzung veraltet ist; nach neuen Teilnahmen auf der Ergebnisseite neu schätzen.
- **Befragungsmaterial** als PDF, ohne KI erstellt: Teil 1 zeigt den Fragebogen, wie Teilnehmende ihn sehen, nummeriert; Teil 2 denselben mit farbigen Anmerkungen neben jedem Element (Anzeigelogik und Bedingungen, Randomisierung, Pflicht- und Qualitätsprüfungen, Variablennamen, Quellen), was eine Bedingung oder Randomisierung umfasst, eingerückt darunter. Bei einer randomisierten Befragung zeigt Teil 1 eine Variante, die jeweils erste Stufe, und sagt, wie viele Varianten es gibt; Teil 3 zeigt alle Bedingungen, wie sie zugewiesen werden und welche Werte sie in den Daten haben, und stellt sie gegenüber: Was in allen Fassungen gleich ist, steht einmal, was sich unterscheidet, ist markiert, auch bei den Prompts von KI-Bildern. Eine Grundfassung brauchen Sie dafür nicht; der Vergleich entsteht aus den Fassungen selbst. Beim Herunterladen wählen Sie die Darstellung: vollständig mit hervorgehobenen Unterschieden (vorausgewählt), vollständig ohne Hervorhebung, in Spalten oder im Textfluss. Ab fünf Bedingungen stehen die Spalten als markierte Fassungen untereinander. Pakete und Präregistrierung enthalten immer die vollständige Fassung ohne Hervorhebung. Experimentell, von einem Admin eingeschaltet: „Zusätzlich je ein PDF pro Variante“ gibt ein ZIP mit dem Befragungsmaterial und für jede Kombination der Bedingungen einem PDF mit dem, was eine Person in dieser Variante gesehen hat. Ab 51 Varianten warnt die Seite vor Dauer und Größe, über 250 Varianten geht der Download vorerst nicht. Bilder stehen im PDF, KI-Bilder mit Prompt und Modell; in der öffentlichen Fassung erscheint ein Bild nur mit erklärten Rechten für die öffentliche Archivierung, Prompt und Modell immer. Das PDF trägt Logo und Akzentfarbe aus dem Design der Befragung, etwa einem Organisationsdesign; die Farben der Anmerkungen bleiben immer dieselben. Die Präregistrierung friert es mit ein, Zenodo und Coscine bekommen es ohne geschützte Instrumentwortlaute.
- **DDI Lifecycle 4.0** als XML, für Datenarchive und Kataloge: die Befragung nach dem Standard der Data Documentation Initiative (Entwurf 4.0 zur öffentlichen Prüfung), mit Team und Beschreibung, Erhebungszeitraum und -art, dem Fragebogen samt Blöcken, Bedingungen und Randomisierung, den Fragen in allen Sprachen, den Antwortcodes und allen Variablen des Datensatzes. Erhebungsart, Zeitbezug und Auswahlverfahren stehen als Begriffe der kontrollierten Vokabulare der DDI Alliance darin, soweit Studienplan und Einstellungen sie nennen, ebenso Grundgesamtheit, Land, Region und die Angaben zur Stichprobe; ein offenes Feld bleibt leer. Der Ablauf ist maschinenlesbar: Bedingungen als Ausdruck über die Variablen (z. B. `gender == 1`, neben den Worten), „sonst“ als Gegenteil, Randomisierungen als Aufteilung, Schleifen als Loop. Werte, die Askurious aus anderen Spalten bildet (Rechenwerte, umgepolte Aussagen, das Gewicht), stehen mit ihrer Berechnung darin, dazu die geplante Stichprobe und bei einem Panel die übrigen Wellen mit ihrer Studiennummer. Keine Antworten, daher auch mit der Rolle „Ansehen“.
- **DDI Codebook 2.5 (CESSDA)** als XML: dieselben Angaben in der Fassung, die der Datenkatalog von CESSDA, sein Prüfwerkzeug und die European Question Bank lesen, nach deren Profilen: die feste Kennung der Befragung als Studiennummer, DOI, sobald die Befragung bei Zenodo veröffentlicht ist, Team mit Organisation und ORCID, als Herausgeber die Organisation der Person, die die Befragung angelegt hat (ohne Organisation ihr Name), Förderung, Nutzungsbedingungen aus der Lizenz, die Veröffentlichungen aus „Veröffentlichungen“, Erhebung, Stichprobe (mit geplanter Größe), bei einem Panel die Wellen als Reihe und jede Variable mit Fragetext und Antwortcodes, der Bedingung, unter der sie gefragt wird, und bei berechneten Werten ihrer Berechnung (bei Aussagenbatterien die Aussage als Frage und der Fragestamm davor), dem validierten Konstrukt, aus dem sie stammt, und im Paket für Zenodo und Coscine die übrigen Dateien als weiteres Material. Dieselben Angaben stehen jetzt auch in der Datei DDI Lifecycle 4.0. Ohne Antworten.
- **CDIF** als JSON-LD, für fachübergreifende Kataloge: der Datensatz nach dem Cross-Domain Interoperability Framework (CDIF 1.1 von CODATA) mit Titel, Team und ORCID, Lizenz, Zeitraum, Land, Erhebungsart und jeder Spalte als Variable mit ihren Antwortcodes. Die Pakete für Zenodo und Coscine enthalten alle drei Dateien, beide DDI-Fassungen und CDIF, ohne geschützte Instrumentwortlaute und nur mit den Spalten, die das Paket hat.
- **Datenfluss** als Word: von der Einwilligung bis zur Löschung je Schritt Daten, Maßnahmen und Verantwortliche, gefüllt aus den Einstellungen der Befragung (Kennungen, getrennte Angaben, Paradaten, KI-Kodierung, externe Dienste, Fristen, Open Data); für das Verzeichnis der Verarbeitungstätigkeiten oder die Datenschutzbeauftragte.
- **Befragungsdatei** (.json/.zip), um die ganze Befragung umzuziehen oder zu teilen; ab der Rolle „Bearbeiten“, wie das Duplizieren.
- **Präregistrierung**, beim Start der Datenerhebung festgehalten und mit Zeitstempel: Befragungsdatei, Fragebogen, Codebuch, Befragungsmaterial und Prüfsummen; ihre Prüfsumme steht auch in der Siegelkette. Darunter zeigt der Abgleich, ob sich der Fragebogen im Feld seit dem Einfrieren geändert hat und was.
- **Siegelkette** als ZIP mit einem eigenständigen Prüfprogramm und ein Prüfcode mit einer öffentlichen Seite, die jede Person ohne Konto öffnen kann, zum Beispiel [die Kette der Demo-Befragung](https://askurious.de/verify/42-6-f5997ff3715b31a9): 5 Fälle, einer davon mit Löschvermerk gelöscht.
- **Offene Daten**: Hochladen zu Zenodo (als Entwurf; Veröffentlichen ist ein eigener, bestätigter Schritt) oder Coscine (Projekt und Ressource anlegen, ablegen, jede Ablage in Coscine prüfen, auf Wunsch mit SHA-256, alle Ordner der Befragung in der Ressource ansehen, Mitforschende ins Coscine-Projekt einladen und die Veröffentlichung beantragen). Im Editor lassen sich Bilder eines Elements und Tabellen (Drill-down, „Liste einfügen“) mit „aus Coscine wählen“ aus einer Coscine-Ressource übernehmen; sie werden kopiert, „neu holen“ nimmt die Datei erneut. Mit dem Experiment „Video und Ton aus Coscine übernehmen“ geht das auch am Element „Video / Audio“; die Datei wird im Hintergrund geladen. Beim Anlegen „Aus einer Datei“ lässt sich eine Befragungsdatei (.json, .zip) aus Coscine wählen; sie läuft durch dieselbe Vorschau wie ein Upload.
- **Löschanfragen** von Teilnehmenden, die sich direkt an die Forschenden wenden.

**Aufbau der Seite.**
Oben steht „Datenpool und Format“: Datenquellen, Umgang mit markierten Teilnahmen, angehängte Skalenwerte, das Trennzeichen und ob der CSV-Datensatz die Antworten als Codes oder als Beschriftungen enthält (bei Mehrfachauswahl dann zusätzlich eine Spalte mit den gewählten Optionen), alles offen, darunter eine Zeile mit dem Exportumfang. Darunter folgen Karten in zwei Spalten: **Antworten**, **Dokumentation**, **Weitergeben** (Befragungsdatei, Programmzugang: ein Verweis auf „Konto › Verbindungen“, siehe [Programmzugänge](api.md); für Admins der Befragung Webhooks, die Programme bei Ereignissen benachrichtigen), **Nachweise** (Präregistrierung, Siegelkette, gesicherte Stände), **Archivieren und veröffentlichen** (Zenodo, Coscine, Bildrechte, Veröffentlichungen) und **Datenschutz** (Aufbewahrung, Antworten löschen, getrennter Abschnitt). Jeder Inhalt hat eine Zeile mit seinen Formaten als Knöpfe; das „i“ erklärt ihn genauer, und was mehr als einen Knopf braucht (frühere Token, Siegelkette, Zenodo, Wellen), öffnet sich in einem Dialog. Live-Abstimmung, Interviewleitfaden und Tagebuchstudie zeigen dieselben Karten, soweit sie passen.

![Der Methodenteil: Feldzeit, Personen, Zeiten, Demographie und validierte Instrumente aus den Zahlen der Befragung](img/methods.jpg)

Der **Methodenteil** sammelt die Fakten der Befragung (Feldzeit, Personen, Ausschlüsse, Bearbeitungszeiten, Demographie, validierte Instrumente mit α und ω, Hypothesen und Tests) und schreibt einen Entwurf auf Deutsch oder Englisch, als Word-Datei, mit oder ohne KI.

Während eine Auswertung vorbereitet wird, nennt die Warteseite die Befragung und den zuletzt bestätigten Stand. Bei Verbindungsproblemen fragt sie denselben Auftrag erneut ab; „Stand prüfen“ stößt die Abfrage sofort an. Links führen zurück zum Feld und zum Export, auch wenn die Berechnung fehlschlägt.

**Warum.**
Offene Daten sollen ein paar Klicks sein, kein eigenes Projekt.
Der Export enthält immer die Spalte mit der Quelle, kodiert umgepolte Aussagen um, berichtet zufällige Reihenfolgen als Spalten `*_order` und enthält nie Vorschau-Durchgänge (Entscheidung vom 2026-09-26).
Die Seite sagt, ob seit dem letzten Herunterladen etwas gelöscht wurde, damit sich eine veröffentlichte Datei ersetzen lässt.
