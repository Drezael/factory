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
erfasst acht Compose-Einträge und sieben Images, da n8n und der Workflow-Sync
dasselbe Image verwenden. Die Zuordnung enthält die Standardreferenzen für
frische und migrierte Installationen sowie die beim Release-Start geprüften
Referenzen. [Build-Vergleich](release-inventory/reproducibility.tsv) ·
[Runtime-Zuordnung](release-inventory/runtime-images.tsv)

Alle 21 komprimierten Berichte wurden dekodiert und den Image-IDs
zugeordnet. Die Auswertung enthält Paket- und Lizenzmetadaten, SHA-256 der
Berichte und die Grype-Datenbank vom 29. November 2026. Die drei Worker
enthalten die Node-Lizenz unter `usr/local/LICENSE` und die
Setuptools-Attribution unter `usr/share/doc/python3-setuptools/copyright`,
auch wenn Syft für diese Pakete keine SPDX-Lizenz ausweist. [Auswertung](release-inventory/audit.json)

| Image | Kritische Grype-Treffer | Einordnung |
| --- | ---: | --- |
| Codex, Claude, Gemini | je 29 | Mehrere betroffene Binary-Pakete teilen ein Debian-Quellpaket. Betroffen sind curl, glibc und SQLite. Grype führt die kritischen Treffer als `wont-fix`, für 14 hohe Treffer pro Worker sind Fixversionen erfasst (zehn npm, vier Debian). |
| GitHub Registry | 0 | Der Bericht enthält Treffer niedrigerer Schweregrade. |
| Agent Manager | 1 | Alpine ordnet den Treffer zlib zu und nennt eine Fixversion. Er betrifft die Basis des Managers. |
| n8n | 1 | NVD-CPE-Zuordnung zu GraphicsMagick. Die Anwendbarkeit hängt davon ab, wie n8n dieses Paket nutzt. |
| PostgreSQL | 4 | Ein Alpine-zlib-Treffer und drei Go-Standardbibliotheks-Treffer aus dem Hilfsprogramm-Umfeld. Grype meldet Fixversionen und hat die Go-Treffer auf Modulebene zugeordnet. |

Die Schweregrade stammen aus den jeweils angegebenen Advisory-Quellen.
Verwendung eines betroffenen Codepfads und Verfügbarkeit eines korrigierten
Image-Digests müssen für die Distribution gesondert bewertet werden.

Das PostgreSQL-Image enthält keinen vom Export erfassten Lizenztext. Der
versionsgenaue [Copyright-Hinweis für PostgreSQL 17.11](release-inventory/upstream/postgresql-17.11.COPYRIGHT)
stammt aus dem Upstream-Release und ist separat beigefügt.
