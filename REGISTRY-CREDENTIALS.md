# Repository-Verwaltung mit verschlüsselten Tokens

## Aufteilung

- Der Classic-Token mit `repo` und `project` bleibt als Bootstrap-Zugang im
  Registry-Steuerungsdienst. n8n orchestriert ihn über die bestehende interne API.
  Er ist nicht in Checkout- oder Modellcontainern verfügbar.
- Ein Fine-grained Token je Zielrepository erhält nur `Contents: read` und die
  erforderlichen Metadatenrechte. Er steht verschlüsselt in dessen `.repo`-Datei.
- Der private age-Schlüssel liegt einmalig unter
  `FACTORY_REGISTRY_SECRETS_DIR/age.key` (Standard `./data/registry-secrets/age.key`).
  Nur der Manager bekommt diesen Ordner schreibgeschützt eingebunden. Der
  Schlüssel wird nicht in das Registry-Repository oder in Worker kopiert.

Der Classic-Zugang muss unabhängig von der privaten Registry verfügbar bleiben,
damit diese überhaupt gelesen werden kann. Bestehende `.repo`-Dateien mit einer
einzigen HTTPS-URL bleiben gültig; sie verwenden weiterhin den optionalen
globalen Clone-Zugang `FACTORY_GITHUB_TOKEN` beziehungsweise einen öffentlichen
Checkout. Neue verschlüsselte Einträge verwenden ausschließlich ihren eigenen
Token und fallen bei Fehlern nicht auf diesen globalen Zugang zurück.

## Einmalige Einrichtung

Manager und Registry mit dem neuen Quellstand bauen. Der Manager enthält
SOPS 3.13.3+factory.1 sowie age/age-keygen 1.3.2+factory.1. Die unveränderten
Upstream-Quellen werden mit Go 1.27.4 und korrigierten Bibliotheksversionen neu
gebaut; Quellarchive und Toolchain sind in `manager/crypto-tools.lock` per
SHA-256 gebunden, Module in `manager/crypto-modules/` einschließlich go.sum.
Der Compiler bleibt im Build-Stage. Das Laufzeitimage enthält Build-Eingaben
und Lizenznachweise der tatsächlich eingebundenen Module. Die Worker-Images
ändern sich dafür nicht. Nachweise: [Sicherheitsnachbesserung](CRYPTO-SECURITY-2026-12-02.md).

```bash
./factory.sh registry-key-init
```

Der Befehl erzeugt ausschließlich den privaten Schlüssel mit Dateimodus 0600
und zeigt nur den öffentlichen Empfänger `age1…` an. Ein vorhandener Schlüssel
wird niemals überschrieben. Den privaten Schlüssel separat und geschützt sichern;
ohne ihn sind verschlüsselte Einträge nicht wiederherstellbar. Der öffentliche
Empfänger darf ins Registry-Repository, zum Beispiel in dessen README.

## Repository aufnehmen und Token ändern

Ein Fine-grained Token muss ausschließlich für das jeweilige Zielrepository mit
`Contents: read` ausgestellt werden. Danach in einem eigenen interaktiven Terminal:

```bash
./factory.sh registry-encrypt OWNER/REPO /absoluter/pfad/registry/repos/backend.repo
```

Der Token wird verdeckt eingelesen und über eine Pipe verschlüsselt. Es entsteht
kein unverschlüsseltes Token-Konfigurationsfile. Die fertige Datei committen und
in die private Registry pushen. Für bewusste Rotation derselben Repository-Datei:

```bash
./factory.sh registry-encrypt OWNER/REPO /absoluter/pfad/registry/repos/backend.repo --replace
```

Auf einem Verwaltungsrechner ohne Zugriff auf den Factory-Host reichen der
öffentliche Empfänger, der Factory-Quellcode und der gepinnte SOPS-Befehl unter
`/usr/local/bin/sops`. Kein privater Schlüssel ist zum Verschlüsseln erforderlich:

```bash
python3 manager/registry_cli.py encrypt OWNER/REPO \
  --recipient age1… --output /absoluter/pfad/registry/repos/backend.repo
```

`--replace` ist auch dort möglich. Die CLI ersetzt ausschließlich Einträge für
dasselbe Repository. Sie weist Classic-Tokens für diesen Zweck zurück.
In der Datei stehen `version: 2`, die öffentliche Repository-URL, ein
`ENC[AES256_GCM,…]`-Wert für `clone_token` und die SOPS-Metadaten. Die vollständige
Datei muss von SOPS erzeugt werden; ein handgeschriebener ENC-Platzhalter ist
kein gültiger verschlüsselter Eintrag. Neue Tokens niemals in Chat, Issues,
Commitnachrichten oder unverschlüsselte Zwischenfiles schreiben.

## Verarbeitung und Wiederanlauf

Registry und n8n behandeln die Credential-Hülle ausschließlich verschlüsselt.
Der Manager prüft Format, Umfang, erlaubte age-Empfänger und Repository-Bindung.
SOPS prüft den MAC einschließlich der unverschlüsselten Repository-Angabe.
Fremde KMS-/PGP-/SSH-/Plugin-Schlüsselquellen und `mac_only_encrypted` werden
abgewiesen. Weder Registry-Dateien noch Jobrequests können Schlüsselpfade oder
auszuführende Programme wählen.

Der entschlüsselte Token wird nur dem kurzlebigen Checkout-Helfer übergeben,
der vor dem Modellstart entfernt wird. Er steht nicht in Modell-Env, Tasks,
Workspaces, Resultaten oder Logs. Host-/Docker-Administratoren können laufende
Prozesse und Container untersuchen; die Verschlüsselung ersetzt diese
Vertrauensgrenze nicht. Wie bisher bleibt auch die Docker-Steuerung privilegiert.

Nach einem normalen Dienstneustart liest der Manager denselben persistenten
Schlüssel automatisch. Kein manuelles Entsperren ist erforderlich. `reset-data`
bewahrt das separate Schlüsselverzeichnis und verweigert überlappende Resetpfade.
Wenn der Schlüssel fehlt, zu offen berechtigt ist oder eine Datei manipuliert
wurde, startet kein zugehöriger Checkout/Modelllauf.

Gespeicherte Dispatch-Aufträge behalten ihre verschlüsselte Credential-Hülle und
ihren Request-Fingerprint für idempotente Wiederholung. Eine Tokenänderung gilt
für neue Dispatch-Aufträge. Einen mit widerrufenem Token festgehaltenen alten
Auftrag kontrolliert neu freigeben, statt dessen Identität still umzuschreiben.
Abgelaufene Fine-grained Tokens werden nicht automatisch erneuert.

## Ein Provider-Account für alle Rollen

Neue Installationen setzen alle `FACTORY_CODEX_PROFILE_*`,
`FACTORY_CLAUDE_PROFILE_*` und `FACTORY_GEMINI_PROFILE_*` auf `default`.
Bestehende explizite Zuordnungen werden nicht automatisch überschrieben.
Die gewünschte Provider-Anmeldung erfolgt einmal, zum Beispiel:

```bash
./factory.sh auth-login codex default
```

Planner, Developer und Reviewer bleiben eigene frische Container mit ihren
jeweiligen Rollenprompts und Policies. Sie teilen keine Gesprächssitzung und
keinen Worker-Workspace. Die parallele Nutzung desselben Loginprofils bleibt
gesperrt. Getrennte Profile sind weiterhin optional konfigurierbar.

## Prüfstand und Release

Die neue Funktion wird mit synthetischen Tokens, echten gepinnten Crypto-Tools,
Manager-/Registry-Regressionen sowie isolierten Entwicklungsimages geprüft.
Die bisherigen Dateien in `release-inventory/` bleiben historische Nachweise
für ihre dort verzeichneten Images. Sie sind kein Release-Nachweis für die
neuen Quellen. Vor produktiver Freigabe müssen die betroffenen Manager- und
Registry-Images ein neues vollständiges Release-Audit erhalten. Arm64-Hashes
sind gepinnt; ein tatsächlich ausgeführter Arm64-Build wird separat ausgewiesen.

## Review-Nachbesserungen und aktueller Vertrag

Verschlüsselte JSON-v2-Einträge benötigen exakt die kanonische URL
`https://github.com/OWNER/REPO`: kein abschließender Slash, `.git`-Suffix oder
Leerraum, keine abweichende Schreibweise von Schema/Host. Groß-/Kleinschreibung
von OWNER und REPO bleibt zulässig. Registry und Manager prüfen denselben
Vertrag; ein bereits verschlüsseltes Dokument wird nicht nachträglich
umgeschrieben. Legacy-URL-Einträge behalten ihre bisherige Normalisierung.

Jeder Registry-Lesevorgang löst den konfigurierten Branch einmalig auf eine
Commit-SHA auf und verwendet sie für alle Verzeichnis- und Dateiabrufe.

Der synchrone Startvertrag erlaubt dem Checkout-Helfer 240 Sekunden, dem
Registry-Manager-Aufruf 330 Sekunden und dem äußeren n8n-Aufruf 360 Sekunden.
Vorübergehende Transport-Timeouts führen zu kontrolliertem Dispatch-Backoff;
Wiederholungen verwenden dieselbe Run-ID und denselben Request-Fingerprint.
Während des Checkouts bleibt die globale Startsperre frei. Eine Reservierung
pro Job hält Profil und Kapazität belegt, sodass kein zweiter Worker oder Probe
dasselbe Profil gleichzeitig nutzt.

Der Helfername und der Dispatch-Hash sind vor Create persistent reserviert.
Startup, Sweeper und Retry entfernen verwaiste Helfer anhand von Name und
geprüften Owner-/Job-/Dispatch-Labels, auch wenn eine Create-Antwort verloren
ging. Teil-Checkouts und Credential-Kopien werden neu erstellt; vorhandene
laufende oder abgeschlossene Modellcontainer werden nicht doppelt gestartet.

Codex/Gemini-Login, Import und Logout setzen eine nichtgeheime Profilrevision;
eine laufende Login-Änderung blockiert Quota-Freigaben. Messungen und
Probe-Fehler sind an diese Revision gebunden. Ein Rollenwechsel ändert sie
nicht. Auch eine außerhalb der Factory ersetzte Auth-Datei invalidiert ihre
Messung über nichtgeheime Dateimetadaten. Claude behält seine bestehenden
Login-Generationen. Die abschließende Startprüfung prüft diese Bindung erneut.
