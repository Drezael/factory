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

Zwei unabhängige BuildKit-Builder haben auf Linux/amd64 dieselben sieben
Image-IDs und RootFS-Layer erzeugt. Neben den drei Workern, Registry und
Manager gehören jetzt auch die lokal korrigierten n8n- und PostgreSQL-Images
zum Build. Die neun Compose-Einträge verwenden diese sieben Images.
[Build-Vergleich](release-inventory/reproducibility.tsv) ·
[Runtime-Zuordnung](release-inventory/runtime-images.tsv)

Die Quellkorrekturen für F-010 sind in den Images enthalten:

| Komponente | Technische Korrektur |
| --- | --- |
| Worker | Debian Trixie mit signiertem Snapshot vom 28. November 2026 ersetzt Bookworm. CPython 3.12.16 stammt aus dem digestgebundenen offiziellen Python-Image; das ungepatchte Debian-Python wird nicht mehr installiert. |
| curl/Git | curl 8.23.0 wird aus dem per SHA-256 festgelegten Upstream-Archiv für OpenSSL und GnuTLS gebaut und als Debian-Pakete installiert. Die GnuTLS-Bibliothek behält `libcurl-gnutls.so.4` und den von Git benötigten Symbolraum `CURL_GNUTLS_3`. CLI und Bibliotheken werden gemeinsam ersetzt. |
| PostgreSQL | Signierte, zusätzlich per SHA-256 festgelegte Alpine-Updates korrigieren OpenSSL und libxml2. gosu 1.20 wird aus dem hashgebundenen offiziellen Quellarchiv mit Go 1.27.4 neu gebaut; die alte Go-1.24.6-Standardbibliothek entfällt. |
| n8n | Das abgeleitete Image verwendet n8n 2.50.3 mit korrigierten Alpine-Bibliotheken, npm 12.2.3 und Markdown-it 14.3.3. Die bestehende Zod-3-API bleibt erhalten; ein gezielter Backport korrigiert die Collection-Verarbeitung. Der enthaltene Zod-4-Unterpfad verwendet den korrigierten Stand 4.6.6. |

Die Debian-Snapshots werden über HTTP mit vollständiger Prüfung der signierten
InRelease-Metadaten und Paketprüfsummen geladen. Die TLS-Prüfung wird für
HTTPS-Downloads nicht abgeschaltet. Alle zusätzlichen Quellarchive,
Basis-Images, npm-Abhängigkeiten und Alpine-Pakete sind über Digests bzw.
Lockdateien festgelegt.

Die Zod-Rückportierung verwirft übergroße Arrays/Sets vor der
Elementverarbeitung. Fehlerhafte unbeschränkte Zod-3-Collections brechen
beim ersten fehlerhaften Element ab, statt pro Element weitere Fehlerobjekte
oder alle asynchronen Parser anzulegen. Das begrenzt die Arbeit für ungültige
Eingaben. Gültige Daten und Transformationen bleiben erhalten. Die Prüfung
erfasst CommonJS/ESM, synchrone/asynchrone Parser und Arrays, Sets sowie
den korrigierten Zod-4-Map-Pfad. Die MIT-Lizenzdateien der ursprünglichen
Zod-Version und der eingebauten 4.6.6-Version sind bytegleich und bleiben
im vorhandenen Zod-Paket erhalten.

Die Auswertung archiviert weiterhin alle unveränderten Scanner-Rohmeldungen.
Aktuell sind darin 73 kritische und 755 hohe Image-/Paketmatches enthalten.
Das sind keine Zahlen bestätigter ausnutzbarer Schwachstellen. Alle
kritischen Matches und alle hohen Matches mit ausgewiesenem Herstellerfix
sind individuell durch Quellkorrekturen, den konkreten Herstellerquellstand
oder die zurückgezogene Kennung bei erhaltener Härtung geklärt. Die zehn deduplizierten priorisierten Gruppen sind wie folgt
abgeschlossen:

* Acht curl-Advisories werden vom offenen Debian-Paketbereich weiterhin
  dem selbst gebauten Paket 8.23.0 zugeordnet. Die archivierten offiziellen
  curl-Advisories nennen jeweils eine letzte betroffene Version vor 8.23.0.
  Laufzeitprüfungen bestätigen die korrigierte CLI und beide TLS-Bibliotheken.
  Weitere im Scanner enthaltene hohe curl-Zuordnungen sind ebenfalls
  anhand der Herstellerdaten abgeglichen; insgesamt sind 31 curl-Advisories
  archiviert.
* CVE-2023-54404 wurde vom CNA am 28.10.2026 zurückgezogen (REJECTED).
  Der zugehörige GHSA-Match bleibt in der Scanner-Datenbank erhalten.
  Er wird als zurückgezogene Kennung mit erhaltener Härtung behandelt.
  Die tatsächlichen Parserbytes sind rückportiert;
  Dateihashes und positive/negative Regressionen binden den Nachweis an
  das konkrete n8n-Image.
* Der GraphicsMagick-CPE-Match bezieht sich auf alten `ReadJXLImage`-Code.
  Das installierte Release 1.3.49 enthält die korrigierte Kanalzuordnung
  für OSS-Fuzz 406320404. Das neue Herstellerarchiv ist im Repository
  enthalten und per SHA-256 gebunden; Laufzeitdecoder und Bibliotheken
  werden zusätzlich gehasht. WPG-Rekursion und SVG-Drawing-Commands
  enthalten die neueren Herstellerkorrekturen, siehe
  [zusätzliche Herstellerhinweise](release-inventory/vendor-advisories.json).

[Auswertung](release-inventory/audit.json) ·
[Advisory-Liste](release-inventory/advisories.tsv) ·
[Einzelbewertungen](release-inventory/assessments.tsv) ·
[Herstellerdokumente](release-inventory/advisory-details.json) ·
[curl-Herstellerdaten](release-inventory/curl-advisories.json) ·
[Quell-/Laufzeitbelege](release-inventory/remediation-evidence.json) ·
[gosu-Build](release-inventory/gosu-build.json)

`python3 release-security.py release-inventory --scope full --verify` blockiert jeden kritischen
Treffer und jeden hohen Treffer mit Herstellerfix, für den die genaue
Paketversion und Image-ID keinen nachgewiesenen Quellfix besitzen. Die
Prüfung verifiziert die Dateihashes in frischen Containern ohne Netzwerk
und führt die Zod-Regressionen aus. Risikoakzeptanzen, reine
Erreichbarkeitsvermutungen oder Namespace-Ausnahmen genügen nicht.
`release-audit.py --verify` und der Start mit `--release-images` rufen diese
Prüfung auf. [Ergebnis](release-inventory/security-verification.json)

Die übrigen hohen Scanner-Zuordnungen ohne ausgewiesenen Herstellerfix
bleiben vollständig im Rohbericht sichtbar. Das Gate behauptet weder eine
umfassende unabhängige Verifikation aller Scanner-Zuordnungen noch eine
Garantie unbekannter Schwachstellenfreiheit. Sein Umfang entspricht den
priorisierten Akzeptanzkriterien von F-010: alle kritischen Treffer und
alle hohen Treffer mit Herstellerfix.

Die [Lizenzprüfung](release-inventory/license-gaps.tsv) ordnet alle 88
fehlenden SPDX-Angaben zu. Bei dem neu gebauten gosu steht die Go-Hauptmodul-
Version im SBOM als `UNKNOWN`; Quellarchiv-Lock, Binary-Hash und genaue
Image-ID binden die Zuordnung zur unveränderten Apache-2.0-Lizenz von gosu 1.20.
Drei versionsbezogene Attributionslücken im n8n-Upstream bleiben bestehen:
`@getzep/zep-cloud@1.0.6`, `@getzep/zep-js@2.0.2` und `dreamopt@0.8.0`.
Die lokalen Build-Rezepte veröffentlichen keine Images. Die Weitergabe
eines eigenen n8n-Image-Abzugs setzt weiterhin die Klärung dieser drei
Lücken mit den Rechteinhabern voraus.

[Pentest-Nachprüfung](PENTEST-FIXES.md) ·
[Zusammengefasste Prüfergebnisse](release-inventory/pentest-verification.json)

GraphicsMagick 1.3.49 wird mit den ursprünglichen Copyright-/Lizenzdateien
als unverändertes Upstream-Quellarchiv mitgeliefert. Das Build-Rezept erzeugt
ein lokales unsigned APK; ausschließlich dessen Installation verwendet
`--allow-untrusted`. Alle heruntergeladenen APK-Build- und Laufzeitabhängigkeiten
werden gegen SHA-256 und die Alpine-Signaturschlüssel geprüft.

`manager/codex-seccomp.json` basiert auf dem Apache-2.0-lizenzierten
[Moby-Standardprofil](https://github.com/moby/profiles/blob/main/seccomp/default.json)
(SHA-256 des Ausgangsprofils:
`3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406`).
Factory ergänzt eine Allow-Regel für sechs Bubblewrap-Namespace-Aufrufe;
die übrigen Standardregeln bleiben erhalten.

Der Claude-Statusadapter ergänzt exakt `@anthropic-ai/claude-agent-sdk@0.3.332`
bei unveränderter CLI 2.1.332. Das SDK und seine plattformspezifischen Pakete
unterliegen den mitgelieferten Anthropic-Bedingungen (`LICENSE.md` und
`README.md`), nicht der Factory-Lizenz Apache 2.0. Die Paketlocks binden die
Archive über Integritätswerte; Notice-/SPDX-Berichte erfassen die tatsächlichen
lokalen Images einschließlich Peer-Abhängigkeiten. Diese Änderung
veröffentlicht keine Images und erteilt keine Distributions- oder Live-Freigabe.
# Neue Crypto-Werkzeuge im Manager

Der Manager ergänzt SOPS 3.13.3+factory.1 (MPL-2.0) und age/age-keygen
1.3.2+factory.1 (BSD-3-Clause), aus unveränderten Upstream-Quellen mit Go 1.27.4
und korrigierten Modulversionen gebaut. Quellarchive und Toolchain-Prüfsummen
für amd64/arm64 sind in `manager/crypto-tools.lock` gebunden, die Modul-Locks
in `manager/crypto-modules/`. Go steht unter BSD-3-Clause; die Lizenzen der
tatsächlich verlinkten Module werden aus ihren geprüften Quellmodulen kopiert.
Der Compiler und die Modulquellen bleiben im Build-Stage. Die Lizenztexte liegen unter
`manager/licenses/` und im Image unter `/usr/share/licenses/factory-crypto/`.
Diese Ergänzung ist in einem neuen Image-Inventar zu erfassen; historische
SBOMs der bisherigen Manager-/Registry-Images werden nicht nachträglich als
Nachweis der neuen Entwicklungsimages verwendet.


Die Release-Prüfungen unterscheiden seit EA-004/EA-005 den vollständigen Umfang
von ausdrücklich benannten Teilinventaren. Prüfstatus, tatsächliche Dateianzahl
und Image-/Plattformprüfung werden pro Image ausgewiesen. Bedienung und Migration
stehen in [README.md](README.md#vollständige-und-begrenzte-release-prüfungen),
aktuelle Build-, Scan- und Lizenznachweise im
[Engineering-Bericht](ENGINEERING-ANALYSE-2026-12-02-FIXES.md).


## Sicherheitsnachbesserung des Engineering-Retests

Die npm-eigene TAR-Abhängigkeit bleibt API-kompatibel auf
`7.5.22+factory.1`. Die vollständige für GHSA-25mm-r35j-6hgm relevante
UnpackSync-Korrektur aus
[Upstream-Commit 73b352e](https://github.com/isaacs/node-tar/commit/73b352e0010d6c99794ea7374800816a46d3bdb2)
wird auf exakt geprüfte Originalbytes der CommonJS-/ESM-Module und beider
Bundles angewandt. Die Quellen, BlueOak-1.0.0-Lizenz und Patch-Metadaten liegen
unter `worker/security/npm-tar/` und im Image unter `/opt/factory-security/`.
Version und Paketmetadaten werden nicht versteckt; Raw-Scannerberichte bleiben erhalten.
Die bestehende Policy akzeptiert nur den nachgewiesenen Quellfix für die konkrete
Image-ID mit exakt geprüften Runtime-Dateihashes und tatsächlichem Regressionstest.

Die weiteren gezielten Sicherheitsupdates betreffen n8n-Abhängigkeiten
`cross-spawn` 7.1.0, `http-proxy-middleware` 3.0.11 und `ws` 8.23.0 sowie
Alpine OpenSSL 3.5.10-r0 und BusyBox 1.37.0-r32. Die n8n-Version, KI-CLI-/SDK-
Versionen und Basisimage-Digests bleiben unverändert. Neue npm-Locks und APK-
Prüfsummen pinnen diese Updates; neue SPDX- und Lizenzinventare dokumentieren
die tatsächlich gebauten Images. Frühere Inventare werden nicht ersetzt.
Der [Retest-Bericht](ENGINEERING-ANALYSE-2026-12-02-RETEST-FIXES.md) beschreibt
kompatible API-Prüfungen, aktuelle Sicherheitsbewertung und verbleibende Grenzen.
