# Tatsächlich ausgeführte Prüfungen – Engineering-Retest

Ausgangscommit: a56c4a9e26fb0c227062fa5656811ea78090f313, main.
Alle Providerzugänge synthetisch; reale Modellstarts und Provideranfragen: 0.

## Python

```bash
env -i PATH=/usr/local/bin:/usr/bin:/bin \
 HOME=/home/gerald/factory-systemabnahme/fixtures/offline-home \
 PYTHONPATH=/home/gerald/factory-systemabnahme/fixtures/python-deps \
 PYTHONNOUSERSITE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
 FACTORY_TEST_SOPS_BIN=/tmp/factory-crypto-new-tools/sops \
 FACTORY_TEST_AGE_KEYGEN_BIN=/tmp/factory-crypto-new-tools/age-keygen \
 FACTORY_TEST_OLD_SOPS_BIN=/tmp/factory-registry-crypto-tools/sops \
 DOCKER_HOST=unix:///nonexistent/retest.sock \
 /tmp/factory-continued-test-env/bin/python -m pytest -q tests
```

Ausgangslauf und finaler Lauf sind getrennt aufbewahrt. Die Manager-Unit-Fixtures
setzen zusätzlich den Docker-Socket auf einen nichtexistenten Pfad.
`harnesses/baseline-replay.py` kopiert das finale neue Testmodul in ein frisches
Git-Archiv des Ausgangscommits und führt vier ausgewählte Reproduktionen aus:
EA-007 containerloser Seed, EA-008 Erschöpfung vor Unknown, EA-009 unveränderliche
Runtime-ID und EA-010 beschädigter erster Docker-/Ledger-Eintrag. Alle vier
schlagen auf dem Ausgangsstand fehl. SEC-001 wurde zusätzlich mit dem tatsächlichen
Original-TAR-Paket im ursprünglichen Worker reproduziert. Weitere ursprüngliche
Randfallfehlschläge sind separat als negative Logs aufbewahrt.

## Weitere Quelltests

```bash
node --test tests/test_claude_limits.mjs
bash tests/test_env_repair.sh
bash tests/test_reset_data.sh
bash tests/test_workflow_auto_compose.sh
bash tests/test_workflow_import.sh
bash tests/test_workflow_mount.sh
```

`tests/check_review_dispatch.py` läuft mit isoliertem HOME/PYTHONPATH und
blockiertem Docker-Socket; echte lokale HTTP-Verbindung, Fake-Docker und >31s
Checkout. Python-Dateien außerhalb historischer Inventare wurden kompiliert,
elf Shell-Dateien mit bash -n geprüft; neue/modifizierte Node-Skripte mit
node --check. Der abschließende vollständige staged Diff wurde ebenfalls geprüft.

## Isolierte tatsächliche Docker-Prüfungen

Ausschließlich Docker-Ziel:
`unix:///home/gerald/factory-systemabnahme/daemon/docker.sock`.

- `harnesses/postgresql.py`: neue tmpfs-PostgreSQL-Testinstanz aus dem finalen
  factory-retest-postgres:locked, eigene Datenbank; neun Tests, keine Produktions-DSN.
- `harnesses/runtime.py`: eigener echter Manager, leeres Auth-Verzeichnis,
  native HTTP-Cancel-/Recovery-Prüfungen und drei Worker-Smokes. Worker-Netzwerk
  ausdrücklich none; tatsächliche Docker-Image-IDs und NetworkMode werden inspiziert.
  SIGKILL betrifft nur den neu erzeugten Testmanager. Auch ein später sichtbar
  gewordener Created-Container und ein beschädigter fremder Marker werden geprüft.
- `tests/check_codex_credentials.py`: FACTORY_TEST_CODEX_IMAGE=factory-retest-codex:locked,
  tatsächlicher Client gegen lokalen synthetischen Canary, fünf Leserrollen,
  network none, keine realen Modellanfragen.
- `tests/check_claude_protocol.mjs`: tatsächliches SDK im finalen Claude-Image,
  simulierte CLI, network none, read-only, cap-drop ALL, no-new-privileges,
  tmpfs für /tmp und /auth; Testdatei unter /opt/factory-deps, Fixtures unter /tests.
- `tests/check_npm_tar.py`: DOCKER_HOST wie oben, FACTORY_TEST_IMAGE_PREFIX=factory-retest;
  drei tatsächliche Images, vier TAR-Einstiegspunkte mit regulärem/fehlerhaftem Archiv,
  npm pack/install/ls offline, CLI-Versionen. Nur synthetische Dateien im Container-tmpfs.
- `tests/check_n8n_dependencies.mjs`: im finalen n8n-Image, network none/read-only,
  nur /tmp als tmpfs. Prüft echte Ersatzmodule, Spawn-Literalargumente, WebSocket
  Echo/Ping/Pong und Proxy-Routen einschließlich Upgrade/RST außerhalb des Filters.
- `tests/test_n8n_security.mjs`: vorhandene Zod-CJS-/ESM-/Sync-/Async-Regressionen
  im finalen n8n-Image. n8n --version mit temporärem HOME bestätigt 2.50.3.
- `harnesses/release-integration.py`: vollständiger erfolgreicher Gate,
  danach Umhängen aller sieben isolierten Alias-Tags; tatsächlicher Compose-Start
  mit geprüften SHA-256-IDs und Stub-Einstiegspunkten. Prüft Image-IDs,
  tatsächlich empfangene Manager-Worker-Map, Wiederholung, fehlenden Service
  und kontrollierten Retry. Keine Produktivdaten, keine Modell-Einstiegspunkte.

## Builds, Scans und finale Release-Gates

`harnesses/build.py` enthält die tatsächlichen Build-Kommandos für sieben Komponenten,
linux/amd64, SOURCE_DATE_EPOCH=1795824000, gepinnten BuildKit-Digest und zweite
Builds mit no-cache. `harnesses/reproducibility.py` prüft die tatsächlichen IDs
und die geänderten Manager-/Worker-Dateien in Offline-Containern.
Alle 14 finalen Buildlogs sind unverändert gzip-komprimiert aufbewahrt.

Scan-Harnesses dokumentieren die tatsächlich durchgeführten Archiv-/SPDX-/Grype-
und Lizenzextraktionen. Unveränderte IDs behalten ihren tatsächlichen Scan dieses
Auftrags; neue IDs wurden neu gescannt. Initiale vollständige Befunde sind
separat erhalten. Herstellerquellen, APK-/npm-Locks und exakte Runtime-Source-Fix-
Hashes sind nachvollziehbar. Kein Scannerfilter oder Accepted-Risk-Waiver.

Mit dem privaten Docker-Ziel liefen gegen das tatsächlich veröffentlichte neue
Repository-Verzeichnis erfolgreich:

```bash
python3 release-security.py release-inventory/engineering-20261202-retest --scope full --image-prefix factory-retest --verify
python3 release-audit.py release-inventory/engineering-20261202-retest --scope full --image-prefix factory-retest --verify --rebuilt-prefix factory-retest-second
python3 release-runtime.py release-inventory/engineering-20261202-retest --scope full --image-prefix factory-retest
```

`release-gate-receipts.json` enthält die tatsächlichen Kommandos, Zeitpunkte und
Exitcodes. Die zweiten Alias-Tags dienten nur der Verifikation der tatsächlichen
Rebuild-IDs. Keine produktive Ausführung von factory.sh start --release-images.
