# Drittanbieterinventar

[Apache 2.0](LICENSE) gilt für den Factory-Quellcode. Die in Docker-Images
enthaltenen Betriebssystempakete, Bibliotheken, Werkzeuge und Anwendungen
behalten die in ihrem eigenen Inventar angegebenen Lizenzen. Die
Factory-Attribution steht in [NOTICE](NOTICE).

Die [Image-Liste](release-inventory/images.tsv) ordnet dem verwendeten
Image-Namen die tatsächliche Image-ID und Plattform zu. Zu jeder ID
(ohne das Präfix `sha256:`) enthält das Verzeichnis vier Dateien.

| Datei | Inhalt |
| --- | --- |
| `*.identity.json` | SHA-256 der tatsächlichen Image-Konfiguration, Plattform und RootFS-Layer |
| `*.spdx.json.gz` | Paketnamen, Versionen, Herkunft und erkannte Lizenzen |
| `*.notices.json.gz` | Im exportierten Image vorhandene Lizenz- und Hinweisdokumente, nach Pfad und SHA-256 zugeordnet. Die Originalbytes stehen im Feld `documents_base64_by_sha256`. |
| `*.vulnerabilities.json.gz` | Schwachstellenbericht mit Scanner- und Datenbankmetadaten zum Zeitpunkt der Erstellung |

Die SPDX-Werte `NOASSERTION` und `NONE` sowie ein fehlendes Dokument sind
Eigenschaften der verfügbaren Metadaten. Maßgeblich bleiben die
versionsbezogenen Hinweise der jeweiligen Lieferanten. Beim Weitergeben
eines Images gehören die zugehörigen Lizenz- und Quelldateihinweise zur
Release-Akte. Berichte müssen für abweichende Plattformen oder Image-IDs neu
erstellt werden.

Die Berichte wurden mit Syft 1.57.1 und Grype 0.122.1 erstellt. Die
Scanner-Images sind in [release-inventory.sh](release-inventory.sh) per
Digest festgelegt. Der Scanner erhält das Image als Archiv. Lizenzdateien
werden aus dem exportierten Dateisystem gelesen.

Zwei separate BuildKit-Builder haben aus dem Arbeitsverzeichnis und einem
separaten frischen Quellbaum auf Linux/amd64 dieselben fünf Image-IDs
und RootFS-Layer erzeugt. Der zweite Build verwendet
`FACTORY_RELEASE_IMAGE_PREFIX=factory-audit-fresh`. Das Runtime-Inventar
erfasst neun Compose-Einträge und sieben Images, da n8n und der Workflow-Sync
dasselbe Image verwenden. Die Zuordnung enthält die Standardreferenzen für
frische und migrierte Installationen sowie die beim Release-Start geprüften
Referenzen. [Build-Vergleich](release-inventory/reproducibility.tsv) ·
[Runtime-Zuordnung](release-inventory/runtime-images.tsv)

Vor den Pentest-Korrekturen wurden die damaligen fünf Builds zusätzlich
aus einem Git-Archiv des Quellstands `98d5ddc` mit dem Präfix
`factory-review-98d5ddc` wiederholt.
`release-audit.py --verify` hat alle sieben geladenen Images anhand von
ID, Plattform und RootFS-Layern mit den 21 dekodierten, gehashten
Rohberichten abgeglichen. Der Auditor hat außerdem die fünf laufenden
Compose-Dienste sowohl nach einer Neuinstallation als auch beim Upgrade
vom vorherigen PostgreSQL-Standard-Pin geprüft. Die isolierte Neuinstallation
erreichte n8n-Readiness und importierte alle zwölf Workflows. Registry und
Manager antworteten über ihre Health-Endpunkte. Der Manager startete und
prüfte Codex CLI 0.172.0, Claude Code 2.1.332 und Gemini CLI 0.71.1 in
separaten Smoke-Containern ohne Provider-Anmeldung. Beim isolierten Datenbank-
Upgrade blieben die vorhandenen Zeilen erhalten. Die vorbereiteten
B-Tree-, GIN- und GiST-Indizes wurden reindiziert, und `pg_amcheck` lief
erfolgreich. In diesem Projekt gab es keine inkrementellen Backups.

Alle 21 komprimierten Berichte wurden dekodiert und den Image-IDs
zugeordnet. Die Auswertung enthält Paket- und Lizenzmetadaten, SHA-256 der
Berichte und die Grype-Datenbank vom 29. November 2026. Die Advisory-Liste
fasst Mehrfachtreffer nach Quellpaket, Version und Advisory zusammen. Sie
nennt die enthaltenen Binärpakete und Images. Die zweite Liste hält den
Abgleich der verbleibenden kritischen Treffer und der hohen Treffer mit
Fixversion gegen die jeweils zuständige Quelle fest.
[Auswertung](release-inventory/audit.json) ·
[Advisory-Liste](release-inventory/advisories.tsv) ·
[Quellenabgleich](release-inventory/advisory-sources.tsv)

| Image | Kritische Grype-Treffer | Einordnung |
| --- | ---: | --- |
| Codex, Claude, Gemini | je 29 | Zehn Advisories betreffen curl, glibc und SQLite. Der Debian-Tracker führt die installierten Bookworm-Versionen als betroffen und dokumentiert die Behandlung für Bookworm. Die gepinnten Worker enthalten das PAM-Update auf `1.5.2-6+deb12u3`. Die Laufzeitinstallation von npm wurde mit verifiziertem Archiv auf 12.2.3 aktualisiert; die hohen Worker-Treffer mit Herstellerfix entfallen. |
| GitHub Registry | 0 | Der Bericht enthält hohe Treffer aus der Debian-Basis ohne vom Scanner ausgewiesenen Fix für diese Distribution. |
| Agent Manager | 0 | Die per SHA-256 gepinnten und von Alpine signierten APKs aktualisieren zlib auf `1.4-r0`, OpenSSL auf `3.5.9-r1` und Kerberos auf `1.22.3-r0`. Der zlib-Treffer und die 17 zuvor gemeldeten hohen Treffer mit Fixversion entfallen. |
| n8n | 1 | Der NVD-CPE-Treffer zu GraphicsMagick ist durch den Upstream-Quellstand widerlegt. Das Alpine-Paket `1.3.47-r0` basiert auf dem Originaltarball `1.3.47`. Dessen Changelog dokumentiert die Korrektur zum selben OSS-Fuzz-Fall 406320404, den der CVE-Eintrag nennt. |
| PostgreSQL | 3 | In `17.12-alpine3.24` ist zlib `1.4-r0` enthalten. Die verbleibenden Modulmeldungen beziehen sich auf die in `/usr/local/bin/gosu` erkannte Go-Standardbibliothek. `GO-2026-6604` betrifft Windows. `GO-2026-6612` und `GO-2026-4337` betreffen HTTP/2-Server und TLS-Konfiguration, die der geprüfte `gosu`-Startpfad zum Benutzerwechsel und `exec` nicht aufruft. |

[Debian PAM](https://security-tracker.debian.org/tracker/CVE-2025-6020) ·
[Alpine-Sicherheitsdaten](https://secdb.alpinelinux.org/v3.24/main.json) ·
[GraphicsMagick-CVE](https://www.cve.org/CVERecord?id=CVE-2025-32460) ·
[GraphicsMagick-Quellarchiv](https://distfiles.alpinelinux.org/distfiles/v3.24/GraphicsMagick-1.3.47.tar.xz) ·
[Alpine GraphicsMagick APKBUILD](https://github.com/alpinelinux/aports/blob/3.24-stable/community/graphicsmagick/APKBUILD) ·
[gosu-Quellcode](https://github.com/tianon/gosu/tree/1.20) ·
[Go TLS](https://pkg.go.dev/vuln/GO-2026-4337) ·
[Go HTTP/2](https://pkg.go.dev/vuln/GO-2026-6612) ·
[Go Windows](https://pkg.go.dev/vuln/GO-2026-6604)

Für die zehn Debian-Advisories zeigt der [Quellenabgleich](release-inventory/advisory-sources.tsv)
betroffene Bookworm-Pakete ohne passende korrigierte Bookworm-Version.
Die Factory verwendet Git über HTTPS und übergibt Zugangsdaten über
`git-askpass`. Ihre Worker-Aufrufe konfigurieren weder Digest- oder
Negotiate-Authentifizierung noch Cookie-Dateien, FTP oder HTTP/2-Server-Push.
HTTP/2 und Proxys können im konkreten Worker-Umfeld dennoch relevant sein.
Die acht curl-Advisories bleiben deshalb für frei konfigurierbare
Worker-Aufträge als Paketrisiko erfasst. Die PostgreSQL-basierte Registry,
der Manager und die Worker-Steuerung verwenden die betroffenen glibc- und
SQLite-Funktionen nicht direkt. Aufträge können Programme mit diesen
Bibliotheken ausführen. Die Einordnung gilt daher für die Factory-Aufrufe,
während die für Bookworm gemeldeten Pakettreffer im Inventar bleiben.
[Debian curl](https://security-tracker.debian.org/tracker/source-package/curl) ·
[Debian glibc](https://security-tracker.debian.org/tracker/CVE-2026-5450) ·
[Debian SQLite](https://security-tracker.debian.org/tracker/CVE-2025-7458)

Im aktuellen Inventar verbleiben 91 kritische und 787 hohe Image-/Paketmatches;
69 hohe Matches weisen eine Fixversion aus (22 n8n, 47 PostgreSQL).
Das sind Scannerzuordnungen, keine Anzahl unabhängig bestätigter Schwachstellen.
Die 71 priorisierten Advisory-/Paket-/Versionsgruppen sind einzeln in
[assessments.tsv](release-inventory/assessments.tsv) bewertet. Jede Entscheidung
nennt die konkrete Advisory-Bedingung, den installierten Versionsstand,
Erreichbarkeit, Maßnahme und Belege. Die vollständigen abgefragten
Herstellerdokumente stehen in
[advisory-details.json](release-inventory/advisory-details.json).

Bei n8n 2.50.2 betreffen die undici-6.28.0- und brace-expansion-5.0.9-Treffer
das alte npm unter `/usr/local/lib/node_modules/npm`. Die n8n-Abhängigkeiten
enthalten daneben korrigierte undici- und brace-expansion-Versionen. Die
alten npm-Kopien bleiben für Paket- und Community-Node-Operationen relevant.
Die Bewertung unterscheidet etwa den speziellen TLS-Pinning-Callback vom
TLS-1.2-Renegotiationsfehler sowie beide unterschiedlichen rekursiven
Brace-Parserpfade. Markdown-it setzt für den gemeldeten Smartquotes-Pfad
`typographer:true` voraus. Bei Zod wird eine Erreichbarkeit großer,
fehlschlagender Array-Validierungen vorsorglich beibehalten.

Für Alpine werden die konkreten CMS-, AES-GCM-SIV-, QUIC-, XML- und
XInclude-Bedingungen getrennt geführt. Aus normalem TLS-Verkehr folgt keine
Erreichbarkeit der CMS-/QUIC-/GCM-SIV-Funktionen. Für XML-Verarbeitung in
PostgreSQL und benutzerdefinierten n8n-Workflows ist dagegen keine vollständige
Ausschlussaussage belegt. Diese Pakete bleiben als bedingt betroffen mit
Herstellerfix und konkreter Upstream-Upgrade-Maßnahme dokumentiert.

Die Go-Bewertungen nennen pro Advisory die betroffenen Imports und Symbole.
Der [gosu-Quellabgleich](release-inventory/gosu-source-review.json) archiviert
elf Quelldateien mit Herkunft und SHA-256 sowie den Hash des tatsächlich
extrahierten gosu-Binaries. Der überprüfte Benutzerwechselpfad liest lokale
passwd/group-Dateien und ruft die relevanten Netzwerk-, XML-, MIME- und
`os.Root`-Funktionen nicht auf. Zwei Windows-Befunde sind plattformfremd.
Dies ist ein Quellabgleich, kein vollständiger unabhängiger Beweis über den
Binär-Callgraph.

Die Bewertungen sind versionsgebundene Review-Entscheidungen.
`release-triage.py release-inventory assessments` prüft und exportiert diese
Entscheidungen; das Skript erzeugt keine pauschale Erreichbarkeitsaussage
mehr. Fehlende, doppelte oder veraltete Paket-/Advisory-Versionen sowie
unvollständige Belege führen zu einem Fehler. Ein neues Inventar erfordert
somit einen erneuten Einzelreview. Offene Upstream-Paketrisiken gelten durch
diese Dokumentation ausdrücklich nicht als behoben oder vom Benutzer akzeptiert.

Die [Lizenzprüfung](release-inventory/license-gaps.tsv) ordnet alle 70
fehlenden SPDX-Angaben einem Image-Pfad, einem versionsgenauen
Upstream-Hinweis, internen Paketmetadaten oder einer dokumentierten Lücke
zu. Ergänzende Hinweise für PostgreSQL, Go-Module, distlib, js-nacl, ssh2
und den n8n-Sandbox-Client liegen in [upstream](release-inventory/upstream).
Für `@getzep/zep-cloud@1.0.6`, `@getzep/zep-js@2.0.2` und
`dreamopt@0.8.0` enthielten die konkreten npm-Archive und Quell-Tags keine
versionsgenaue Lizenzattribution. Factory bezieht n8n direkt vom Upstream.
Die Weitergabe eines eigenen n8n-Image-Abzugs setzt die Klärung dieser drei
Lücken mit den Rechteinhabern voraus.

`release-triage.py release-inventory advisories` und
`release-triage.py release-inventory license-gaps` erzeugen die Listen
aus den archivierten Reports erneut.


Nach den Pentest-Korrekturen wurden die fünf Factory-Images erneut aus
dem Arbeitsstand und einem getrennten Quellbaum mit kanonischen
Dateimodi gebaut. Die aktuellen IDs stehen im Build-Vergleich.
Die sieben Images wurden erneut inventarisiert und die 21 Rohberichte
den jeweiligen Image-IDs zugeordnet. Die
[Pentest-Nachprüfung](PENTEST-FIXES.md) beschreibt die Prüfungen der
Dienstidentitäten, Profile, Migration und Sicherheitsgrenzen. Die
[Einzelbewertungen](release-inventory/assessments.tsv) ergänzen zu jedem
priorisierten Advisory die Einordnung, Erreichbarkeit und Maßnahme.
