# Factory v5.16 – GitHub-Registry ueber URL-Dateien

## Engineering-Retest und Security-Nachbesserung vom 02.12.2026

Der neue [Retest-Bericht](ENGINEERING-ANALYSE-2026-12-02-RETEST-FIXES.md)
dokumentiert SEC-001 und EA-007 bis EA-010, die zusätzlichen aktuellen
Scannerbefunde, sämtliche ausgeführten Prüfungen und die verbleibenden
Abnahmegrenzen. Die darunter beschriebenen Prüfläufe bleiben historische
Nachweise. Eine bestandene Sicherheitsprüfung ersetzt keine produktive Systemabnahme.

Abbruchentscheidungen bleiben dauerhaft in `.factory-cancellations/` erhalten.
Der neue persistente Index `.factory-cancellation-cleanup/` enthält nur noch
nicht vollständig bereinigte Aufträge. **Beide Ordner gehören zum Backup und
Restore des Manager-Bestands.** Startup migriert ältere Datensätze; der Sweeper
verarbeitet begrenzte faire Batches mit Cooldowns, auch ohne Docker-Container.
Beschädigte Datensätze werden erhalten, blockieren ihren Auftrag und werden
auftragsbezogen diagnostiziert. Globale Speicherfehler sperren neue Starts kontrolliert.

`start --release-images` erzeugt nach dem vollständigen Security-Gate ein
privates temporäres Compose-Override mit lokalen unveränderlichen Image-IDs.
Alle neun Service-Zuordnungen und die drei dynamischen Worker sind daran gebunden.
Lokale Tagwechsel können diese Auswahl nicht ändern. Historische Manager-Images
ohne das erforderliche Release-Worker-Contract-Label werden beim Start
kontrolliert abgewiesen; ihre Inventare bleiben les- und verifizierbar. Nach dem Start werden die
tatsächlichen Container-IDs geprüft. Bei Teilfehlern wird keine erfolgreiche
Bereitstellung gemeldet und es werden keine persistenten Daten gelöscht; Dienste
prüfen und den Release-Start kontrolliert wiederholen. Der Entwicklungsstart
verwendet weiterhin den bisherigen Buildmodus.

Ein eigenes vollständiges Inventar kann ausdrücklich gewählt werden:

```bash
FACTORY_RELEASE_INVENTORY=/absoluter/pfad/zum/inventar \
FACTORY_RELEASE_IMAGE_PREFIX=factory-retest ./factory.sh start --release-images
```

Dazu müssen die normalen Image-Variablen der `.env` auf die sieben zu diesem
Inventar gehörenden Referenzen zeigen. Die Standardwerte des Release-Modus
bleiben `release-inventory` und `factory-audit`. Die interne Manager-Variable
`FACTORY_RELEASE_WORKER_IMAGES` wird aus dem geprüften Override erzeugt und
enthält die drei freigegebenen SHA-256-IDs. Teilinventare können keinen
vollständigen Release-Start freigeben. Die neuen Entwicklungsimages wurden
hier ausschließlich isoliert geprüft, nicht produktiv gestartet.

## Engineering-Nachbesserungen vom 02.12.2026

EA-001 bis EA-006 korrigieren persistente Auftragsabbrüche, die unveränderliche
Codex-Imagebindung, die strikte Codex-Kontingentvalidierung und die Aussagekraft
der Release-Prüfungen. Ursachen, Regressionen, tatsächlich geprüfte Images und
offene Abnahmegrenzen stehen im
[Engineering-Bericht](ENGINEERING-ANALYSE-2026-12-02-FIXES.md).
Die neuen Images sind Entwicklungskandidaten; ihre aktuelle Sicherheitsprüfung
bleibt wegen eines bereits im Ausgangsstand vorhandenen npm-`tar`-Befunds gesperrt.

Abbruchentscheidungen liegen dauerhaft unter
`WORKSPACES/.factory-cancellations/` im vertrauenswürdigen Manager-Bestand.
Dieser Ordner muss mit dem Workspace-Bestand gesichert und wiederhergestellt
werden. Job-Löschung, Acknowledgement und Retention löschen diese Entscheidungen
nicht; sie verfallen nicht automatisch. Ein abgebrochener Dispatch benötigt für
einen **neuen Auftrag** eine neue Run-ID. Ein normaler Retry hebt den Abbruch nicht auf.

## Prüfstand der Nachbesserungen vom 02.12.2026

Die sieben Befunde und die zusätzliche Verbesserung aus dem Code-Review vom
01.12.2026 sind umgesetzt. Prüfumfang, konkrete Nachweise und offene
Release-Blocker stehen im [Implementierungsbericht](CODE-REVIEW-2026-12-01-FIXES.md).
Die Entwicklungsimages sind nicht produktiv freigegeben. Die anschließende
[Sicherheitsnachbesserung der Kryptowerkzeuge](CRYPTO-SECURITY-2026-12-02.md)
dokumentiert den aktuellen Image- und Abnahmestand.

**Erweiterung: verschlüsselte Repository-Zugänge und ein Login je Provider.**
Neben den bisherigen URL-Dateien werden SOPS-/age-verschlüsselte JSON-Einträge
in `repos/*.repo` unterstützt. Der Entschlüsselungsschlüssel bleibt einmalig
auf dem Host, die Tokenpflege erfolgt im privaten Registry-Repository.
Alle Rollen dürfen dasselbe Provider-Login verwenden; jede Aufgabe startet
weiterhin einen frischen, spezialisierten Worker. Gleichzeitige Nutzung
desselben Loginprofils bleibt gesperrt.
Einrichtung, Tokenwechsel und Wiederanlauf: [REGISTRY-CREDENTIALS.md](REGISTRY-CREDENTIALS.md).

**Du gibst nur ein leeres, privates GitHub-Registry-Repository an.** n8n richtet
`README.md` und `repos/.gitkeep` beim Start ein. Jedes zusaetzlich ueberwachte
Repository wird durch **eine Datei `repos/<name>.repo` mit genau einer
`https://github.com/OWNER/REPO`-URL** oder einem verschlüsselten JSON-v2-Eintrag
registriert. Datei loeschen = nach dem
naechsten erfolgreichen Scan nicht mehr ueberwachen. Es gibt keine automatische
Repository-Suche. Kein KI-Worker ist fuer das Scanning noetig.

**Anleitung:** [GITHUB-REGISTRY.md](GITHUB-REGISTRY.md) und
[UPDATE-v5.16.md](UPDATE-v5.16.md). Die alte YAML-basierte Registry wird ab
v5.16 nicht mehr eingelesen. Factory v5.15 und fruehere Versionen sind weiter
in den historischen `UPDATE-v*.md`-Dateien dokumentiert.

---

# Historische Versionshinweise

Die folgenden Abschnitte zu v5.14 und älter beschreiben frühere Entwicklungsstände.
Für Neuinstallation und Upgrades gelten die aktuelle Anleitung in GITHUB-REGISTRY.md
und REGISTRY-CREDENTIALS.md. Insbesondere gelten heute ein gemeinsames Loginprofil
je Provider und `.repo`-Dateien als URL oder verschlüsseltes JSON v2.

# Factory v5.14 – Entwicklung als Eingangskategorie mit höchster Priorität

Die Factory hat **drei getrennte GitHub-Issue-Formulare** und pro Repository **drei Eingangsspalten** im Kanban:

1. **Entwicklung Eingang** – neue Entwicklungsaufträge, Architekturänderungen und Änderungen an laufender Entwicklung (`factory:development`), **höchste Priorität**.
2. **Bug Eingang** – Fehlerberichte (`factory:bug`), zweithöchste Priorität.
3. **Feature Eingang** – Feature Requests (`factory:feature`), dritte Priorität.

**Alle drei Haupt-Issue-Typen durchlaufen verpflichtend die Planungsphase.** Der Planner erstellt erst die Feature-/Entwicklungsbereichs- und Task-Unter-Issues, danach erst gibt n8n die Entwicklung frei. Die neuen Tasks erben `factory:development`, `factory:bug` bzw. `factory:feature`, damit die Priorität **über alle überwachten Repositories** in der SQL-Dispatch-Warteschlange erhalten bleibt. Bereits laufende Worker werden **nicht** unterbrochen.

Für eine Änderung an laufender Entwicklung erstellst du ein **Entwicklungs-Issue** mit Referenz auf das ursprüngliche Issue bzw. den PR. Rückfragen des Agents bleiben **Kommentare im jeweiligen ursprünglichen Arbeits-Issue**; bei `Rueckfrage` beendet sich der Container und erst dein manueller Wechsel nach `Bereit` startet einen frischen Worker.

Das Fach-Statusfeld des GitHub-Projects bleibt die einzige Prozesssteuerung. Der vorhandene Status `In Arbeit` bleibt für laufende Umsetzung bestehen; **Entwicklung Eingang** ist die neue Eingangskategorie, nicht ein weiterer Laufzeitstatus.

Historischer Migrationshinweis für v5.14 (heute nicht mehr anwenden): In **jeder** `repos/*.yaml` bei `kanban.columns` der Eintrag `development_intake: Entwicklung Eingang` zu ergänzen. Siehe [UPDATE-v5.14.md](UPDATE-v5.14.md) und `registry-example/repos/`. Das Update liefert keine `.env` und ersetzt keine gespeicherten Logins.

---

# Factory v5.13 – Bug Reports und Feature Requests: getrennte Eingänge, gemeinsame Planung

Die komplette Factory bleibt ein einziges Docker-Compose-Deployment mit n8n, PostgreSQL,
GitHub-Registry, Agent-Manager und getrennten Codex-/Claude-/Gemini-Images.

**Jeder Bug und jeder Feature Request muss zuerst einen Planungs-Worker durchlaufen.**
GitHub-Formulare vergeben Typ-Labels (`factory:bug`, `factory:feature`); das Repository-Board
bekommt `Bug Eingang` und `Feature Eingang` als getrennte Statuskategorien.
Der Planner erstellt verknüpfte Fixbereich-/Feature- und ausführbare Task-Issues.
Erst wenn das übergeordnete Planungs-Issue auf `Erledigt` steht, werden Task-Issues
entsprechend ihren Abhängigkeiten auf `Bereit` gesetzt. Developer und Reviewer
sind immer neue, voneinander unabhängige Container.

**Priorität:** n8n beansprucht freie Jobs für Bug Reports und deren Fix-Tasks vor
Feature Requests. Bereits laufende Feature-Worker werden dabei nicht abgebrochen.

**Automatischer Planungsstart:** `intake.auto_plan_on_create: true` startet den Planner
bereits aus der Eingangsspalte (bei `agent.auto_execute: true` und globalem AutoRun).
Mit `false` bleibt die Eingangsspalte ein manueller Freigabepunkt: erst `Bereit`
startet die Planung. Bei `Rueckfrage` bleibt der Worker immer beendet; nach einer Antwort
wird das ursprüngliche Issue manuell auf `Bereit` verschoben.

**Start:** [UPDATE-v5.13.md](UPDATE-v5.13.md); Beispielkonfiguration:
`registry-example/repos/`; GitHub-Issue-Formulare werden bei Opt-in
(`intake.auto_install_forms: true`) idempotent im Ziel-Repository installiert,
sofern der Token die nötigen Schreibrechte besitzt.

---

# Factory v5.12 - Planning Issues and automatic Kanban boards

**GitHub controls the business state; n8n schedules and dispatches; AI agents are disposable.**

- A private registry repository lists monitored target repositories (`repos/*.repo`, URL oder verschlüsseltes JSON v2).
- Workflow 04 calls the internal `/boards/ensure` endpoint **before** scanning. Missing GitHub Projects v2 boards are created and linked to the repository; configured Status options and a Kanban view are added without replacing existing status IDs. Workflow 09 provides a manual recheck. No AI worker is used for board setup.
- Each root issue moved to `Bereit` is handled as a Planning Issue. One **fresh Planner worker** returns a feature/task breakdown. The adapter creates linked GitHub feature and task sub-issues, each initially in `Backlog`.
- The Planning Issue goes to `Erledigt` and is closed only after all child Issues were created and linked. Only then does the scheduled scanner release unblocked task issues to `Bereit`. Later tasks require their dependencies in `Erledigt`.
- New disposable Developer workers implement individual tasks in their own `factory/issue-N` branches. Independent reviewers check the PR; CI checks must pass before an enabled automatic merge. Questions stay as comments in the respective original issue; the worker exits. Moving `Rueckfrage` to `Bereit` creates another fresh worker.
- Auto-run and auto-merge remain disabled in `.env` until GitHub permissions, provider logins, CI and branch rules are verified. Repository execution settings come from the current central defaults.

**Start here:** [UPDATE-v5.12.md](UPDATE-v5.12.md); private registry examples: `registry-example/repos/`. The HTTP-only setup is for a trusted local network.

---

## Neu in v5.11 – Feature-/Bug-Pipeline

Siehe [UPDATE-v5.11.md](UPDATE-v5.11.md) für die komplette Konfiguration, GitHub-Rechte, CI-Checks, Branch-Protection und die v5.11-Installation.

**Issue → frischer Developer → eigener Branch/PR → frischer Reviewer + GitHub Actions → automatischer Merge.** Bei Befunden wird ein verknüpftes Fehler-Issue erstellt, der Commit als failed markiert und mit neuem Worker automatisch nachgebessert. Rückfragen bleiben Kommentare im Ursprungs-Issue und erfordern eine manuelle Kanban-Freigabe.

**Standardmäßig ist Auto-Merge deaktiviert.** Ein Aktivieren setzt ein korrekt konfiguriertes Ziel-Repository mit GitHub CI/Branch Protection sowie beiden GitHub-Zugangstoken und den KI-Anmeldungen voraus.

---

# Factory v5.10 – Manuelle Rueckfragen-Schleife via n8n

Die vollstaendige Factory enthaelt n8n, PostgreSQL, dynamische Codex-/Claude-/Gemini-
Worker, ein privates Registry-Repository, GitHub-Projects-v2-Board je Zielrepo,
Issue-Rueckfragen als Kommentar im Ursprungs-Issue und **zustandslose** Worker-Läufe.

**Aktuelle Dokumentation:** [GITHUB-REGISTRY.md](GITHUB-REGISTRY.md) und
[UPDATE-v5.10.md](UPDATE-v5.10.md).

**Besonders wichtig:** Tickets werden ausschliesslich ueber GitHub Projects Status
(Backlog, Bereit, In Arbeit, Rueckfrage, Review, Erledigt, Fehler) gesteuert.
Nach einer Rueckfrage schreibt der Agent ins **Original-Issue** und endet. Nur du
kannst einen neuen Lauf freigeben, indem du das Ticket **manuell auf `Bereit`**
verschiebst. Der naechste Worker wird stets frisch gestartet. Die `.env` und Daten
des laufenden Deployments beim Update **nicht ueberschreiben**.

---

# Factory v5.8 – Gesamtes Docker-Compose-Deployment

**Factory** ist das ganze Docker-Compose-Projekt. Die Weboberflaeche ist n8n
unter `http://localhost:5678` (lokaler HTTP-Testbetrieb ohne SSL).

## Bestandteile

| Service | Funktion | Host-Port |
| --- | --- | --- |
| n8n | Zentrale Orchestrierung und Weboberflaeche | 5678 (konfigurierbar) |
| postgres | Persistenz fuer n8n und GitHub Issue Inbox | keiner |
| workflow-sync | Importiert JSON-Workflows automatisch | keiner |
| agent-manager | Erstellt dynamisch Codex-, Claude- und Gemini-Worker | keiner |
| github-registry **NEU** | Liest private Repo-Registry und GitHub Issues | keiner |

Codex, Claude und Gemini werden in **separaten Docker-Images** verwaltet.
Die Agent-Container entstehen nur bei einem Auftrag, nicht als permanente Services.

## Bestehende Factory aktualisieren

Die bisherige `.env` **behalten**, sonst stimmen Datenbankpasswort und
`N8N_ENCRYPTION_KEY` nicht mehr mit den gespeicherten Daten ueberein.

```bash
cd ~/Documents
unzip -o ~/Downloads/factory-v5.8-github-registry-update.zip
cd factory
sudo ./factory.sh repair-env
sudo ./factory.sh config
sudo ./factory.sh start
```

**Aus dem Komplettpaket darf die `.env` bei einem Update nicht ueberschrieben werden:**
`unzip -o factory-v5.8-complete.zip -x 'factory/.env'`.

Fuer den GitHub-Registry-Dienst zusaetzlich die Anleitung
**`GITHUB-REGISTRY.md`** befolgen. Der Dienst startet auch ohne GitHub-Token,
aber meldet dann `needs_configuration` und fuehrt keine Scans aus.

## Neuinstallation

Im frisch ausgecheckten Repository einmalig die lokale Konfiguration erzeugen.

```bash
./factory.sh init
sudo ./factory.sh config
sudo ./factory.sh start
```

`init` erzeugt die Datenbank-, n8n- und Manager-Geheimnisse aus der Vorlage
`.env.example`. Bei einem Upgrade die vorhandene `.env` weiterverwenden.

Danach n8n einmalig einrichten. Die Workflow-JSON-Dateien werden automatisch
von `workflow-sync` in die n8n-Datenbank importiert. Das Auto-Publish fuer den
neuen GitHub-Monitor ist standardmaessig deaktiviert, bis du GitHub konfiguriert
hast. `FACTORY_GITHUB_AUTO_PUBLISH=true` aktiviert nur den neuen Scanner.

## Isolierte Claude-Reviews

Ein Claude-Reviewer erhält aus seinem Loginprofil nur einen gültigen
OAuth-Zugriffstoken mit begrenzter Restlaufzeit. Der Manager mountet weder das
Loginprofil noch dessen Refresh-Token im Reviewer. Auch Planner und andere
Claude-Leserollen erhalten ausschließlich den kurzlebigen Zugriffstoken.
Claude startet für Reviews in einem
leeren temporären Profil ohne Tools, Projektkonfiguration, Hooks oder
MCP-Server. Der Worker übergibt den vollständigen Text-Diff der gepinnten
Commits als Daten. Diffs über 160 KiB, Binäränderungen und zu große
Standalone-Snapshots werden abgelehnt. In diesem Fall den PR aufteilen
oder einen anderen Reviewer auswählen. Abgelaufene Zugangstoken lassen
sich über `./factory.sh auth-login claude <profil>` erneuern.

## Aufbewahrung von Worker-Ausgaben

Der Manager entfernt beendete Jobs und ihre Workspaces nach
`FACTORY_AGENT_RETENTION_SEC`. Bei GitHub-Pipeline-Jobs beginnt die Frist erst
nach Bestätigung durch die Registry. Endet ein Job ohne Bestätigung, wandert
sein Workspace nach der Frist `FACTORY_AGENT_ACK_GRACE_SEC` (Standard 7 Tage)
in `.factory-quarantine` unterhalb des Workspace-Stammverzeichnisses. Die
Manager-API `GET /jobs/quarantine` zeigt IDs und Zeitpunkte. Die Ausgaben
bleiben dort für `FACTORY_AGENT_QUARANTINE_RETENTION_SEC` (Standard 30 Tage)
zur Sicherung verfügbar. Der Manager protokolliert die Verschiebung und das
Löschen nach Fristablauf.

Quarantänisierte Jobs belegen keinen regulären Workspace-Platz mehr.
`FACTORY_AGENT_MAX_WORKSPACES` und `FACTORY_AGENT_MIN_WORKSPACE_FREE_MB`
begrenzen die Annahme weiterer Jobs. Quarantänedaten und laufende Worker
belegen weiterhin Speicher.

Die authentifizierte interne Manager-API `DELETE /jobs/<job-id>` entfernt
einen ausgewählten Container und Workspace auch manuell. Ausgaben aus
Installationen ohne Aufbewahrungsmetadaten können über die Job-ID auf diese
Weise entfernt werden. Die interne Manager-API verwendet Port 8080, die
Registry Port 8090.

## Abhängigkeits- und Lizenzinventar

Der Factory-Quellcode steht unter [Apache 2.0](LICENSE). Die Lizenz- und
Attributionsdaten der ausgelieferten Abhängigkeiten stehen im
[Drittanbieterinventar](THIRD-PARTY.md).

Die Worker verwenden gepinnte Basisimages, ein signiertes Debian-Snapshot
und die npm-Lockdateien in `worker/locks`. Die Registry prüft die Hashes
der Python-Wheels gegen `github-registry/requirements.lock`.
`./factory.sh repair-env` ersetzt die früher mitgelieferten `latest`-Werte
und die bekannten ungebundenen n8n- und PostgreSQL-Tags durch die Standard-Pins.
Für einen Versionswechsel müssen Dockerfile, Lockdatei und Vorlage
gemeinsam aktualisiert werden.

`./release-build.sh linux/amd64` baut die sieben Factory-Images in einem
eigenen, per Digest gepinnten BuildKit-Builder mit normalisierten
Dateizeitstempeln. `./release-inventory.sh <neuer-Ausgabeordner> <Image> ...`
erzeugt zu diesen Image-IDs SPDX-Daten, Lizenzdateien und
Schwachstellenberichte. `python3 release-audit.py release-inventory`
liest die Berichte und ordnet ihre Inhalte den Image-IDs zu. Mit
`--verify` vergleicht der Auditor das veröffentlichte Inventar mit den
lokal geladenen Docker-Images. `--rebuilt-prefix` bindet unabhängig
erzeugte Builds ein und `--runtime-project` vergleicht die laufenden
Compose-Dienste in einem angegebenen Projektverzeichnis mit dem Inventar.
`python3 release-runtime.py release-inventory` löst die Standardnamen für
frische und migrierte Compose-Konfigurationen auf. Die Nachweise liegen
im [Release-Inventar](release-inventory/images.tsv).

Für den Start mit den inventarisierten Linux/amd64-Images alle sieben
Images mit `./release-build.sh linux/amd64` erzeugen. Die Basis-Images sind
über `N8N_IMAGE` und `POSTGRES_IMAGE` per Digest festgelegt; die beiden
Dienst-Images enthalten zusätzlich die Korrekturen aus `security/`.
Beim normalen Start baut `factory.sh start` die lokalen Dienst-Images
`FACTORY_N8N_IMAGE` und `FACTORY_POSTGRES_IMAGE` selbst.
Für die Factory-Images gelten in `.env` diese Referenzen.

```dotenv
FACTORY_AGENT_IMAGE_PREFIX=factory-audit
FACTORY_AGENT_IMAGE_TAG=locked
FACTORY_AGENT_MANAGER_IMAGE=factory-audit-manager:locked
FACTORY_GITHUB_REGISTRY_IMAGE=factory-audit-registry:locked
FACTORY_N8N_IMAGE=factory-audit-n8n:locked
FACTORY_POSTGRES_IMAGE=factory-audit-postgres:locked
```

`./factory.sh start --release-images` vergleicht vor dem Start das
aufgelöste Compose-Modell einschließlich der Worker des Managers mit dem
[Runtime-Inventar](release-inventory/runtime-images.tsv) und prüft die
lokalen IDs und Plattformen. Compose verwendet die vorhandenen Images.

Der mitgelieferte PostgreSQL-Pin aktualisiert bestehende Installationen
mit dem vorherigen Standard-Pin auf 17.12. Bei bestehenden Datenbanken
gelten die Upstream-Hinweise zu betroffenen Indizes und inkrementellen
Backups. [PostgreSQL 17.12](https://www.postgresql.org/docs/17/release-17-12.html)

## Neue GitHub-Steuerung

```bash
sudo ./factory.sh github-health   # Registry-Dienst und Issue Inbox pruefen
sudo ./factory.sh github-scan     # Sofort scan ausloesen
sudo ./factory.sh github-events   # Offene Tickets anzeigen
sudo ./factory.sh github-logs     # Fehler und Scanprotokoll
```

Ein **privates** GitHub-Registry-Repository enthaelt `repos/*.repo`, eine Datei
je ueberwachtem Repository: URL oder SOPS-/age-verschlüsseltes JSON v2.
Der Classic-Zugang bleibt im Steuerungsdienst, der age-Key im Manager.
Auftragsausführung benötigt eine gesonderte AutoRun-Freigabe. Details: `GITHUB-REGISTRY.md`.

## Bestehende Factory-Werkzeuge

```bash
sudo ./factory.sh smoke all                  # Worker starten ohne AI-Login
sudo ./factory.sh auth-login codex default   # ChatGPT-Login (spaeter)
sudo ./factory.sh auth-login claude default  # Claude Code-Login (spaeter)
sudo ./factory.sh auth-login gemini default  # Gemini CLI-Login (spaeter)
sudo ./factory.sh update-worker codex        # Nur Codex neu bauen
sudo ./factory.sh update-worker claude       # Nur Claude neu bauen
sudo ./factory.sh update-worker gemini       # Nur Gemini neu bauen
sudo ./factory.sh workflows-check            # Gemountete Workflow-JSONs pruefen
sudo ./factory.sh workflows-sync-status      # Automatischen Import pruefen
sudo ./factory.sh reset-data --dry-run        # Vorschaumodus fuer Factory-Reset
sudo ./factory.sh reset-data                  # Factory-Bind-Daten nach Bestaetigung loeschen
sudo ./factory.sh stop                       # Gesamtes Deployment stoppen
sudo ./factory.sh status                     # Status anzeigen
```

Der Reset leert weiterhin die registrierten Bind-Datenverzeichnisse und auch
die GitHub-Issue-Inbox, weil diese im PostgreSQL-Bind-Mount liegt. Deine
lokalen JSON-Dateien, die gesamte Factory-Konfiguration und die privaten
GitHub-Registry-Dateien und das separate age-Schlüsselverzeichnis werden nicht geloescht.

## Docker-Netzwerke

- `factory_internal`: n8n, postgres, workflow-sync, agent-manager,
  github-registry; internes Bridge-Netz ohne direkten Internetzugriff.
- `factory_egress`: n8n, github-registry und dynamische Worker erhalten
  ausgehenden Internetzugriff fuer GitHub und KI-Login.
- Einzig n8n besitzt einen konfigurierbaren Host-Port.
- Alle dauerhaften Factory-Daten verwenden konfigurierbare Bind-Mounts.
- Docker-Socket exklusiv beim Agent-Manager, nicht bei n8n oder github-registry.

**Ohne SSL bitte keine oeffentliche Erreichbarkeit im Internet konfigurieren.**

## Dateien

```
factory/
  compose.yaml
  .env                         # lokal, geheim, NICHT einchecken
  .env.example
  factory.sh
  n8n-workflows/              # automatischer Import in n8n
  github-registry/            # neuer REST-Reader und Issue-Inbox
  registry-example/repos/     # VORLAGEN fuer separates privates GitHub-Repo
  manager/                    # Docker Worker Control API
  worker/                     # separate Provider Images
  workflow-sync/              # automatischer n8n Workflow-Import
  tests/
  data/                       # Bind-Daten; NICHT im Komplettpaket
```

## Versionshinweise und Tests

`CHANGELOG.md`, `GITHUB-REGISTRY.md`, `WORKFLOWS-README.md`,
`UPDATE-v5.8.md`.

Automatisierte Python- und Bash-Regressionstests pruefen Schema, YAML-Filter,
Worker-Management, Env-Reparatur und Workflow-Import. Ein vollstaendiger
Live-Test auf GitHub und Docker muss auf dem Host erfolgen.


## KI-Kontingente: Factory 10

Die Factory prüft fällige Login-Profile jede Minute in kurzlebigen
Statuscontainern; die Messung bleibt höchstens 300 Sekunden frisch.
`sudo ./factory.sh limits-refresh` startet fällige Prüfungen asynchron,
`sudo ./factory.sh limits-status` zeigt die Ergebnisse.

Codex nutzt `account/rateLimits/read`. Claude verwendet jetzt das gepinnte
Agent SDK 0.3.332 mit der offiziellen CLI 2.1.332 und dem strukturierten
nativen `/usage`-Bericht: 5h-, allgemeines Wochenfenster und tatsächlich
gemeldete Modell-/Oberflächenfenster. Das Kommando wird erst nach einem
Handschlag ohne Prompt freigegeben; nur ein erfolgreicher Abschluss mit
Null-Token-/Kostenledger ist ein positiver Nachweis. Gemini behält seinen
bisherigen interaktiven Statuspfad.

Claude-`unknown` blockiert auch bei globalem `UNKNOWN_POLICY=allow`.
Fehlende, erschöpfte oder alte Messungen erlauben keinen neuen Auftrag.
Alle relevanten Claude-Fenster zählen konservativ mit. Profile desselben
Abonnements teilen ihr Kontingent; Werte werden nicht addiert. Loginwechsel
entwerten alte Messungen. Es gibt keine Kontenrotation, Credits-Käufe oder
Schätzung verbleibender Jobs. Ein Statuswert reserviert kein Kontingent
und begrenzt keine Kosten während eines laufenden Jobs.

Unmittelbar vor dem ersten Claude-Modellstart prüft der Manager die Freigabe
nach Checkout und auch bei Dispatch-Wiederaufnahme erneut. Veraltete,
ungestartete Container geben ihr Profil für eine neue Statusabfrage frei;
die Run-ID und der Request-Hash bleiben für einen kontrollierten Retry erhalten.
Statusfehler werden pro Profil isoliert und mit begrenztem Cooldown behandelt.
Parallele automatische Aktualisierungen berücksichtigen unter der Erzeugungssperre
auch inzwischen abgeschlossene Messungen. Ungültige Zahlen, Zeitstempel und
übermäßig große oder tiefe Providerdaten führen kontrolliert zu `unknown`.

Die erste autorisierte Pro-Live-Prüfung deckte eine zusätzliche lokale
CLI-Startmeldung auf. Der Adapter behandelt nun ausschließlich deren eng
validierte Form; alle Kontingent- und Sicherheitsprüfungen bleiben erforderlich.
Den aktuellen Abnahmestand dokumentiert [Claude-Live-Abnahme](CLAUDE-LIVE-ABNAHME.md).

Die ausdrücklich autorisierte Live-Abnahme mit einem Claude-Pro-Testprofil ist
auf linux/amd64 bestanden; **BLOCK-001 ist für diese Konfiguration geschlossen**.
Die gemessenen Prozentwerte und Resetzeiten wurden vom Nutzer mit der offiziellen
Anzeige abgeglichen. Der reale Test bestätigte Null-Modellaufrufe und die Sperre
bei unterschrittener Mindestreserve. Max, andere Organisationen und ARM64 wurden
nicht real geprüft. Details: [Live-Abnahme](CLAUDE-LIVE-ABNAHME.md) und
[Vertrag, Authentifizierung und Rollback](UPDATE-claude-limits.md).
Die frühere Architektur ist in `UPDATE-v5.15.md` dokumentiert.


## Dienstidentitäten nach dem Pentest

`factory.sh init` erzeugt getrennte Registry-Tokens für Lesezugriff, Steuerung
und Administration sowie getrennte Datenbankpasswörter. `repair-env` ergänzt
die neuen Werte bei bestehenden Installationen. Beim Start sichert Factory
einen vorhandenen PostgreSQL-Cluster unter `backups/`, stoppt die Datenbank-
Clients und führt `database-setup` als einmaligen privilegierten Dienst aus.
Die Registry-Daten werden in die eigene Datenbank `factory_registry`
übertragen. n8n und Workflow-Sync verwenden getrennte Rollen in der n8n-
Datenbank. Die Registry-Laufzeitrolle hat ausschließlich Datenzugriff im
Registry-Schema. Das bisherige PostgreSQL-Konto bleibt für Wartung und
Migration im PostgreSQL-/Setup-Dienst.

Der Workflow-Sync importiert drei verschlüsselt gespeicherte
`httpHeaderAuth`-Credentials mit stabilen IDs `factory-registry-read`,
`factory-registry-control` und `factory-registry-admin`. Die mitgelieferten
Registry-HTTP-Knoten referenzieren diese Credentials. Der authentifizierungsfreie
Registry-Healthcheck liefert ausschließlich einen minimalen Status.
Tokens werden unabhängig vom Agent-Manager-Token erzeugt.

Worker übernehmen nur ausgewählte Auth-Dateien in ein frisches Job-Profil.
Änderungen und Token-Erneuerungen im Worker bleiben auf diesen Auftrag
begrenzt. Persistente Profile werden über den vertrauenswürdigen
`auth-login`-Befehl erneuert. Der Standard ist ein gemeinsames Profil `default`
je Provider für sämtliche Rollen. Jede Rolle startet einen frischen Container
mit eigener Sitzung und eigenem Workspace; derselbe Login wird nacheinander
verwendet. Gleichzeitige Modelljobs oder Probes desselben Profils bleiben
gesperrt. Explizite Sonderprofile bleiben unverändert und optional. Ein bloßer
Rollenwechsel erfordert keine neue Anmeldung. Bei Login, Import oder Logout
wird dagegen die Kontingentbindung invalidiert. Der Checkout erfolgt in einem
vorherigen kurzlebigen Container mit idempotenter Cleanup-/Recovery-Identität.
Der nachfolgende KI-Container erhält den Clone-Token weder als Umgebung
noch über einen Profilmount, auch bei Aufträgen ohne Repository. Login-Seeds
liegen außerhalb des eingebundenen Job-Verzeichnisses; Claude-Lesewerkzeuge
sperren zusätzlich Auth-, Seed- und Prozessdateipfade.

Auto-Merge benötigt für jeden erforderlichen Check eine Quellenbindung
und strikte, für Administratoren erzwungene Branch-Protection.
`FACTORY_GITHUB_DEFAULT_CHECK_SOURCES` enthält beispielsweise
`{"factory-tests":{"kind":"app","id":12345}}`. Die ID muss zur tatsächlich
verwendeten GitHub-App und zur Quellenbindung der Branchregel gehören.
Alternativ können Repository-Konfigurationen `pipeline.check_sources`
setzen. Ohne passende Bindung bleibt die Merge-Freigabe gesperrt.

Die Statusfeld-ID, Option-ID und der Änderungszeitpunkt des Statuswerts
binden Scan, Claim und Dispatch an dieselbe Kanban-Freigabe. Allgemeine
Änderungen der Projektkarte verschieben den Freigabezeitpunkt nicht.
Aufträge speichern Issue-Text und vor der Freigabe verfasste und zuletzt bearbeitete Kommentare
von Ownern, Mitgliedern oder Collaborators zusammen mit einem Digest.
Inhaltliche Änderungen nach der Kanban-Freigabe erfordern eine neue
Freigabe. Der Publisher prüft alle ausgehenden geänderten Dateien vor
einem GitHub-Schreibzugriff auf geschützte Pfade, Credential-Muster und
bekannte Dienst-Secrets. JSON, YAML und TOML werden zusätzlich strukturell
geprüft, einschließlich kodierter Schlüssel und Refresh-Tokens. Das gilt auch
für Nachbesserungen. Meldungen enthalten keine erkannten Secret-Werte.

Rework verwendet den kanonischen Review-Bericht aus PostgreSQL, gebunden an
PR, Head-SHA, Reviewbasis, Berichtsdigest und native Planrevision. Das verlinkte
Defekt-Issue dient der Anzeige; seine nachträglich bearbeitete Beschreibung
wird nicht zum Auftrag. Alte ungebundene Dispatches werden abgewiesen. Für
Altaufträge ohne kanonischen Bericht muss die Karte erneut nach Review bewegt
werden; ein neuer unabhängiger Review erzeugt die benötigte Bindung.

Die Strukturprüfung begrenzt YAML-Komposition, Merge-Expansion, Knoten,
Kanten und Tiefe. Gemeinsame Alias-Knoten werden einmal geprüft, Zyklen und
Budgetüberschreitungen blockieren vor dem ersten GitHub-Schreibzugriff.
Numerische YAML-Skalare sind zusätzlich vor der Typkonstruktion auf 256 rohe
Zeichen und 32 Doppelpunktssegmente begrenzt. Dies gilt für implizite Zahlen
und explizite `!!int`-/`!!float`-Tags, auch in Mapping-Schlüsseln. Größere
Zahlen erfordern eine manuelle Veröffentlichung; normale Strings bleiben
von diesem numerischen Limit unberührt.

Codex erhält verwaltete Leseverbote für `/auth/auth.json`, `/auth/config.toml`
und alle Login-Seed-Pfade. Sie gelten auch mit `--ignore-user-config` und
nach einem neuen CLI-Start; der vertrauenswürdige Client kann sich weiterhin
anmelden. Das Image enthält die Policy in `/etc/codex/requirements.toml`.
Der Manager weist alte Codex-Images ohne Policy-Kennzeichnung ab;
`factory.sh start` baut solche lokalen Images neu. Das Codex-spezifische
Seccomp-Profil erweitert das Docker-Standardprofil um die für Bubblewrap
benötigten Namespace-Aufrufe. Read-only RootFS, CapDrop ALL und
no-new-privileges bleiben aktiv. Ohne funktionierende Kernel-Sandbox wird
kein ungesicherter Ersatzmodus gestartet.

Der Standard-Pin verwendet n8n 2.50.3 mit den Korrekturen für
GHSA-w6f8-8qh4-h3j4 und GHSA-p3cc-p7wp-f2x7. `repair-env` aktualisiert den
vorherigen Standard-Pin 2.48.5. Ein vorhandener, gestoppter PostgreSQL-Cluster
wird vor der Rollenmigration gestartet und gesichert. Tabellengebundene
Sequenzen wechseln ihren Eigentümer zusammen mit der Tabelle; die
Eigentumsübertragung läuft in einer Transaktion.


Die Worker verwenden Debian Trixie, curl 8.23.0 und CPython 3.12.16.
Git erhält eine ABI-kompatible GnuTLS-libcurl; die curl-CLI verwendet die
aktuelle OpenSSL-libcurl. PostgreSQL erhält die signierten Alpine-Updates
und einen mit Go 1.27.4 neu gebauten gosu-Helfer. Das n8n-Dienst-Image
aktualisiert die betroffenen Systembibliotheken, npm und Markdown-it sowie
GraphicsMagick auf 1.3.49. Dessen Quellarchiv und signierte Build-Abhängigkeiten
sind per SHA-256 festgelegt; das daraus lokal erzeugte APK aktualisiert auch
die Paketdatenbank. WPG-Rekursion und SVG-Drawing-Commands enthalten die
aktuellen Herstellerkorrekturen.
Ein gezielter Zod-Backport erhält die Zod-3-Schnittstelle und begrenzt
die Arbeit an übergroßen bzw. fehlerhaften Collections; die enthaltene
Zod-4-Implementierung stammt aus dem korrigierten Release 4.6.6. Der zugehörige
CVE-2023-54404 wurde vom CNA zurückgezogen (REJECTED); der weiterhin sichtbare
GHSA-Scanner-Match wird separat dokumentiert. Die Collection-Härtung bleibt
erhalten. Aktuelle Herstellerhinweise stehen zusätzlich in
[vendor-advisories.json](release-inventory/vendor-advisories.json).

`python3 release-security.py release-inventory --scope full --verify` kontrolliert alle kritischen
Scanner-Matches sowie hohe Matches mit Herstellerfix. Verbleibende
versionsbedingte Scannerzuordnungen erfordern den Nachweis einer echten
Quellkorrektur für das konkrete Image, einschließlich Laufzeit-Dateihashes.
Die Prüfung ist in `release-audit.py --verify` und den Start mit
`--release-images` eingebunden. Ein unbekannter priorisierter Treffer
blockiert die Freigabe.

Für eigene Worker-Aufträge gilt der Protokollumfang von curl 8.23.0.
SFTP/SCP, LDAP, GSSAPI/Kerberos und zstd bleiben aktiviert; die früheren
Upstream-Protokolle RTMP und SMB gehören zu diesem curl-Stand nicht mehr.
Die Factory verwendet HTTPS für den Repository-Checkout.


## Vollständige und begrenzte Release-Prüfungen

Der zentrale Vertrag in `release_inventory_contract.py` verlangt für eine
vollständige Prüfung die sieben Komponenten `manager`, `registry`, `codex`,
`claude`, `gemini`, `n8n` und `postgres`. Leere, unvollständige, widersprüchliche
oder nicht an die Image-ID gebundene Inventare werden abgewiesen. Unterschiedliche
Service-Referenzen dürfen dieselbe Image-ID verwenden. Der Runtime-Nachweis
umfasst zusätzlich alle neun zugehörigen Compose-Services.

```bash
python3 release-security.py release-inventory --scope full --verify
python3 release-audit.py release-inventory --scope full --verify
python3 release-runtime.py release-inventory --scope full
```

Für eine gezielte Nachbesserung muss der Umfang ausdrücklich angegeben werden:

```bash
./release-inventory.sh --partial manager=factory-engineering-manager:locked -- /tmp/neues-manager-inventar factory-engineering-manager:locked
python3 release-security.py /tmp/neues-manager-inventar --scope partial --component manager=factory-engineering-manager:locked --verify
python3 release-audit.py /tmp/neues-manager-inventar --scope partial --component manager=factory-engineering-manager:locked --verify
```

Die Inventarerstellung ersetzt keine erforderlichen Quellkorrektur-Nachweise:
`remediation-evidence.json` und `curl-advisories.json` müssen die tatsächlich
geprüften Images und die geltende Sicherheitsrichtlinie dokumentieren.
Eine Teilprüfung erteilt keine vollständige Release-Freigabe. Alte Berichte,
die nur einen veränderlichen Tag ohne belastbare Image-ID enthalten, müssen in
einem neuen Verzeichnis erneut gescannt werden. Historische Nachweise bleiben erhalten.

Die JSON-Ausgabe trennt `verification_requested`, `inventory_scope` und die
Prüfungen pro Image. `passed`, `failed`, `not_run` und `not_applicable` bezeichnen
tatsächlich ausgeführte beziehungsweise fehlende Prüfungen. Die kompatible
Kennzahl `verified_runtime_hashes` ist nur wahr, wenn tatsächlich mindestens eine
vorgeschriebene Datei geprüft wurde; sie behauptet keine Dateiprüfung für Images
ohne solche Nachweise. Maßgeblich sind die Einzelresultate und `verified_files`.
Erforderliche fehlgeschlagene Prüfungen und priorisierte Scannerbefunde liefern
einen Fehlerstatus und einen Exitcode ungleich null.
