# Drittanbieterinventar

[Apache 2.0](LICENSE) gilt für den Factory-Quellcode. Die in Docker-Images
enthaltenen Betriebssystempakete, Bibliotheken, Werkzeuge und Anwendungen
behalten die in ihrem eigenen Inventar angegebenen Lizenzen. Die
Factory-Attribution steht in [NOTICE](NOTICE).

Die [Image-Liste](release-inventory/images.tsv) ordnet dem verwendeten
Image-Namen die tatsächliche Image-ID und Plattform zu. Zu jeder ID
(ohne das Präfix `sha256:`) enthält das Verzeichnis drei Dateien.

| Datei | Inhalt |
| --- | --- |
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

Das PostgreSQL-Image enthält keinen vom Export erfassten Lizenztext. Der
versionsgenaue [Copyright-Hinweis für PostgreSQL 17.11](release-inventory/upstream/postgresql-17.11.COPYRIGHT)
stammt aus dem Upstream-Release und ist separat beigefügt.
