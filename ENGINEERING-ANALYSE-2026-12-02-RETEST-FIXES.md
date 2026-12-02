# Engineering-Retest vom 02.12.2026 – Implementierung und Nachweise

## Ausgangsstand und Geltungsbereich

- Analysierter und tatsächlicher Implementierungs-Ausgangscommit:
  `a56c4a9e26fb0c227062fa5656811ea78090f313`, Branch `main`.
- Umsetzung am 02.12.2026; zu Beginn sauberes Arbeitsverzeichnis.
- SEC-001 und EA-007 bis EA-010 auf dem Ausgangsstand bestätigt.
- Finaler Quellstand: Commit, der diesen Bericht enthält; Quell-Prüfsummen und
  tatsächliche Image-Identitäten in `verification.json` im neuen Nachweisverzeichnis.
- Die Abonnements, Loginverfahren, gemeinsamen Profile, zusätzlichen Profile,
  SOPS-/age-Verfahren, Credential-/Tool-/Hook-/MCP-Isolation und Unknown-Policy
  bleiben erhalten. Keine Accountrotation, kein API-Key-Wechsel, keine Modellanfrage.
- Keine produktive Bereitstellung, kein Push/Merge, keine Änderung bestehender
  Profile oder Dienste. Sämtliche Docker-Prüfungen liefen im getrennten Labor.
- Historische Berichte und Inventare wurden nicht überschrieben.

## SEC-001 – npm TAR

**Status: FIXED_AND_VERIFIED.**

**Bestätigte Ursache und Ursprung:** In allen drei Worker-Images stammt
`tar` 7.5.22 aus `/usr/local/lib/node_modules/npm/node_modules/tar`, gebündelt
mit npm 12.2.3. Die Provider-Locks enthalten keine weitere TAR-Abhängigkeit.
Globale npm-Bäume, tatsächliche Paketpfade und SBOMs wurden geprüft. Der neue
vollständige Scan fand dieselbe npm-Instanz zusätzlich in n8n.

**Primärquellen und Auswahl:** Der
[Herstellerhinweis](https://github.com/advisories/GHSA-25mm-r35j-6hgm)
bestätigt den betroffenen Bereich und 8.0.0 als erste korrigierte Version.
Die aktuelle npm-Metadatenabfrage liefert weiterhin 12.2.3 mit `tar: ^7.5.22`.
Ein reguläres übergeordnetes Update steht damit nicht bereit.
[Version 8](https://github.com/isaacs/node-tar/releases/tag/v8.0.0) entfernt
Node-Streams, Callbacks und die `sync`-Option, die npm benötigt. Ein blinder
Major-Override wäre daher inkompatibel. Die vorhandene Source-Fix-Policy erlaubt
stattdessen die exakt nachvollziehbare Übernahme des vollständigen relevanten
Upstream-Fixes.

**Korrektur:** UnpackSync ruft niemals PEND auf und darf deshalb den
asynchronen Pending-Zähler auch bei fehlerhaften Einträgen nicht vermindern.
Der Upstream-Fix überschreibt UNPEND in dieser synchronen Unterklasse mit einer
No-op-Methode. Diese gesamte für das Advisory relevante Korrektur aus Commit
`73b352e0010d6c99794ea7374800816a46d3bdb2` wurde auf beide modularen und beide
gebündelten CommonJS-/ESM-Laufzeitpfade übertragen. Jeder Eingriff setzt exakte
SHA-256-Werte der ursprünglichen vier Dateien voraus. `package.json` weist
`7.5.22+factory.1` als echte Downstream-Version aus. Metadaten und Rohbefunde
bleiben erhalten; keine Scanner-Ausschlüsse oder Severity-Änderungen.

Die Worker verwenden `worker/security/npm-tar/apply.py`; das Node-only-n8n
verwendet `security/n8n/fix-npm-tar.mjs`. Beide erzeugen nachweislich exakt dieselben
fünf korrigierten Runtime-Dateihashes. Upstream-Quelle, Lizenz BlueOak-1.0.0,
Original-/Patchhashes und Regressionstest werden mitgeliefert. Die Security-Policy
bleibt unverändert: nur ein tatsächlicher, exakt Image-/Datei-gebundener Quellfix
wird akzeptiert. Neue negative Policy-Tests verweigern unvollständige Hashlisten,
unpassende Quellnachweise und falsche Paketversionen.

**Dateien:** `worker/Dockerfile.{codex,claude,gemini}`,
`worker/security/npm-tar/*`, `security/n8n/{Dockerfile,fix-npm-tar.mjs}`,
`release-security.py`, neue Regressionen und Inventare.

**Reproduktion und Verifikation:** Der reale ursprüngliche npm-Client mit dem
Originalpaket beendet den Sync-Stream nach einem synthetischen Hardlink auf ein
fehlendes Ziel nicht; der neue Test schlägt erwartungsgemäß fehl. Nach dem Fix
bestehen reguläre und beschädigte Archive über alle vier Einstiegspunkte,
einschließlich normaler asynchroner Dateiextraktion: acht Fälle pro Image.
Zusätzlich echte Offline-Prüfungen von npm pack, lokaler Installation und npm ls,
alle drei CLI-Versionen, drei Worker-Smokes, Codex-Credential-Canary und echter
Claude-SDK-Protokolltest mit simulierter CLI. Keine Providerinferenz.
Alle vier betroffenen TAR-Instanzen sind im aktuellen Gate als nachgewiesener
Quellfix aufgelöst. Raw-Scanner-Matches werden weiterhin ausgeliefert.

**Grenzen:** Kein allgemeiner TAR-8-Port und keine Aussage über beliebige
zukünftige TAR-Advisories. Die gepinnte Quellkorrektur erfordert bei einem
künftigen npm-Update erneute Prüfung; unbekannte Originalbytes brechen den Build ab.

## EA-007 – Containerunabhängige Abbruch-Recovery

**Status: FIXED_AND_VERIFIED.**

**Ursache:** Die bisherige Recovery erreichte Abbrüche hauptsächlich über
Docker-Container. Nach Containerlöschung und Prozessabsturz blieben temporäre
Seeds ohne zeitnahe weitere Bereinigung möglich.

**Korrektur:** Schema 2 des dauerhaften Abbruch-Ledgers speichert Cleanup-Status,
Versuchszähler, Aktualisierungszeit und Retry-Zeit. Ein separater dauerhafter Index
`.factory-cancellation-cleanup/` enthält nur unvollständige Bereinigungen.
Der vollständige Journal-Eintrag wird vor dem Ledger geschrieben; selbst ein
Absturz zwischen diesen Schritten bleibt fail-closed. Dateien werden mit
exklusiver temporärer Datei, fsync, atomarem Replace und Verzeichnis-fsync
aktualisiert. Abbruchentscheidung und Bereinigungsfortschritt bleiben getrennt.

Die Phasen sind `cleanup_pending`, `cleanup_in_progress`, `cleanup_failed` und
`cleanup_completed`; `cancellation_recorded` bezeichnet die davon unabhängige
persistente Entscheidung. `cancellation_recorded` ist zusätzlich als
Kompatibilitäts-Phasenwert anerkannt. Ein erfolgreicher Abschluss wird erst nach
allen erforderlichen Bereinigungen persistiert; erst danach verschwindet der
Indexeintrag. Der Ledger bleibt unbegrenzt bestehen. Fehlgeschlagene oder
unterbrochene Schritte werden idempotent wiederholt. Ein fehlender Container ist
ein erwarteter Endzustand, kein Grund, Seeds liegenzulassen.

Startup migriert alte Version-1-Marker und ältere Checkout-Abbruchmetadaten.
Auch ohne Container werden notwendige Seeds und Workspaces bereinigt. Nach
Startup werden nur die offenen Indexeinträge in fairen Batches von höchstens
128 verarbeitet; vollständige historische Ledger werden nicht in jeder Runde
erneut geprüft. Fehler erhalten begrenzte Cooldowns. Aktive Vorbereitungen,
Cancel und Start bleiben über CREATE_LOCK geordnet. Abgeschlossene Ergebnisse
bleiben den bisherigen Acknowledgement-/Retention-Regeln unterstellt.

Eine zusätzliche Fehlereinjektion schützt einen wichtigen EA-001-Randfall:
Wird ein Docker-Create erst nach bereits abgeschlossenem Cleanup sichtbar,
re-armieren Startup und Sweeper die Bereinigung anhand des tatsächlich
beobachteten aktiven Containers. Ein historischer Completed-Marker darf einen
solchen Container weder starten noch dauerhaft ein Profil blockieren.

**Dateien:** `manager/server.py`, `tests/test_engineering_retest.py`.

**Tests:** SystemExit-Fehlerinjektion vor/nach Container-, Seed- und Workspace-
Löschung sowie vor Completed-Persistierung; Journal-vor-Ledger-Absturz,
containerlose und Legacy-Abbrüche, erneute Recovery, persistente Fehler/Cooldowns,
Completed-Retention, 300 historische Marker ohne erneute Sweeper-Lesezugriffe,
verspätete Docker-Erzeugung. Reale isolierte Docker-Recovery nach SIGKILL prüft
verwaiste Seeds, fehlende Container, beschädigten unabhängigen Marker,
spät erzeugten Container bei Completed-Ledger und Retry HTTP 409. Erfolgreich.

**Aufbewahrung/Grenzen:** Beide versteckten Ordner müssen gesichert und
wiederhergestellt werden. Normale Job-APIs löschen keine Abbruchgarantie.
Bewusste externe Löschung/Ersetzung des persistenten Bestands ist kein normaler
Retry. Vollständiger Host-Reboot und Stack-Restore bleiben separate Abnahmen.

## EA-008 – Erschöpfung vor Unknown

**Status: FIXED_AND_VERIFIED.**

**Ursache:** Die Entscheidung prüfte fehlende Fenster vor vorhandener
Erschöpfung. Das Envelope konnte außerdem Bucket-Daten und bekannte Sperrflags
bei Unknown verwerfen. Ein fensterloser Status ohne die erforderliche
Bucket-Struktur konnte als legitimes Unknown behandelt werden.

**Korrektur:** Nach expliziten Provider-Sperren werden alle vorhandenen validen
Fenster auf erschöpfte oder erreichte Mindestreserve geprüft. Erst danach wird
fehlende optionale Fensterinformation als Unknown eingeordnet. Das Envelope
setzt nur Vertragsdefaults und Messzeit und löscht keine vorhandenen Messwerte
oder Sperrflags. `no_reported_windows` verlangt eine gültige Bucket-Struktur;
nur echte Transport-/Probe-Fehler dürfen ein frisches Unknown ohne Messwerte
begründen. Ein explizites Ordinary-Usage-Verbot kann nicht durch ein
Transport-Unknown verworfen werden.

Der Manager leitet den Status erneut aus validierten Daten ab. Fehlende
konfigurierte Buckets, manipulierte Gesamtstatus und widersprüchliche Daten sind
weiterhin unsicher und auch bei UNKNOWN_POLICY=allow gesperrt. Legitimes
frisches Unknown ohne bekannte Sperre bleibt konfigurierbar. TTL, Reset und
Login-Generation bleiben zusätzliche notwendige Startbedingungen. Claude und
Gemini-Quota-Normalisierung wurden nicht verändert.

**Dateien:** `manager/codex_usage.py`, Regressionen und kopierende Dockerfiles.
`worker/limits.py` und der Manager verwenden bereits diese gemeinsame Logik;
ihre Schnittstellen benötigen keinen parallelen Providerparser.

**Tests:** Vollständige Kombinationen aus verfügbar, erschöpft, Reserve erreicht,
Provider-Sperre, Unknown und ungültig mit beiden Policies und Bucket-Reihenfolgen;
drei überwachte Buckets, beide Fenster, fehlende Pflicht-Buckets, erhaltene
Envelope-Daten, gestrippte Buckets, explizite Sperrflags bei Transportfehler,
Reset-/TTL-Grenzen, unabhängige Manager-Validierung sowie reguläre und
wiederaufgenommene finale Startfreigabe. Frühere EA-002-/EA-006-Tests bleiben grün.

**Grenzen:** Keine Reservierung zukünftiger Providerkapazität. Ein Manager kann
keine tatsächlich nie gelieferten Providerinformationen kryptografisch
rekonstruieren; offensichtliche Vertragsverletzungen werden unabhängig erkannt.

## EA-009 – Unveränderliche Release-Verifikation und Starts

**Status: FIXED_AND_VERIFIED.**

**Ursache:** Nach Tag-Identitätsprüfung wurden Runtime-Prüfungen und der
anschließende Compose-Start erneut über veränderliche Tags ausgeführt.

**Korrektur:** Dateihashes, Python-/Node-/curl-/GraphicsMagick-Prüfungen und alle
Remediation-Ausführungen verwenden ausschließlich die bereits geprüfte SHA-256-ID.
Docker run erhält pull=never und network=none. Fehlende IDs führen zum Fehler,
nicht zu einem Ersatzimage oder Pull.

`release-runtime.py --prepare-release` verlangt ein vollständiges Inventar und
die vollständige Compose-Zuordnung und führt den unveränderten Security-Gate aus.
Das danach erzeugte private temporäre Override enthält für alle neun Services
unveränderliche lokale Image-IDs und pull_policy=never. Die drei Worker-IDs
werden als strikt validierte interne Manager-Konfiguration übergeben.
Alle dynamischen Modelle, Checkout-Helfer, Probes und Smokes verwenden diese
freigegebenen IDs. Der vorbereitende Gate verlangt zusätzlich das am
geprüften Manager-Image vorhandene Label
`factory.release.worker-images-contract=1`. Historische Manager ohne diese
Funktion dürfen die neue Worker-Map nicht stillschweigend ignorieren; ihr
Release-Start wird vor jeder Bereitstellung abgewiesen. Historische Inventare
bleiben für Lese-/Auditprüfungen erhalten. Der Manager prüft sie vor Starts erneut; alte Pending-
Container mit abweichender Release-Identität werden verworfen und kontrolliert
neu vorbereitet. Entwicklungsmodus und reguläre Tag-Konfiguration bleiben erhalten.

Factory startet mit no-build/pull-never und diesem Override, einschließlich
bestehender Datenbank-Migrationsschritte. Danach prüft `--verify-started`
tatsächliche Container-Image-IDs, Vollständigkeit und Zustand. Ein Teilfehler
führt zu einem Fehlerstatus; es erfolgt kein automatisches Löschen persistenter
Daten. Bestehende geprüfte Container können bestehen bleiben; Diagnose und
kontrollierter Retry sind vorgesehen. Teilinventare können keinen vollständigen
Release-Start freigeben. Ein optionaler Image-Präfix wird in allen Aufrufern
konsistent geprüft, nicht aus einem möglicherweise unvollständigen Inventar abgeleitet.

**Dateien:** `manager/server.py`, `manager/Dockerfile`, `factory.sh`, `release-security.py`,
`release-runtime.py`, `release-audit.py`, neue Tests.

**Tests:** Mock-Tagwechsel und ID-/Plattform-/Dateifehler; tatsächliche Bash-
Orchestrierung gegen Fake-Docker für Release-Erfolg, Teilfehler und Entwicklungs-
Buildmodus. Tatsächliches Docker/Compose akzeptiert die SHA-256-Referenzform.
Der isolierte vollständige Compose-Test mit Stub-Einstiegspunkten hängt nach
dem erfolgreichen Gate alle sieben Test-Tags auf ein anderes Image um und
startet trotzdem exakt die geprüften IDs. Wiederholung, fehlender Service,
kontrollierter Retry und Nachkontrolle bestehen. Der echte Testmanager startet
alle drei Worker-Smokes trotz umgehängter Alias-Tags; deren tatsächliche
Docker-Image-IDs werden unabhängig inspiziert.

**Grenzen:** Der Compose-Nachweis nutzt synthetische Einstiegspunkte und keine
produktiven Daten. Ein vollständiger echter Factory-E2E-Stack ist weiterhin eine
separate Abnahme. Host-/Docker-Administratoren bleiben Teil der Vertrauensbasis.

## EA-010 – Auftragsbezogene Metadatenfehler

**Status: FIXED_AND_VERIFIED.**

**Ursache:** cancellation() wurde außerhalb auftragsbezogener Fehlerbehandlung
aufgerufen. Ein einzelner kaputter Marker konnte Startup oder Sweeper abbrechen.

**Korrektur:** Validiert werden JSON, Struktur, Schema, Job-/Run-ID, Fingerprint,
Zeitstempel, Boolean-/Terminalfelder und Cleanup-Status samt Versuchs-/Retry-Werten.
Die Identität wird mit vorhandenen vertrauenswürdigen Dispatch-Metadaten
verglichen. Not-found wird als fehlender Datensatz behandelt; corrupted,
unsupported_version, unreadable und identity_mismatch bleiben unterscheidbare
sichere Fehler. Der Originaldatensatz bleibt erhalten und sperrt Starts.
Die Diagnose protokolliert nur Job-ID und begrenzten Fehlercode, keine Inhalte.

Startup und Sweeper isolieren einzelne Datensätze und fahren mit unabhängigen
Aufträgen fort. Fehlerhafte Einträge bleiben im Recovery-Index, sodass nach
Reparatur und Cooldown erneut geprüft wird. Identische Diagnosen werden begrenzt;
reguläre Fehler besitzen persistente Retry-Zeiten. Globale Speicherprobleme
werden separat erkannt: fehlender Workspace-Bestand, unzugängliche Verzeichnisse
und fehlschlagende Schreib-/fsync-Prüfungen bewirken einen globalen sicheren Stopp.
Nach erfolgreicher erneuter Speicherprüfung kann die Recovery fortgesetzt werden.

**Dateien:** `manager/server.py`, neue Regressionen.

**Tests:** Defektes JSON, Listen/fehlende Felder, unbekannte/Boolean-Schemaversion,
ungültige IDs/Fingerprints/Zeit-/Boolean-/Statuswerte, Identitätskonflikte,
PermissionError, globaler Schreibfehler, begrenzte Logs, reparierter Marker,
gültiger Job hinter einem beschädigten Docker-/Ledger-Eintrag. Der ursprüngliche
Fehler wurde mit zwei Docker-Aufträgen reproduziert, sodass der unabhängige
Cleanup tatsächlich erreichbar wäre. Reales Startup mit beschädigtem fremdem
Marker und dennoch erfolgreicher unabhängiger Recovery wurde geprüft.

**Grenzen:** Beschädigte Daten werden nicht erraten oder automatisch verworfen.
Ein solcher Auftrag bleibt bis zur sachgerechten Reparatur gesperrt. Der gesamte
persistente Bestand muss bei Restore erhalten und richtig eingebunden werden.

## Zusätzlich gefundene und kompatibel korrigierte Security-Befunde

Der erste neue vollständige Scan bestand für die Worker, fand aber in n8n und
PostgreSQL **27 ungelöste priorisierte Treffer: 1 Critical und 26 High**.
Dieser Lauf und seine Rohbefunde sind als Zwischenstand erhalten. Gemäß Auftrag
wurden nur gezielte kompatible Sicherheitskorrekturen ergänzt:

| Komponente/Paket | Tatsächliche Korrektur |
|---|---|
| n8n cross-spawn | 7.0.6 auf 7.1.0, GHSA-ghv9-86vm-4v8m |
| n8n http-proxy-middleware | 3.0.7 auf 3.0.11, GHSA-hvp5-3mrg-q5hg |
| n8n ws | 8.21.1 auf 8.23.0, GHSA-37g9-w4hg-h9qr |
| n8n npm TAR | identischer vollständiger relevanter Source-Fix wie bei den Workern |
| n8n/PostgreSQL libcrypto3 und libssl3 | 3.5.9-r1 auf 3.5.10-r0 |
| PostgreSQL BusyBox, busybox-binsh, ssl_client | 1.37.0-r31 auf 1.37.0-r32 |

Die Herstelleradvisories und die offizielle Alpine-Sicherheitsdatenbank wurden
abgeglichen. Neue npm-Locks und APK-SHA-256-Pins für amd64/arm64 erhalten die
reproduzierbare Erstellung. KI-CLI-/SDK-, n8n- und PostgreSQL-Hauptversionen sowie
Basisimage-Digests bleiben unverändert. Bestehende Zod-/Markdown-/GraphicsMagick-
Nachbesserungen bleiben erhalten. Die neu übernommenen Paketdateien erscheinen
in neuen SBOMs und Lizenzinventaren; keine Metadatenunterdrückung.

Tatsächliche n8n-Prüfungen kontrollieren alle Ersatzinstanzen und Versionen,
Literalargumente bei Spawn, WebSocket Echo/Ping/Pong und HTTP-Proxy-Routen samt
Upgrade/RST außerhalb des Filters. Die bisherigen Zod-CommonJS-/ESM-/Async-
Regressionen und die native n8n-Version bestehen. PostgreSQL-Integration lief
gegen das neu gebaute Candidate-Image mit den aktualisierten Systembibliotheken.
Windows-Laufzeit wurde nicht getestet; die unterstützten Testimages sind Linux.

## Tatsächlich ausgeführte Verifikation

Die maschinenlesbaren Ergebnisse, Befehle und Rohlogs liegen in
`release-inventory/engineering-20261202-retest/`.

- Neuer Ausgangslauf: 302 Python-Tests und 280 Untertests erfolgreich, 8 DB-Skips.
- Vier finale Python-Reproduktionen auf Git-Archiv des Ausgangscommits:
  erwartete Assertion-Fehlschläge. SEC-001 zusätzlich gegen das reale ursprüngliche
  TAR-Paket reproduziert. Weitere negative Randfalltests dokumentieren die
  verschluckten Sperrflags und verspätete Docker-Erzeugung während der Umsetzung.
- Finale vollständige Python-Suite: **339 passed, 8 skipped, 338 Untertests passed**;
  **37 neue Python-Regressionstests**, keine entfernten/deaktivierten Alt-Tests.
- Separate PostgreSQL-Suite: **9 passed**, deckt die acht DB-Skips plus einen
  überlappenden Test ab; neue Wegwerf-Datenbank ohne produktive DSN/Ports.
- Node.js-Claude: **10 passed**; fünf Shell-Testskripte erfolgreich.
- Neue TAR-/npm-/n8n-Laufzeitprüfungen, Codex-Canary für fünf Leserrollen,
  tatsächliches Claude Agent SDK 0.3.332 mit simulierter CLI, drei Worker-Smokes:
  erfolgreich, keine realen Modellanfragen.
- Echter isolierter Testmanager: HTTP-Cancel, Orphan-Seeds, korrupter fremder
  Marker, SIGKILL/Recovery, verspätetes Created, Retry verweigert; erfolgreich.
- Langer echter HTTP-Dispatch mit Fake-Docker: >31 Sekunden, Profil-/Pending-
  Isolation und Idempotenz erfolgreich, keine tatsächliche Modell-/Docker-Ausführung.
- Sieben aktuelle amd64-Images gebaut; unabhängige zweite Builds ohne Cache
  erzeugen identische Image-IDs. Source-Dateihashes zusätzlich im Offline-Container geprüft.
- Aktuelle vollständige SPDX-, Lizenz- und Grype-Berichte für alle sieben Images.
- Vollständiger Security-Gate, Audit-Verifikation und Runtime-Zuordnung erfolgreich.
  Alle sieben Identitäten/Plattformen und 70 erforderliche Runtime-Dateihashes geprüft.
- Python-/Node-/Shell-Syntax und vollständiger Commit-Diffcheck erfolgreich.

Die Ausgangs-Reproduktionen sind beabsichtigte negative Tests, keine verbliebenen
Fehler der finalen Suite. Zwischenzeitliche Fixture-Uhrzeiten, API-Fehlermeldungs-
Kompatibilität und Verzeichnisrechte der neuen Nachweisdateien wurden korrigiert;
ein anfänglicher Scanfehler wegen fehlender Verzeichnis-Ausführungsrechte wurde
aufbewahrt. Neue Fehlereinjektionen verhinderten eine Regression bei spät sichtbaren
Docker-Erzeugungen. Es wurden keine Sicherheitsausnahmen hinzugefügt und keine
Assertions abgeschwächt. Die bestehende Tag-Assertion eines alten Tests erwartet
nun die strengere unveränderliche Image-ID.

## Build-, Lizenz- und Scan-Nachweise

Gepinnter BuildKit v0.34.0 mit Digest
`sha256:b059f8d7226d0b326bc871af489a5dddf65e36af4d20d14251b072974d9ee87c`,
SOURCE_DATE_EPOCH=1795824000, linux/amd64, normalisierte Dateizeiten und
provenance=false; zweiter Build no-cache. Tags:
`factory-retest-COMPONENT:locked` und `factory-retest-COMPONENT:rebuild`.
Die tatsächlichen finalen IDs stehen in `reproducibility.json` und im Manifest.
Original-Buildlogs sind verlustfrei gzip-komprimiert, nicht inhaltlich bereinigt.

Syft 1.57.2 und Grype 0.122.1 wurden als verifizierte Binaries mit der archivierten
Datenbank vom 02.12.2026 verwendet. Scanner-Versionen, Datenbankmetadaten,
Archiv-Prüfsummen und Reporthashes stehen im Nachweis. Unveränderte Images wurden
innerhalb dieses Auftrags einmal tatsächlich gescannt; nach erneuten Builds wurden
nur die geänderten IDs erneut gescannt. Die vollständige Endprüfung umfasst immer
alle sieben finalen Komponenten.

Der aktuelle Gate enthält **keine ungelösten Critical- oder fixbaren High-Treffer**
im unveränderten Prüfvertrag. Raw-Matches zu nachgewiesenen Source-Fixes und
weitere nicht priorisierte Befunde bleiben vollständig erhalten. Dies ist keine
Behauptung allgemeiner Schwachstellenfreiheit. Insbesondere verbleibende
Debian-High-Zuordnungen ohne Distributionsfix laut Scannervertrag und andere
niedriger priorisierte Rohbefunde bedürfen der separaten unabhängigen Bewertung.
Die neue Abnahme setzt diese Befunde nicht pauschal auf False Positive.

## Nicht ausgeführte Prüfungen, Restrisiken und weitere Abnahme

- Keine reale authentifizierte KI-End-to-End-Pipeline, kein kostenpflichtiger
  Provideraufruf. Der ursprüngliche Account-/Abonnementablauf bleibt bestehen.
- Kein vollständiger Host-Neustart und kein vollständiger Stack-Restore.
  Getestet wurden gezielte Abstürze ausschließlich neu erzeugter Testmanager.
- Kein arm64-Build oder arm64-Laufzeittest; APK-Artefakte dafür wurden gepinnt.
- Compose-Startnachweis mit Stub-Einstiegspunkten und leeren Testdaten,
  keine produktive Factory-Bereitstellung und kein echter n8n-Gesamtdurchlauf.
- Host-/Docker-Administratoren und der korrekt wiederhergestellte persistente
  Manager-Bestand bleiben Vertrauensvoraussetzung. Beschädigte Marker erfordern
  sachgerechte Reparatur; sie werden nicht automatisch entsperrt.
- Der aktuelle Security-Gate ist ein zeit- und datenbankgebundener Nachweis,
  keine Garantie gegen zukünftige Advisories oder alle nicht priorisierten Befunde.
- Eigenständige Produktionsfreigabe bleibt ausdrücklich ausstehend.

Empfohlen sind anschließend die separat autorisierte reale End-to-End-Abnahme,
Host-Wiederanlauf, vollständiger Restore und die unabhängige Sicherheitsprüfung.

## Geänderte Dateien und finale Identitäten

Die vollständige Dateiliste steht in `changed-files.txt`. Prüfsummen aller
geänderten Quellen sowie aller Nachweisdateien (ohne rekursive Selbstprüfsumme)
stehen in `verification.json`. Die finale Image-Tabelle wird aus den tatsächlich
verglichenen Builds übernommen.

### Finale Image-Identitäten

| Komponente | Plattform | Image-ID (beide Builds) |
|---|---|---|
| manager | linux/amd64 | `sha256:13b603fc3f316028c3603b23541945368316df7e96eea6a0bca79c5edd98b980` |
| registry | linux/amd64 | `sha256:7d2e36ab3eb4d7606851aa8afd462120869760229834d7dec212257ff0cf309f` |
| codex | linux/amd64 | `sha256:c58d8a319d3c8b8bf26f89ad7b05d8749dd6cb1e1e8de8be975db52887e0c5ea` |
| claude | linux/amd64 | `sha256:fd50b3f67d8be769418692dc761edcdccd855b9a670bf8403114fef33e1046bf` |
| gemini | linux/amd64 | `sha256:25b4f3905e7979d7932dd35de77fa04f6b467131f9a4be329f717cffd66b3194` |
| n8n | linux/amd64 | `sha256:154c3de92441b252f3a9fed51573aa6128f57f4d153a3ee285e1892d8b4caa4a` |
| postgres | linux/amd64 | `sha256:e7343f0540f8e360dc0dac0a1c138580f990237f6cca400b5bb84ad1a1d863f1` |

### Geänderte Quellen und Dokumente

```text
CHANGELOG.md
ENGINEERING-ANALYSE-2026-12-02-RETEST-FIXES.md
README.md
THIRD-PARTY.md
factory.sh
manager/Dockerfile
manager/codex_usage.py
manager/server.py
release-audit.py
release-runtime.py
release-security.py
security/alpine-security.lock
security/n8n/Dockerfile
security/n8n/alpine-security.lock
security/n8n/apply-patches.mjs
security/n8n/dependencies/package-lock.json
security/n8n/dependencies/package.json
security/n8n/fix-npm-tar.mjs
tests/check_n8n_dependencies.mjs
tests/check_npm_tar.py
tests/test_engineering_20261202.py
tests/test_engineering_retest.py
worker/Dockerfile.claude
worker/Dockerfile.codex
worker/Dockerfile.gemini
worker/security/npm-tar/LICENSE.md
worker/security/npm-tar/apply.py
worker/security/npm-tar/test.cjs
worker/security/npm-tar/upstream-unpack.ts
worker/security/npm-tar/upstream.json
```

Die zusätzlichen Nachweisdateien sind vollständig in `changed-files.txt` aufgeführt.
