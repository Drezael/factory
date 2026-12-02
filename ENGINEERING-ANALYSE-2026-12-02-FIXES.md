# Engineering-Analyse vom 02.12.2026 – Implementierung und Verifikation

## Ausgangsstand und Ergebnis

- Analysierter Commit und tatsächlicher Implementierungs-Ausgangsstand:
  `e7747ac4badd06360adb1e980c911a5ecd255ea2`, Branch `main`.
- Umsetzung: 02.12.2026. Zu Beginn keine lokalen Änderungen vorhanden.
- Alle sechs Findings waren auf diesem Stand reproduzierbar.
- Der finale Quellstand ist der Commit, der diesen Bericht enthält. Die
  SHA-256-Werte der relevanten Quellen stehen in
  [verification.json](release-inventory/engineering-20261202/verification.json).
  Eine Selbstreferenz auf den eigenen Commit-Hash wird vermieden.
- EA-001 bis EA-006: **FIXED_AND_VERIFIED** innerhalb des nachfolgend
  dokumentierten synthetischen und isolierten Prüfumfangs.
- Keine produktive Bereitstellung, kein Push/Merge, keine Änderung bestehender
  Profile oder produktiver Daten und keine realen Modellstarts/Providerabfragen.
- **Keine Produktionsfreigabe:** Die neue Sicherheitsprüfung blockiert korrekt
  einen bestehenden npm-`tar`-High-Befund in allen drei Worker-Images.

## EA-001 – Persistenter Auftragsabbruch

**Ursache:** Der bisherige allgemeine Cancel-Pfad stoppte laufende Container,
traf aber keine universelle persistente Entscheidung vor `resume_job()`.
Ein Container im Zustand `created` konnte nach Wiederholung gestartet werden.
Checkout-spezifische In-Memory-Zustände deckten Recovery und Retention nicht ab.

**Korrektur:** Separate vertrauenswürdige Abbruchdatensätze unter
`.factory-cancellations/<job_id>.json`, gebunden an Job-ID, Run-ID und
Request-Fingerprint. Die Entscheidung wird über eine exklusive temporäre Datei,
Datei-fsync, atomaren Replace und Verzeichnis-fsync gespeichert, bevor ein
Abbruch bestätigt wird. Workspace-Metadaten verwenden denselben dauerhaften
Schreibmechanismus. Alte `preparation_cancelled`-Datensätze werden beim Lesen
konservativ migriert. Beschädigte Abbruchdaten führen zur Startverweigerung.

`cancel_job()`, `assert_not_cancelled()` und `cleanup_cancelled()` vereinheitlichen
Checkout-, Pending- und Modellzustände. Cancel und tatsächlicher Start werden
unter `CREATE_LOCK` geordnet. Kurze Helper-Erzeugung/Start-Übergänge liegen unter
der Sperre; das lange Checkout-Polling bleibt außerhalb. Eine erfolgreiche
Abbruchentscheidung kann deshalb nicht von einer verspäteten Helper-Erzeugung
überholt werden. Die Prüfung erfolgt vor Resume und unmittelbar vor Start.
Erzeugte Container werden entfernt, laufende gestoppt, pausierte zunächst
entpausiert; Seeds und Checkout-Helfer werden bereinigt. Abgeschlossene Ergebnisse
bleiben entsprechend der bisherigen Retention erhalten und werden nicht erneut
ausgeführt. Startup-Recovery und Sweeper führen ausstehende Bereinigung fort.
Verlorene Docker-Antworten werden anhand deterministischer Identität behandelt.

**Aufbewahrung:** Abbruchmarkierungen verfallen **nicht automatisch**. DELETE,
Acknowledgement, Quarantäne und Workspace-Retention entfernen sie nicht. Backup
und Restore müssen den ganzen Manager-Bestand einschließlich dieses Ordners
umfassen. Bewusste externe Löschung/Zurücksetzen dieses Bestands beendet die
persistente Garantie und gehört nicht zu einem normalen Retry. Neue Arbeit
benötigt eine neue Run-ID. Ein Abbruch nach Abschluss markiert den Dispatch als
nicht erneut ausführbar, erhält aber dessen bisherigen Abschlussstatus.

**Schnittstellen:** Der vorhandene Cancel-Endpunkt akzeptiert sowohl leeres
POST wie bisher durch n8n als auch `{}`; andere Inhalte und Chunked-Encoding
werden abgewiesen. `failed` bleibt als kompatibler Pipeline-Zustand erhalten,
zusätzlich werden `cancelled`/`cancellation_recorded` ausgewiesen.

**Tests:** `Lifecycle`, `CancellationRegression`, `CancelHTTPCompatibility`,
`AdditionalLifecycleBoundaries` in `tests/test_engineering_20261202.py` prüfen Created,
laufend/pausiert/abgeschlossen, Checkout/Erzeugung, beide konkurrierenden
Start-/Cancel-Reihenfolgen, verlorene Create-/Start-Antworten, Persistenzfehler,
mehrfachen Abbruch, neue Managerinstanz, Retention/Ack/Delete, Sweeper, unabhängige
Jobs und reguläre Retries. Bestehende Manager-/Recovery-Tests bleiben erhalten.
Der isolierte reale Docker-Test prüft außerdem HTTP-Cancel eines Created-Stubs,
Seed-/Workspace-Löschung, DELETE, SIGKILL/Neustart des **neuen Testmanagers** und
Retry: HTTP 409, kein Modellstart. Ergebnis: erfolgreich.

**Auswirkungen/Grenzen:** Einmalige kleine dauerhafte Metadatendatei pro
abgebrochenem Dispatch; kein automatisches Ledger-Pruning. Die Garantie setzt
Bestandserhalt auf dem persistenten Host-Dateisystem voraus, keinen vollständigen
Host-Reboot-/Restore-Nachweis. Status: **FIXED_AND_VERIFIED**.

## EA-003 – Unveränderliche Codex-Imagebindung

**Ursache:** Das Credential-Policy-Label wurde an einem Tag geprüft, der Tag
anschließend aber erneut zur Containererzeugung verwendet.

**Korrektur:** `codex_worker_image()` validiert Image-Metadaten, SHA-256-ID und
`factory.codex.credential-policy=deny-auth-v1`. Nur diese unveränderliche ID wird
an Docker übergeben. Dispatch-Metadaten speichern `codex_image_id`; Container
tragen `factory.codex_image`. Checkout-Helfer, Modellcontainer und Wiederaufnahme
werden mit `verify_codex_dispatch_image()` gegen tatsächliche Docker-Image-ID,
Run-ID, Fingerprint und Sicherheitsentscheidung geprüft. Auch Codex-Smokes und
Kontingentcontainer verwenden geprüfte IDs. Bei Probes wird das tatsächliche
Image vor Start geprüft und ein verlorenes Create-Ergebnis per Namen bereinigt.

**Update-Verhalten:** Ein Tagwechsel während Vorbereitung wechselt das Image
nicht: Ein Dispatch verwendet exakt die ursprünglich geprüfte, weiterhin
vorhandene ID. Diese ID und Policy werden vor Start erneut geprüft. Bei
Abweichung oder gelöschtem Image erfolgt Bereinigung mit erhaltenem Dispatch
für einen kontrollierten Retry. Alte Pending-Codex-Container ohne belastbare
Bindung werden nicht gestartet; sie müssen neu vorbereitet werden.

**Tests:** `Lifecycle`, `ImageRegression`, `ProbeImageBinding`,
`AdditionalLifecycleBoundaries` prüfen fehlende/falsche Policy, ungültige Metadaten/ID,
Tagwechsel an mehreren Vorbereitungsgrenzen, falsches tatsächliches Image,
gelöschtes Image, Resume nach neuem Managerimport, kontrollierten Retry und
Cleanup. Die reale Credential-Canary mit synthetischen Tokens prüft alle fünf
Leserrollen gegen den tatsächlich gebauten Codex-Client; kein externer
Modellaufruf. Alle drei Worker-Smokes bestehen. Claude-Bindungsregressionen
bestehen unverändert.

**Auswirkungen/Grenzen:** Keine neue Credential-Freigabe, keine Privilegien-
oder Sandbox-Erweiterung. Ein bewusst gelöschtes geprüftes Image erfordert neue
Vorbereitung. Status: **FIXED_AND_VERIFIED**.

## EA-002 – Strikter Codex-Kontingentvertrag

**Ursache:** Ungültige Fenster wurden mit `continue` übersprungen; ein gültiges
Restfenster konnte anschließend den Gesamtstatus `available` begründen.
Der Manager übernahm Codex-Ergebnisse ohne eigenständige Vertragsvalidierung.

**Vertragsnachweis:** Schema offline mit dem tatsächlich gepinnten Codex
**0.172.0** über `app-server generate-json-schema` erzeugt. Die relevanten
Definitionen und die Prüfsumme des Gesamtschemas liegen in
`tests/fixtures/codex-usage/contract.json`. `rateLimits` ist erforderlich;
`rateLimitsByLimitId` optional/nullable. `primary` und `secondary` sowie
Fensterdauer/Reset sind optional/nullable; vorhandenes `usedPercent` ist ein
Integer. Diese optionalen Felder werden nicht erfunden oder als Pflichtfelder
umgedeutet. Zulässige `rateLimitReachedType`-Enumwerte stammen aus diesem Schema.

**Korrektur:** Gemeinsame, providerbezogene `manager/codex_usage.py` prüft die
rohen Antworten und unabhängig das normalisierte Worker-Ergebnis. Vorhandene
ungültige Fenster verwerfen die Messung. Prozentwerte, Summen, numerische Typen,
Zeitstempel, Dauer, konfigurierte Buckets, konkurrierende Darstellungen und
explizite Provider-Sperren werden geprüft. Der Manager leitet Status und Reserve
aus validierten Einzelwerten neu ab; ein manipulierter Gesamtstatus reicht nicht.
Mehrdeutige Duplicate-Keys, NaN/Infinity, übergroße oder zu tiefe JSON-Daten und
überlange/überzählige App-Server-Zeilen werden an beiden Grenzen abgewiesen.
Keine Providerantworten oder persönliche Daten werden in Fehlergründe kopiert.

Der Adapter sendet ausschließlich `initialize`, `initialized` und
`account/rateLimits/read`. Keine Inferenz, keine Credit-Aktivierung, kein
undokumentierter Endpunkt. Fehlerhafte Vertragsdaten sind `unknown` mit
`contract_safe=false` und auch bei `UNKNOWN_POLICY=allow` gesperrt. Legitimes
Nichtwissen (z. B. Timeout oder keine gemeldeten Fenster) kann die bestehende
Codex-Unknown-Policy nur mit gültigem, frischem Envelope nutzen. Explizite
Provider-Sperren bleiben gesperrt. Claude bleibt unabhängig strikt fail-closed;
Gemini-Normalisierung wurde nicht verändert.

**Tests:** `QuotaContract`, `StrictCodex`, `CodexTransport`,
`DuplicateContract`, `FinalAdmissionCoverage` prüfen beide Fenster, optionale
Null-/Fehlfelder, fehlende Buckets, Konflikte, alle geforderten numerischen
Fehltypen/Grenzwerte, explizite Sperren, Reservegrenzen, manipulierte Ergebnisse,
Größe/Tiefe, Duplicate-Keys, sichere/unsichere Unknown-Zustände und echte
JSON-RPC-Methodenfolge mit synthetischem Subprozess. Bestehende Codex-Fixtures
wurden an den tatsächlichen gepinnten Vertrag angepasst; keine Abschwächung
bestehender Sicherheitsbehauptungen. Ergebnis: erfolgreich.

**Auswirkungen/Grenzen:** Alte Codex-Probe-Ergebnisse ohne neuen Vertrag sind
bis zur nächsten Kontingentmessung nicht sicher freigabefähig. Keine Änderung
an Logins, Abonnements oder Auto-Rotation. Status: **FIXED_AND_VERIFIED**.

## EA-006 – Zeitliche Codex-Startfreigabe

**Ursache:** Container-Erstellungsalter ersetzte den Messzeitpunkt; relevante
Reset-Grenzen und die Zeit nach blockierenden Vorbereitungen fehlten.

**Korrektur:** `checked_at` wird unabhängig validiert und gegen Beginn der
Statusabfrage, erlaubte Messdauer und aktuelle Zeit plausibilisiert. Frische
richtet sich nach `FACTORY_LIMIT_REFRESH_SEC`, nicht nach einer festen Konstante.
Jeder gemeldete relevante Reset mit `resets_at <= now` invalidiert die Messung.
Optionale fehlende Reset-Werte werden nicht erfunden. Login-Generation,
Provider/Profil und tatsächliche Probe-Identität werden bei Ergebnisübernahme
sowie bei der Snapshot- und Startentscheidung erneut geprüft.

`final_model_start()` wird für regulären Start und Resume verwendet. Nach
Image-/Docker-/Probe-I/O sowie der letzten Loginprüfung wird eine **neue** Zeit
unmittelbar vor Docker-Start verwendet. Abgelaufene/unsichere Messungen verwerfen
den noch nicht gestarteten Container samt temporären Ressourcen; die
Dispatch-Identität bleibt für einen Retry mit neuer gültiger Messung erhalten.
Ein laufender/abgeschlossener Container wird nicht nochmals gestartet.
Deaktivierte Kontingentüberwachung bleibt deaktiviert.

**Tests:** `CodexTime` und die EA-006-Reproduktion prüfen TTL aus
Konfiguration, gültig/abgelaufen/ungültig/zukünftig, mehrere Fenster, Reset vor/
gleich/nach jetzt, Ablauf während Checkout, Docker-I/O, Probe-I/O und letzter
Loginprüfung, abgelaufenes Resume, neue gültige Messung, Loginwechsel und
Unknown-Allow-/Disabled-Verhalten mit kontrollierter Uhr. Bestehende Claude-
Start- und Zeitregressionen bestehen. Ergebnis: erfolgreich.

**Auswirkungen/Grenzen:** Kontingentmessungen reservieren keine zukünftige
Providerkapazität. Die Prüfung linearisiert die lokale Freigabe am Docker-
Startaufruf; die Ausführungsgeschwindigkeit der externen Docker-Engine und
spätere Provideränderungen liegen außerhalb dieser Messgarantie.
Status: **FIXED_AND_VERIFIED**.

## EA-004 – Vollständige Release-Inventare

**Ursache:** Eine leere Schleife über `images.tsv` konnte null ungelöste
Befunde melden; fehlende erwartete Komponenten waren nicht unabhängig bekannt.

**Korrektur:** `release_inventory_contract.py` definiert den vertrauenswürdigen
Release-Umfang der sieben Komponenten und neun Service-Zuordnungen. Manifest,
Header, Pflichtspalten, Referenzen, IDs, Plattformen, Duplikate und Konflikte
werden vor Bewertung validiert. Alle benötigten SPDX-/Scannerberichte müssen
vorhanden, strukturell gültig und an die konkrete Image-ID gebunden sein.
Gemeinsam genutzte IDs bei verschiedenen Referenzen bleiben erlaubt.

Standard ist `--scope full`; eine Teilprüfung verlangt `--scope partial` und
explizite `--component NAME=REFERENCE`. Die erwartete Menge stammt nicht aus dem
zu prüfenden Manifest. Teilprüfungen werden in JSON ausdrücklich ausgewiesen
und können nicht als vollständiger Runtime-/Release-Nachweis verwendet werden.
`release-audit.py`, `release-runtime.py`, `release-inventory.sh` und die
Release-Startprüfung in `factory.sh` verwenden denselben Vertrag. Die
Inventarerstellung verlangt einen neuen Ausgabeordner. Die Schwachstellenpolicy
und bestehenden eng gebundenen Quellkorrektur-Nachweise bleiben erhalten.

**Migration:** Vollständig ID-gebundene bestehende Inventare bleiben nutzbar.
Historische tagbasierte synthetische Scanner-IDs ohne sichere Korrelation werden
nicht nachträglich als geprüft angenommen; dafür ist ein neuer Scan in neuem
Verzeichnis erforderlich. Historische Berichte werden nicht überschrieben.
Linux amd64/arm64 werden vom Manifest unterstützt; neu gebaut wurde hier amd64.

**Tests:** `ReleaseContract`, `InventoryRegression`, `RuntimeScopeRegression`,
`ScannerFormats` und bestehende `test_release_security.py` prüfen alle geforderten
Manifest-/Berichtsfehler, vollständigen und partiellen Umfang, gemeinsame IDs,
Provider-Fix-/Critical-Policy sowie gültige alte Quellkorrekturen. Das historische
vollständige Inventar wurde zusätzlich mit dem neuen Auditor/Runtime-Vertrag
geprüft; die neue Vier-Image-Teilprüfung bleibt korrekt an ihrer Paketpolicy
blockiert. Ergebnis der Finding-Regressionsprüfungen: erfolgreich.

**Auswirkungen/Grenzen:** Strengere fail-closed Annahme historischer ungebundener
Berichte ist beabsichtigt; kein stilles Vertrauensupgrade. Die vier neuen
Entwicklungsimages stellen kein vollständiges Sieben-Image-Release dar.
Status: **FIXED_AND_VERIFIED**.

## EA-005 – Tatsächliche Runtime-Nachweise

**Ursache:** `verified_runtime_hashes` spiegelte den Eingabeparameter `verify`,
auch wenn ohne Remediation-Nachweis keine Datei geprüft worden war.

**Korrektur:** Angeforderter Modus, Umfang und tatsächliche Prüfungen sind
getrennt. Bei `--verify` werden ID und Plattform **jedes** Images geprüft,
auch ohne Remediation-Dateien. Pro Image werden Identitäts-, Plattform-,
Dateihash-, Remediation- und Security-Status ausgegeben. Nicht erforderliche
Dateiprüfungen sind `not_applicable`, ausstehende Prüfungen `not_run`, konkrete
Ergebnisse `passed` oder `failed`. Fehlerausgaben behalten bereits ausgeführte
und noch nicht ausgeführte Einzelprüfungen und liefern Exitcode 1.

Vorgeschriebene Dateien werden vollständig geprüft und gezählt. Der kompatible
Boolesche Wert `verified_runtime_hashes` ist nur nach tatsächlich geprüften
Dateien wahr; die Einzelresultate und `verified_files` sind maßgeblich. Alle
internen Aufrufer erhalten unverändert einen Fehler bei notwendiger fehlgeschlagener
Prüfung. Das Teilinventar und dessen maschinenlesbares Ergebnis sind deutlich
als `partial` gekennzeichnet, selbst wenn andere Prüfungen erfolgreich waren.

**Tests:** `RuntimeVerification` und `StrictInventoryJSON` prüfen
fehlenden Verify-Modus, fehlende/nicht erforderliche Nachweise, gemischte Images,
ID-/Plattformabweichung, fehlendes Image, Docker-Fehler, fehlende Datei/falschen
Hash, teilweise Ausführung und maschinenlesbare negative Policy-Ergebnisse.
Zusätzlich tatsächliche Offline-Runtime-Prüfung aller vier neuen Image-IDs und
Plattformen sowie der zwölf vorgeschriebenen Worker-Dateihashes; der Manager hat
keine Remediation-Dateipflicht und wird korrekt als `not_applicable` ausgewiesen.
Ergebnis: erfolgreich; aktuelle Package-Policy bleibt separat fehlgeschlagen.

**Auswirkungen/Grenzen:** Kein globaler Hash-Erfolg für Images ohne Hashpflicht.
Verbraucher müssen bei Detailaussagen die Einzelstatus auswerten. Status:
**FIXED_AND_VERIFIED**.

## Automatisierte Verifikation und Fehlertransparenz

Die detaillierten Ergebnisse und Logs liegen unter
[release-inventory/engineering-20261202/](release-inventory/engineering-20261202/).

| Prüfung | Tatsächliches Ergebnis |
|---|---|
| Ausgangssuite | 248 passed, 8 skipped, 176 erfolgreiche Untertests |
| Sechs Finding-Reproduktionen auf Ausgangscommit | 6 erwartete Fehlschläge; finalen Testcode erneut gegen Git-Archiv ausgeführt |
| Finale vollständige Python-Suite | 302 passed, 8 skipped, 280 erfolgreiche Untertests |
| PostgreSQL isoliert | 9 passed; deckt die 8 zuvor übersprungenen Datenbankfälle plus einen überlappenden Test ab |
| Shell-Skripte | 5 erfolgreich |
| Node.js-Claude-Tests | 10 passed, 0 failed, 0 skipped |
| Tatsächliches Claude Agent SDK 0.3.332 mit simulierter CLI | erfolgreich; 0 Modellanfragen/-aufrufe, PII entfernt |
| Tatsächlicher Codex-Client/Credential-Canary | erfolgreich, fünf Leserrollen, synthetischer lokaler Server |
| Manager mit tatsächlicher privater Docker-Engine | Cancel/DELETE/SIGKILL/Recovery/Retry erfolgreich, kein Modellstart |
| Worker-Smokes Codex/Claude/Gemini | alle erfolgreich, keine Providerinferenz |
| Langer HTTP-Dispatch mit Fake-Docker | erfolgreich, >31 Sekunden; keine echte Modell-/Docker-Ausführung |
| Bestehende n8n-Runtime-Security-Prüfung | erfolgreich; unverändertes vorhandenes Image |
| Gepinnte Docker-Builds | vier neue amd64-Images, unabhängiger zweiter Build ohne Cache; identische IDs |
| Neue SBOMs/Lizenzinventare/Scans | tatsächlich erzeugt, vier Images, vier ID-gebundene Reportsätze |
| Neuer Security-Gate-Lauf mit Runtime-Verifikation | Exitcode 1: drei bestehende fixbare High-Treffer, **keine Freigabe** |
| Historisches vollständiges Release-Inventar | Format/Audit/ID-/Plattform-/Runtime-Vertrag erfolgreich; kein aktueller SCA-Freibrief |
| Python-/Shell-Syntax, git diff --check | erfolgreich |

Die Python-Suite läuft mit deaktivierten fremden Pytest-Plugins, dediziertem
synthetischem HOME und gesperrtem Docker-Socket. Bestehende Tests werden nicht
entfernt oder deaktiviert. Sicherheitsrelevante Fixtures wurden um echte
Vertragsfelder, korrekte Enumwerte und Image-IDs ergänzt; Checkout-Barrieren
simulieren die lange Polling-Phase außerhalb der kurzen Startsperre.
Anfängliche Fixture-Fehler (fehlende Metadaten/Generation und im isolierten
Runtime-Harness fehlende bereits durch Compose vorgesehene Schreib-Capabilities)
wurden in den Fixtures korrigiert, nicht durch Produkt-Sicherheitsausnahmen.
Der erste Runtime-Fixture-Fehler ist als historischer Nachweis aufbewahrt.
Die finale Runtime verwendet exakt die vorhandenen Manager-Capabilities
`CHOWN` und `DAC_OVERRIDE`, keine zusätzliche Berechtigung.

## Build-, Sicherheits- und Lizenznachweise

Neue Tags: `factory-engineering-{manager,codex,claude,gemini}:locked`, zweite
Builds `:rebuild`. Gepinnter BuildKit v0.34.0 mit Digest
`sha256:b059f8d7226d0b326bc871af489a5dddf65e36af4d20d14251b072974d9ee87c`,
`SOURCE_DATE_EPOCH=1795824000`, `linux/amd64`, normalisierte Zeitstempel,
`--provenance=false`; zweiter Build `--no-cache`. Vorhandene Basisimage-,
CLI-, SDK-, Kryptowerkzeug- und Dependency-Locks bleiben erhalten.

Die IDs und Build-Protokolle stehen im neuen Inventar. Die originalen
Buildlogs sind verlustfrei als `.log.gz` archiviert; `build-log-archive.json`
enthält die Prüfsummen der Originalbytes und Archive. Syft **1.57.2** und
Grype **0.122.1** wurden als verifizierte Offline-Scanner-Binaries mit eigener
Datenbank vom 02.12.2026 verwendet; keine Docker-Socket-Freigabe an Scanner.
Dies ist im Nachweis ausdrücklich von der in `release-inventory.sh` weiterhin
gepinnten Scanner-Image-Version unterschieden. SPDX, Raw-Grype-Berichte,
Image-Archive-Identität und extrahierte Lizenztexte sind pro tatsächlicher ID
enthalten. Bestehende Curl-Quellkorrektur-Nachweise wurden nur übernommen,
nachdem die betroffenen Binärdateihashes im neuen Image exakt übereinstimmten.
Keine neue Accepted-Risk-Ausnahme, kein Ausblenden von Rohbefunden.

**Verbleibender Paketbefund:** `GHSA-25mm-r35j-6hgm`, npm `tar` **7.5.22**,
High, Herstellerfix **8.0.0**, jeweils Codex/Claude/Gemini. Derselbe Bestand
ist in den bisherigen Worker-SBOMs nachgewiesen. Der Herstellerhinweis wurde
separat abgeglichen; siehe `tar-advisory.json`. Eine solche Hauptversions-
Abhängigkeitsänderung wurde außerhalb dieses Findings-Auftrags nicht vorgenommen.
Die bestehende Policy verweigert korrekt die Freigabe. Die vier Image- und
Plattformprüfungen sowie die erforderlichen Dateiprüfungen sind dennoch einzeln
als tatsächlich durchgeführt nachvollziehbar. Historische Root-Inventare wurden
nicht umgeschrieben, um neue oder alte Befunde zu verbergen.

## Nicht ausgeführte Prüfungen und weitere Abnahme

- Keine reale End-to-End-Modellpipeline und keine neue echte Codex-/Claude-/Gemini-
  Anfrage. Die separate reale Systemabnahme bleibt offen.
- Kein vollständiger Host-Neustart und kein vollständiger Stack-Restore.
  Getestet wurde der gezielte Crash/Neustart nur des neu erzeugten Testmanagers.
- Kein neuer arm64-Build/Smoke; Plattformvalidation dafür nur synthetisch.
- Registry, n8n und PostgreSQL wurden nicht neu gebaut: ihre Image-Quellen sind
  durch die Korrekturen nicht verändert. Bestehende Nachweise wurden erhalten;
  PostgreSQL und n8n wurden zusätzlich isoliert beziehungsweise offline geprüft.
- Kein vollständiges neues Sieben-Komponenten-Release-Inventar behauptet.
- Keine produktive Installation der Entwicklungsimages, keine Veröffentlichung.
- Hardwareausfall-/Dateisystem-Durability und ein kompletter Wiederanlauf nach
  Host-Ausfall sind durch Unit-fsync- und Manager-Crash-Tests nicht abschließend
  nachgewiesen. Backup/Restore muss insbesondere den Abbruch-Ledger erhalten.
- Die Bewertung und sichere Nachbesserung verbleibender Paket-Sicherheitsbefunde
  ist eine eigenständige Release-Aufgabe; der aktuelle Security-Gate bleibt rot.

**Empfohlene Reihenfolge:** Den dokumentierten npm-`tar`-Befund gesondert beheben
und vier Images erneut bauen/scannen; danach separat autorisierte reale
End-to-End-Abnahme, vollständigen Host-Wiederanlauf und Stack-Restore durchführen.
Die sechs korrigierten Engineering-Findings allein ergeben keine vollständige
Produktionsfreigabe.

## Geänderte Dateien

Die vollständige Liste einschließlich der Nachweisdokumente steht in
[changed-files.txt](release-inventory/engineering-20261202/changed-files.txt).

### Quellen, Tests und Dokumentation

```text
CHANGELOG.md
ENGINEERING-ANALYSE-2026-12-02-FIXES.md
README.md
THIRD-PARTY.md
factory.sh
manager/Dockerfile
manager/codex_usage.py
manager/server.py
release-audit.py
release-inventory.sh
release-runtime.py
release-security.py
release_inventory_contract.py
tests/check_codex_credentials.py
tests/fixtures/codex-usage/contract.json
tests/test_claude_review.py
tests/test_claude_usage.py
tests/test_engineering_20261202.py
tests/test_limits_monitor.py
tests/test_manager.py
tests/test_pentest_regressions.py
tests/test_release_security.py
tests/test_review_20261201.py
worker/Dockerfile.claude
worker/Dockerfile.codex
worker/Dockerfile.gemini
worker/limits.py
```

Die neuen Inventar-, Scan-, Lizenz-, Test- und Build-Dateien sind einzeln in
`release-inventory/engineering-20261202/changed-files.txt` aufgeführt.

### Tatsächlich gebaute Image-Identitäten

| Komponente | Plattform | Image-ID (beide Builds) |
|---|---|---|
| manager | linux/amd64 | `sha256:75dfb7166ba718e5eb438eb9086504d8a3d88111207b525efdf8c2c80c2529b3` |
| codex | linux/amd64 | `sha256:b9135a269cb3eb9d68915646b67053ecf1314160e104af7362a56c56eaef26ea` |
| claude | linux/amd64 | `sha256:0c2edcfc305407bce72541302a09286d466fd2bad08d8db7045f13a5a04d3894` |
| gemini | linux/amd64 | `sha256:e7598f73927a6abf25054074573d8505e0b07fb72cf69b5a595d8257380d3b02` |

CLI-Stände: Codex 0.172.0, Claude Code 2.1.332 mit Agent SDK 0.3.332,
Gemini 0.71.1. Keine Dependency-Locks geändert.
