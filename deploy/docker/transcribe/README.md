# Lokaler Transkriptionsdienst (vorbereitet, standardmäßig ausgeschaltet)

Separater CPU-Container für Askurious: **Cohere Transcribe 2** (2B, „Genau“, und Nano,
„Schnell“) als GGUF Q8_0, ausgeführt mit **CrispASR** v0.8.57 (aus festgelegtem Quelltext im
Image gebaut), dazu **pyannote.audio 4.2.0 / Community-1** für die Sprecherzuordnung auf
PyTorch 2.15 CPU. Keine GPU erforderlich. Zur Laufzeit werden keine Modelle heruntergeladen;
das interne Docker-Netz hat keinen Internetzugang. Nur der Forschenden-Container erreicht den
Dienst. Kein öffentlicher Port, keine Datenbankzugänge oder sonstigen App-Schlüssel im
Transkriptionscontainer. Die API ist dieselbe wie beim früheren WhisperX-Dienst (bis 2026-12).

### Namen bis 2026-12

Dienst, Ordner und Einstellungen hießen bis 2026-12 `whisper`. Dienst, Container
(`askurious-transcribe-1`), Netze und Einstellungen heißen jetzt `transcribe`. Was ältere
Installationen noch nennen, gilt weiter:

- jede `WHISPER_*`-Zeile der `.env`, wenn die gleichnamige `TRANSCRIBE_*` fehlt (config.py,
  compose.yaml, `transcribe_service/settings.py`);
- das Profil `whisper` in `COMPOSE_PROFILES` startet den Dienst wie `transcribe`;
- `whisper` bleibt seine Adresse in seinen Netzen (`TRANSCRIBE_URL=http://whisper:8091`);
- das Volume heißt weiter `askurious_whisper-jobs`, die Warteschlange bleibt;
- die internen Relais `…/internal/whisper/cancel|resume`, der Kopf `X-Whisper-Cancel`, die
  Statusprüfung `whisper=whisper:…/healthz/whisper` und der Schlüssel `whisper_image_changed`
  der Release-Manifeste;
- die Tabelle `whisper_cancel` behält ihren Namen.

`restart.sh` entfernt beim ersten Deploy den alten Container `askurious-whisper-1`, bevor
`transcribe` startet; der neue übernimmt die Warteschlange. Die `.env` kann danach auf die
neuen Namen umgestellt werden, `TRANSCRIBE_URL` aber nur, wenn kein Auftrag läuft oder wartet:
Laufende Aufträge sind der bisherigen Adresse zugeordnet (`transcribe_jobs.namespace`).

## Ablauf eines Auftrags

1. `ffmpeg` dekodiert den Aufnahmeteil zu 16 kHz Mono (nur lokale Datei, `-protocol_whitelist file`).
2. CrispASR transkribiert mit dem gewählten Modell und liefert Wortzeitmarken aus den beiden
   Zeitmarken-Köpfen des Modells selbst (`-ojf`). Ein zweites Alignment-Modell (früher wav2vec2)
   entfällt; die Wortzeiten stimmten in der Messung vom 2026-12-12 im Median auf 20 ms mit einem
   eigenen Forced Aligner überein. Die Phase „aligning“ bleibt mit 0 s erhalten, damit Aufträge,
   Zwischenstände und Restzeitschätzung ihre Form behalten.
3. pyannote Community-1 bestimmt die Sprecherabschnitte; jedes Wort bekommt den Sprecher mit der
   größten zeitlichen Überschneidung, sonst den nächstgelegenen (`transcribe_service/speakers.py`,
   dieselbe Regel wie WhisperX' `assign_word_speakers` mit `fill_nearest`). Segmente werden an
   Sprecherwechseln geteilt.

Die Arbeitsdateien des Auftrags (`<id>.wav`, `<id>.asr.json`) liegen im privaten Spool neben dem
Audio und werden nach der Transkription, bei Abschluss, Fehler, Abbruch und Ablauf gelöscht.
Der Entwurf ist geglättet: Füllwörter („äh“, „ähm“) und Stotterer lässt CrispASR weg
(`--transcript-mode clean`, `pipeline.TRANSCRIPT_MODE`; auf dem Server 11,08 % statt 12,41 % WER
mit `verbatim`, siehe unten). Ein Prompt wird
angenommen, aber nicht verwendet: das Modell kennt keinen.

Sprachen: die 14 des Modells, `ar de el en es fr it ja ko nl pl pt vi zh`. Eine andere Sprache
lehnt die App vor dem Hochladen ab (`transcribe_jobs.language_message`), der Dienst ebenso.

Modellschlüssel: `cohere-2b` („Genau“, Standard der App) und `cohere-nano` („Schnell“). Die
Schlüssel des früheren Dienstes gelten weiter und werden zugeordnet: `large-v3-turbo` →
`cohere-2b`, `small` (und `whisper-1`) → `cohere-nano`. Gespeicherte Einstellungen,
`TRANSCRIBE_MODEL` einer älteren `.env` und vor dem Wechsel eingereihte Aufträge laufen deshalb ohne
Migration weiter; fertige Aufnahmeteile werden nicht neu geschickt.

## Messwerte

Messung vom 2026-12-12 (Windows-Rechner, 6 CPUs, x86-64 mit AVX2, CrispASR v0.8.57, Q8_0):

| | Cohere 2B („Genau“) | Cohere Nano („Schnell“) | zum Vergleich: WhisperX large-v3-turbo + wav2vec2 |
|---|---:|---:|---:|
| WER FLEURS Deutsch | 2,52 % | 3,91 % | – |
| WER Hörbuch 12 min (MLS) | 4,33 % | 5,25 % | 4,24 % |
| Echtzeitfaktor Transkription | 0,15 | 0,044 | – |
| Rechenzeit je Stunde Interview (ohne Sprecher) | rund 9 min | rund 3 min | rund 29 min |
| Speicher der Transkription | 4,4 GB | 1,0 GB | – |

Test des fertigen Images am 2026-12-12 (WSL, `--network=none`, `--read-only`, 6 CPUs,
`pipeline.process` mit Wortzeitmarken, 12-min-Hörbuch, ohne Sprecherzuordnung, weil die
Community-1-Dateien nur auf dem Server liegen; nebenher lief ein Testlauf mit 4 Prozessen):

| | „Genau“ (2B) | „Schnell“ (Nano) |
|---|---:|---:|
| GGUF Q8_0 aus `prepare.convert` | 2,31 GB, SHA-256 `4f9e7fa9…1820` | 0,50 GB, `190d17c4…9037` |
| Umwandlung (Konverter und Quantisierung) | 12:47 min | 2:34 min |
| WER Hörbuch | 4,49 % | 5,25 % |
| Rechenzeit für 711 s Audio (Laden, Dekodieren, Transkription) | 135 s (RTF 0,19) | 38 s (RTF 0,053) |
| Speicherspitze der cgroup | 4,62 GiB | 1,09 GiB |
| Wörter mit Zeitmarke | 1.834 | 1.835 |

Die GGUF-Dateien sind bytegleich mit denen der Messung. Beim 2B liegt die WER 0,16 Punkte über
der Messung (anderer Build: gcc für x86-64-v3 statt des nativen Builds der Messung); Nano trifft
sie genau. Die Arbeitsdateien des Auftrags waren danach gelöscht.

Spitzenwerte für die Grenzen: ein Platz braucht höchstens den Speicher des größeren der beiden
Schritte, denn CrispASR läuft als eigenes Programm und ist beendet, bevor die Sprecher bestimmt
werden: gemessen 4,62 GiB mit „Genau“ (einschließlich Dateicache des Modells), dazu später der
Rechenprozess mit pyannote (frühere Messung bis rund 2 GiB für lange Aufnahmen). Drei Plätze
kommen damit auf höchstens rund 14 GiB; die Grenze von 18 GiB bleibt.

**Text und Sprecher gleichzeitig** (`TRANSCRIBE_PARALLEL=1`, 2026-12-13): CrispASR schreibt den
Text als eigenes Programm, während pyannote im Rechenprozess die Sprecher findet; die Threads des
Platzes teilen sich 2:1 (`split_threads`, bei 6 Threads 4 und 2). Nacheinander dauerte ein
17-Minuten-Interview 27 Minuten, davon rund 8 für die Sprecher; gleichzeitig erwartet rund
19–20 Minuten (noch zu messen). Ein Platz hält dann beide Modelle zugleich, rund 4,6 + 2 GiB:
drei Plätze kämen über die 18 GiB, deshalb ist es aus und gehört zu zwei Plätzen (z. B. 2 × 9
Threads). Schlägt der Text fehl, sind die Sprecher schon einmal gerechnet; der Zwischenstand
hält nur den Text.

Messung auf dem RWTH-Server am 2026-12-12 (eigene Testcontainer neben dem laufenden Dienst,
`--network=none`, 6 CPUs, `nice 15`; ein korrigiertes Interview mit zwei Stimmen, 17 min,
2.031 Wörter; die Korrektur entstand aus dem Entwurf von large-v3-turbo und begünstigt ihn):

| | bisher (large-v3-turbo, WhisperX) | „Genau“ (2B) |
|---|---:|---:|
| WER gegen die Korrektur | 10,49 % | 12,41 % (verbatim), 11,08 % (clean) |
| WER ohne Füllwörter und Wortdopplungen | 10,52 % | 11,12 % (verbatim), 11,07 % (clean) |
| Transkription | 1.185 s | 493 s |
| Alignment | 687 s | entfällt (Wortzeitmarken von CrispASR) |
| Sprecherzuordnung (Segmentierung Batch 1) | 863 s | 1.149 s |
| Gesamt | 2.766 s (2,66 × Echtzeit) | 1.649 s (1,59 × Echtzeit) |
| Speicherspitze der cgroup | 2,91 GiB | 3,72 GiB |
| Sprecher gefunden, Wörter mit richtigem Sprecher | 2 von 2, 97,6 % | 2 von 2, 96,6 % |

Die Sprecherzuordnung allein (12-min-Hörbuch, je zwei Läufe) braucht mit pyannote 4.0.7 und
torch 2.8 714 und 740 s, mit 4.2.0 und torch 2.15 726 und 767 s: rund 3 % mehr bei 4–6 %
Streuung zwischen gleichen Läufen. Der größere Abstand im Interview kam vermutlich aus der Last des
Servers zu der Zeit, nicht aus den Versionen. Die Segmentierung nimmt seitdem 32 Fenster auf einmal
(`pipeline.SEGMENTATION_BATCH`): 679 s statt 747 s, dieselben Abschnitte. Beim Embedding bringt
eine größere Batchgröße nichts (je Fenster rund doppelt so lange), es bleibt bei 1.

## Grenzen und Verhalten

| Einstellung | Wert |
|---|---|
| CPU | auf dem RWTH-Server höchstens 18 CPUs: 3 Plätze (`TRANSCRIBE_WORKERS`) mit je 6 Rechenthreads (`TRANSCRIBE_THREADS`, auch für CrispASR `-t`); `nice 15`, CPU-Shares 64 |
| CPU-Befehlssatz | x86-64 mit AVX2, FMA und F16C (das Image ist dafür gebaut, `GGML_NATIVE=OFF`); fehlt einer, startet der Dienst nicht und nennt den Grund |
| Speicher | 18 GiB einschließlich Dateicache für drei Plätze, kein zusätzlicher Swap |
| Host-Speicherdruck | `oom_score_adj=500`: der Kernel bevorzugt den Transkriptionsprozess gegenüber den App-Prozessen |
| Prozesse | höchstens 256 einschließlich Threads |
| Parallelität | `TRANSCRIBE_WORKERS` Aufträge gleichzeitig (Standard 1, compose.yaml 3); höchstens `TRANSCRIBE_MAX_PENDING` offene Aufträge (Standard 8, compose.yaml 16), weitere warten in der App |
| Rechenprozess | je Platz ein eigener Prozess; er lädt die Modelle je Auftrag (CrispASR als Unterprozess, pyannote im Prozess) und wird nach 5 Minuten Leerlauf, 8 Aufträgen, Hostdruck, Fehler, Abbruch oder mehr RSS als `TRANSCRIBE_CACHE_MB` (Standard 3072, compose.yaml 4096) beendet |
| Dateien | höchstens 400 MiB und 3 Stunden pro Aufnahmeteil (`TRANSCRIBE_MAX_SECONDS`, Standard 10800) |
| Hostschutz | kein neuer Auftrag bei weniger als 4 GiB verfügbarem Host-RAM, weniger als 2 GiB plus 400 MiB freiem Plattenplatz oder Load über `TRANSCRIBE_MAX_LOAD` (compose.yaml 30) |
| Temporäre Daten | Audio und Arbeitsdateien nach Abschluss/Fehler/Abbruch entfernt; offene Aufträge nach 24 h, Ergebnisse nach 1 h |

`TRANSCRIBE_KEEP_WEIGHTS` wird noch gelesen, bewirkt aber nichts mehr: es gibt keine im Prozess
gehaltenen Transkriptionsgewichte.

Bei Hostdruck wird der Rechenprozess beendet und der Auftrag wieder eingereiht. Abgeschlossene
Phasen werden je Auftrag atomar als JSON-Zwischenstand (höchstens 16 MiB, Rechte 0600)
gesichert; derselbe Auftrag setzt nach Neustart ab der letzten abgeschlossenen Phase fort, wenn
Auftrag, Modellmanifest, Programmversionen (CrispASR, pyannote.audio, torch) und Threadzahl
übereinstimmen. Ein allgemeiner Fehler mit Zwischenstand wird einmal wiederholt; Speicher-,
Dauer- und Zeitlimits nicht. Speichermangel (gemeldeter Allokationsfehler, beendetes CrispASR
mit Code 137/-9 oder ein OOM-Ereignis der cgroup) meldet die App mit dem Hinweis auf „Schnell“
oder kürzere Aufnahmeteile.

Modelle sind schreibgeschützt; Audio, Warteschlange und Spool liegen im privaten Volume
`transcribe-jobs` (Docker-Name `askurious_whisper-jobs`). Dieses Volume enthält Forschungsdaten und gehört nicht in Modellarchive oder
langfristige Backups.

Die Interviewliste zeigt Warteplatz, Phase und fertige Teile und aktualisiert sich alle fünf
Sekunden. Vor jedem Start lässt sich „Genau“ oder „Schnell“ wählen; die Wahl gilt je Interview.
Ein Wechsel startet die generierten Teile neu; korrigierter Text bleibt erhalten. Sprecherlabels
wie `P1-S1` bezeichnen Stimme 1 in Aufnahmeteil 1, keine Personen; Forschende prüfen sie.

## Sicherheitsprüfung

Stand 2026-12-12: OSV meldet für keines der festgelegten Pakete (`requirements.txt`,
`requirements-cpu.txt`, alle mit SHA-256) einen bekannten Befund; `osv-accepted.txt` ist leer.
Mit dem Wechsel entfallen transformers, faster-whisper, CTranslate2, NLTK und av ganz; PyTorch
ist von 2.8 auf 2.15 angehoben, huggingface-hub auf 2.7. Damit sind die 20 bis dahin
angenommenen Kennungen (PyTorch 2.8, Transformers 4.57) behoben. Die wöchentliche Prüfung
(maintenance.sh) meldet jede neue Kennung.

CrispASR ist eine C++-Anwendung (MIT) mit ggml. Sie wird im Image aus dem Tag v0.8.57 gebaut;
der Build prüft Commit `328e046a018610c4ac0354b1cc0d6fe2a9694f8e` und den ggml-Commit
`1c9bc9943061adb75142f0b1385f779c76379539`. Abgeschaltet sind HTTP-Client (`CRISPASR_CURL=OFF`),
Server, FFmpeg- und SDL2-Anbindung; im Laufzeit-Image gibt es weder curl noch wget, so dass auch
der automatische Modell-Download von CrispASR nichts erreicht. CrispASR liest nur die GGUF-Datei
des Manifests und die WAV-Datei des Auftrags. Die GGUF-Dateien entstehen mit `prepare.py` auf dem
eigenen Server aus den offiziellen Gewichten (keine GGUF-Dateien Dritter); geprüft werden die
SHA-256 der Quelldateien und danach jede Datei des Volumes gegen `manifest.json` bei jedem Start
(`integrity.py`). Der Konverter liest nur `config.json`, Tokenizer und Safetensors; kein Code des
Modell-Repositorys läuft.

Diese Beurteilung gilt für die beschriebene isolierte Laufzeit. Ein Modell- oder
Bibliothekswechsel oder eine Erweiterung der API erfordert eine neue Prüfung.

## Vor einer Aktivierung

Im Verzeichnis `deploy/docker` zunächst das Image bauen, getrennt vom laufenden Stack und mit
Grenzen. Der erste Schritt kompiliert CrispASR (einige Minuten).

```sh
bash transcribe/build.sh
```

`build.sh` baut mit `DOCKER_BUILDKIT=0 docker build --cpu-quota=600000 --cpu-period=100000
--cpu-shares=64 --memory=8g --memory-swap=8g --force-rm --build-arg BUILD_JOBS=6` unter dem Namen,
den `compose.yaml` nennt, und versieht das Image mit dem Fingerabdruck seiner Quellen
(`source-hash.sh`, Label `askurious.transcribe.source`). Vor jedem Neustart prüft `restart.sh` mit
`check-image.sh`, ob das Image zu diesem Code gehört und mit dieser `compose.yaml` startet (in einem
eigenen Container neben dem laufenden Dienst, `preflight()` in `__main__.py`), und bricht sonst ab,
bevor etwas neu startet; `TRANSCRIBE_BUILD=1` baut ein veraltetes Image beim Deploy selbst neu.
Nach jeder Änderung an den Dateien des Images also neu bauen (Deploy 2026-12-12).

Die Community-1-Dateien müssen zuvor im eigenen Hugging-Face-Konto rechtmäßig heruntergeladen
worden sein: `config.yaml`, `embedding/pytorch_model.bin`, `segmentation/pytorch_model.bin`,
`plda/plda.npz` und `plda/xvec_transform.npz` aus Revision
`3533c8cf8e369892e6b79ff1bf80f7b0286a54ee`; deren SHA-256 werden geprüft. Zugangstoken gehören
weder in das Image noch in die App. Die Cohere-Modelle sind frei zugänglich und brauchen kein Token.

Die Modelle in einen **neuen** Ordner vorbereiten: der Dienst lehnt Dateien ab, die nicht im
Manifest stehen, und `prepare.py` schreibt nicht in einen gefüllten Ordner. Der Schritt braucht
**einmalig Internet**, rund 12 GB Plattenplatz während der Umwandlung (am Ende rund 3 GB) und
eine Speichergrenze von 14 GiB (damit lokal geprüft); nicht neben laufenden Transkriptionen starten.

```sh
models="$HOME/askurious-transcribe-models"
mkdir -p "$models"
docker run --rm --cpus=6 --cpu-shares=64 --memory=14g --memory-swap=14g \
  --pids-limit=256 --user "$(id -u):$(id -g)" \
  -v "$models:/models" -v "$AUTHORISED_PYANNOTE_DIR:/authorised:ro" \
  -e TMPDIR=/models/.cache --entrypoint nice askurious-transcribe:cohere2-1 \
  -n 15 python -m transcribe_service.prepare --pyannote-dir /authorised
```

`prepare.py` lädt beide Cohere-Modelle in festen Revisionen
(`CohereLabs/cohere-transcribe-2.0` `e317dfd3…`, `-nano` `bb5db01c…`), prüft ihre SHA-256,
wandelt sie mit dem Konverter von CrispASR in GGUF F16 und quantisiert auf Q8_0. `manifest.json`
nennt Dateien, Hashes, Revisionen, Quell-Hashes, CrispASR-Version, Sprachen und Lizenzen.

Anschließend in der geschützten Server-`.env`:

```dotenv
COMPOSE_PROFILES=transcribe         # vorhandene Profile beibehalten
TRANSCRIBE_URL=http://transcribe:8091
TRANSCRIBE_TOKEN=<zufälliger Schlüssel mit mindestens 32 Zeichen>
TRANSCRIBE_JOBS=1
TRANSCRIBE_MODEL=cohere-2b             # large-v3-turbo wirkt gleich
TRANSCRIBE_MODELS_DIR=/home/<nutzer>/askurious-transcribe-models
TRANSCRIBE_ALIGN=1
TRANSCRIBE_DIARIZE=1
TRANSCRIBE_CANCEL_URL=http://researcher:8000/guide/internal/transcribe/cancel
TRANSCRIBE_TIMEOUT=21600
```

Fehlt `TRANSCRIBE_MODEL`, gilt „Genau“. Zum Abschalten `TRANSCRIBE_JOBS=0`, `transcribe` (oder
`whisper`) aus `COMPOSE_PROFILES` entfernen und den Dienst stoppen. Auf dem RWTH-Server sind der
frühere Modellordner und die WhisperX-Images seit 2026-12-12 gelöscht; ein Rückweg bräuchte
einen Neubau aus einem älteren Commit und neu vorbereitete Modelle.

Nur der Researcher-Container ist im Netz `transcribe-net` und hat `TRANSCRIBE_TOKEN`. Housekeeping und
Teilnahme-Container erreichen den Dienst über die internen Relais `…/transcribe/cancel` und
`…/transcribe/resume` des Forschenden-Containers; nginx sperrt sie nach außen. Vor dem regulären
Restart Compose mit den aktiven Isolation-Overlays prüfen, den Dienst separat starten,
Healthcheck abwarten und eine Testdatei durch die vollständige Pipeline schicken.

## API

Alle Daten-Endpunkte erfordern `Authorization: Bearer <TRANSCRIBE_TOKEN>`. `GET /healthz` prüft den
Queue-Worker. `GET /v1/status` liefert Betriebszustand und Queue-Zähler. `POST /v1/jobs` nimmt
Multipart-Felder `file`, `model`, `language`, `prompt`, `align`, `diarize` an und liefert
`202 {id}`; `GET /v1/jobs/{id}` liefert Status, Phase, Restzeitschätzung und bei `done` das
Ergebnis; `DELETE /v1/jobs/{id}` verwirft Auftrag und Daten. Die synchrone Route
`/v1/audio/transcriptions` bleibt für Kompatibilität. Höchstens zwei Upload-Anfragen gleichzeitig.

Die Restzeit wird je Phase aus geglätteten Sekunden pro Audiosekunde je Modell, Sprache,
Optionen und Threadzahl geschätzt; ohne eigene Messungen gelten Vorgaben aus der Messung oben
(`estimates.py`). Die Werte enthalten keine Auftragskennungen, Prompts, Audio oder Transkripte.

Die öffentliche Statusseite zeigt den Dienst als deaktiviert, betriebsbereit, beschäftigt oder
nicht erreichbar; Administration > Server zeigt CPU und RAM gegen die Grenzen von compose.yaml.

## Prüfung des Images

Der lokale Test und der Vergleich auf dem Server stehen oben unter „Messwerte“. Auf dem Server
lag das Image neben dem laufenden, die Modelle in einem eigenen Ordner; die GGUF-Dateien kamen
bytegleich vom Rechner der Messung (SHA-256 wie oben), Community-1 aus den vorhandenen Dateien.
