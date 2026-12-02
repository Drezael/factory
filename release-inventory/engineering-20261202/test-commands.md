# Tatsächlich verwendete Prüfkommandos

Ausführung am 02.12.2026 im Repository `/mnt/e/github/factory`.
Alle Providerzugänge der Tests sind synthetisch; reale Logins wurden nicht benutzt.

## Python-Suite und Ausgangs-Reproduktionen

```bash
env -i PATH=/usr/local/bin:/usr/bin:/bin \
 HOME=/home/gerald/factory-systemabnahme/fixtures/offline-home \
 PYTHONPATH=/home/gerald/factory-systemabnahme/fixtures/python-deps \
 PYTHONNOUSERSITE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
 FACTORY_TEST_SOPS_BIN=/tmp/factory-crypto-new-tools/sops \
 FACTORY_TEST_AGE_KEYGEN_BIN=/tmp/factory-crypto-new-tools/age-keygen \
 FACTORY_TEST_OLD_SOPS_BIN=/tmp/factory-registry-crypto-tools/sops \
 DOCKER_HOST=unix:///nonexistent/factory-engineering-test.sock \
 /tmp/factory-continued-test-env/bin/python -m pytest -q tests
```

Ausgangslauf vor Änderungen: `baseline-python.log`. Finaler Lauf:
`final-python.log`. `harnesses/replay.py` enthält die tatsächlich ausgeführte
Git-Archive-Reproduktion der sechs finalen Regressionstests auf dem Ausgangscommit.
Die Tests setzen den Manager-Docker-Socket zusätzlich auf einen nichtexistenten Pfad.

## Weitere Quelltests

```bash
node --test tests/test_claude_limits.mjs
bash tests/test_env_repair.sh
bash tests/test_reset_data.sh
bash tests/test_workflow_auto_compose.sh
bash tests/test_workflow_import.sh
bash tests/test_workflow_mount.sh
```

`tests/check_review_dispatch.py` wurde mit demselben isolierten HOME/PYTHONPATH
und blockiertem Docker-Socket ausgeführt. Es prüft tatsächliches lokales HTTP
mit synthetischer Docker-Engine und einer Checkout-Verzögerung von 31 Sekunden.
Alle 52 Python-Dateien außerhalb historischer Inventare wurden kompiliert,
alle elf Shell-Dateien mit `bash -n` geprüft; zusätzlich `git diff --check`.

## Tatsächliche isolierte Docker-Prüfungen

Docker-Ziel war ausschließlich:
`unix:///home/gerald/factory-systemabnahme/daemon/docker.sock`.

- `harnesses/pg-tests.py`: neue tmpfs-PostgreSQL-Testinstanz und isolierte DB,
  `unittest discover -p test_claim_scheduler.py`, neun erfolgreiche Tests.
- `harnesses/runtime.py`: eigener Testmanager mit leerem Auth-Bestand,
  Created-Stub-Cancel, DELETE, SIGKILL/Recovery, Retry, drei Worker-Smokes.
- `tests/check_codex_credentials.py`: `DOCKER_HOST` wie oben,
  `FACTORY_TEST_CODEX_IMAGE=factory-engineering-codex:locked`; tatsächlicher
  Client gegen synthetischen lokalen Canary-Server, fünf Leserrollen.
- `tests/check_claude_protocol.mjs`: tatsächliches SDK im neuen Claude-Image,
  synthetische CLI, `--network none`, read-only, cap-drop ALL,
  no-new-privileges und tmpfs für `/tmp`/`/auth`; Testdatei unter
  `/opt/factory-deps/check_claude_protocol.mjs`, Test-Fixtures unter `/tests`.
- `tests/test_n8n_security.mjs`: offline im vorhandenen unveränderten n8n-Image.

## Builds und Release-Checks

`harnesses/builds.py` enthält die vier tatsächlich ausgeführten Builds je Phase
`a`/`b` mit BuildKit-Digest, Zeitnormalisierung und `--no-cache` in Phase `b`.
`harnesses/final-images.py` vergleicht beide IDs und tatsächliche Quell-Dateihashes
im Offline-Container. `harnesses/scan.py` enthält SBOM-, Scan- und Lizenzextraktion
sowie erneute Prüfung übernommener Quellkorrektur-Dateihashes. Die Scanner-
Binärversionen und Archiv-Prüfsummen stehen in `verification.json`.

```bash
python3 release-security.py release-inventory --scope full --verify
python3 release-audit.py release-inventory --scope full --verify
python3 release-runtime.py release-inventory --scope full
```

Diese drei historischen Inventarprüfungen liefen mit obigem privaten Docker-Ziel
erfolgreich. Sie sind kein neuer Schwachstellenscan der alten sieben Images.

Die neu gescannten vier Images wurden mit `--scope partial` und jeweils
`--component COMPONENT=factory-engineering-COMPONENT:locked` geprüft.
`release-security.py --verify` prüfte alle Identitäten/Plattformen und zwölf
Dateihashes, lieferte jedoch wegen dreier bestehender npm-tar-High-Treffer
korrekt Exitcode 1. `release-audit.py` erzeugte den partiellen `audit.json`;
sein `--verify` propagierte denselben Security-Gate-Fehler. Die Rohberichte
und die maschinenlesbaren negativen Ergebnisse sind vollständig erhalten.

Die eigenen Testcontainer und der temporäre BuildKit-Builder wurden anschließend
entfernt; der bestehende Labor-Stack läuft weiter. Keine Veröffentlichung,
kein produktiver Neustart, keine realen Modellstarts.
