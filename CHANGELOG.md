## Engineering-Retest vom 02.12.2026 – SEC-001, EA-007 bis EA-010

- Containerunabhängiger persistenter Cleanup-Index für Abbrüche, Migration,
  Wiederanlauf nach Fehlern und erneute Bereinigung verspäteter Docker-Erzeugungen.
- Strikte Abbruchmetadatenvalidierung, auftragsbezogene Fehlerisolation und
  begrenzte Diagnose-/Retry-Wiederholungen; globale Speicherfehler bleiben fail-closed.
- Bekannte Codex-Erschöpfung vor Unknown; vorhandene Messwerte und Sperrflags
  bleiben im Envelope erhalten. Fehlende Bucket-Struktur kann keine Freigabe begründen.
- Alle Release-Runtime-Prüfungen verwenden die geprüfte Image-ID. Release-Starts
  pinnen neun Services und die dynamischen Worker; Nachkontrolle und sichere Fehlerausgabe.
- Vollständige relevante Upstream-TAR-Korrektur in CommonJS/ESM und den gebündelten
  Einstiegspunkten, mit Originalhash-Prüfung, korrekter Downstream-Version und Lizenz.
- Zusätzliche aktuelle n8n-/PostgreSQL-Befunde durch gezielte kompatible
  Sicherheitsupdates behoben; unveränderte Security-Policy, keine Waiver.
- Tatsächliche Tests, reproduzierbare Builds, SBOMs und Grenzen:
  [Retest-Bericht](ENGINEERING-ANALYSE-2026-12-02-RETEST-FIXES.md).

## Engineering-Analyse vom 02.12.2026 – EA-001 bis EA-006

- Persistente, atomar synchronisierte Abbruchentscheidungen für Checkout,
  erzeugte und laufende Modellcontainer; Recovery und Retention erhalten die Sperre.
- Codex-Images für Checkout, Modell und Kontingentabfrage an geprüfte Image-IDs
  gebunden; Wiederaufnahme prüft Dispatch-Zugehörigkeit und Credential-Policy.
- Strikter Codex-App-Server-Vertrag mit unabhängiger Manager-Validierung,
  begrenztem JSON und Zeit-/Reset-Prüfung unmittelbar vor dem Start.
- Zentraler vollständiger Release-Umfang und explizite Teilprüfungen;
  verbindliche Manifest-, Scanner- und Image-Identitätsprüfung.
- Aussagekräftige Runtime-Nachweise pro Image, einschließlich fehlgeschlagener
  und nicht ausgeführter Prüfungen; kein Erfolg allein durch angeforderten Modus.
- Regressionen, reproduzierbare Entwicklungsimages und reale Prüfergebnisse:
  [Engineering-Bericht](ENGINEERING-ANALYSE-2026-12-02-FIXES.md).
  Bestehender npm-`tar`-High-Befund bleibt Release-Sperre; keine produktive Freigabe.

## Kryptowerkzeuge – Sicherheitsneubau vom 02.12.2026

- SOPS und age aus denselben Upstream-Quellversionen mit Go 1.27.4 und
  korrigierten Go-Modulen reproduzierbar gebaut; keine Ausblendung von Scannertreffern.
- Toolchain-/Quell-Prüfsummen, vollständige go.mod/go.sum-Locks, statische Binaries,
  Build-Eingaben und Lizenznachweise; Compiler bleibt außerhalb des Laufzeitimages.
- Prüfergebnisse und reale Abnahmegrenzen:
  [Sicherheitsnachbesserung](CRYPTO-SECURITY-2026-12-02.md).

## Code-Review vom 01.12.2026 – Nachbesserungen

- CR-042/CR-046: Frische Zeitprüfung unmittelbar vor Claude-Starts;
  Probe-Fehler werden unter derselben Sperre und an Login/Versuch gebunden gespeichert.
- CR-047/CR-049: deterministische Checkout-Bereinigung bei Abbruch und Recovery,
  persistente Dispatch-Identität, freie globale Startsperre während Checkout;
  abgestimmte Zeitlimits von 240/330/360 Sekunden.
- CR-048: Codex-/Gemini-Kontingente an die tatsächliche Login-Revision gebunden;
  Login, Import und Logout invalidieren alte Messungen, Rollenwechsel nicht.
- CR-050/CR-051: Dokumentation gemeinsamer Profile korrigiert und einheitlicher,
  strikter URL-Vertrag für verschlüsselte Repository-Einträge.
- CR-052: Registry-Inhalte eines Lesevorgangs an einen unveränderlichen Commit gebunden.
- Ergebnisse und offene Release-Abnahme:
  [Implementierungsbericht](CODE-REVIEW-2026-12-01-FIXES.md).

## Verschlüsselte Repository-Tokens und gemeinsame Provider-Logins

- Rückwärtskompatible JSON-v2-Registry-Einträge mit SOPS 3.13.3 und age 1.3.2;
  Binärdateien für amd64/arm64 mit festen SHA-256-Werten und Lizenztexten.
- Pro Repository verschlüsselter Fine-grained Clone-Token. Entschlüsselung nur
  im Manager, mit MAC- und Repository-Bindung; kein Rückfall auf globale Tokens
  bei fehlerhafter Verschlüsselung. Der Token erreicht nur den Checkout-Helfer.
- Persistenter, schreibgeschützt im Manager eingebundener age-Key; automatische
  Nutzung nach Neustart. Explizite Schlüsselerstellung ohne Überschreiben und
  verdeckte Tokeneingabe; Reset schützt den Schlüsselbestand.
- Ein gemeinsames Loginprofil pro Provider für alle Rollen möglich und Standard
  bei Neuinstallation. Frische, spezialisierte Worker und Profilsperren bleiben.
- Bedienung und Grenzen: [REGISTRY-CREDENTIALS.md](REGISTRY-CREDENTIALS.md).
  Bestehende Release-Inventare dokumentieren weiterhin den früheren Release;
  neue Entwicklungsimages sind dadurch nicht als produktiv freigegeben.

## Claude-Live-Abnahme – Initialisierung nach Pro-Login

- CLI 2.1.332 meldet nach Anmeldung vor der Initialisierung
  `system/ui_invalidate` mit `event=ui.render`. Der Adapter akzeptiert exakt
  diese begrenzte Metadatenform mit passender Session und UUID.
- Keine Freigabe durch UI-Metadaten: Usage-Bericht, Tool-/MCP-Isolation und
  Null-Inferenz-/Abschlussprüfung bleiben erforderlich.
- Neuer Regressionstest einschließlich manipulierter Meldungen und fehlendem
  Usage-Bericht; echter SDK-Protokolltest enthält jetzt die Startmeldung.
- Status und tatsächliche Ergebnisse: [Live-Abnahme](CLAUDE-LIVE-ABNAHME.md).

## Claude-Limit-Monitor – CR-042 bis CR-045

- Abschließende Startfreigabe nach Vorbereitung und bei Recovery; Image-ID-Pinning,
  Bereinigung ungestarteter Container und alter Credential-Kopien bei erhaltener
  Dispatch-Identität. Laufende und abgeschlossene Jobs werden nicht neu gestartet.
- Profilfehler inklusive Image-, Auth-, Create- und Startfehler isoliert;
  datensparsame Fehler und persistenter, zeitlich begrenzter Cooldown.
- Fälligkeit, abgeschlossene Messungen, Belegung und Kapazität unter CREATE_LOCK
  erneut geprüft; manuelle Einzelabfragen behalten ihre Sicherheitsgrenzen.
- Defensive Zahlen-, Timestamp-, Typ-, Größen- und Tiefenvalidierung beidseitig;
  SDK-Pflichtfeld severity bleibt erhalten. Regressionen und Release-Nachweise
  siehe [Nachbesserungsbericht](CLAUDE-LIMITS-CR-042-045.md).
- BLOCK-001 bleibt offen; keine produktive Bereitstellung oder Veröffentlichung.

## Claude-Limit-Monitor – technische Umsetzung, Live-Abnahme ausstehend

- Gepinntes Agent SDK 0.3.332 mit unveränderter CLI 2.1.332, nativer Usage-
  Handshake ohne Prompt und strikte Null-Inferenz-/Terminalprüfung.
- Validierte 5h-/Wochen-/Scope-Fenster, Profilgeneration und Imagebindung;
  Claude unbekannt bleibt unabhängig von globalem allow gesperrt.
- Faire Probeplanung, 1-Minuten-Trigger bei 300s TTL, vollständige Fensteranzeige.
- Begrenzte Prozesse/Pipes, synthetische Regressionen und aktualisierte
  Release-Inventare; Freigabestatus siehe UPDATE-claude-limits.md.

## Factory v5.16 – URL-Allowlist und leerer Registry-Bootstrap

- Leeres privates GitHub-Repo automatisch via n8n initialisieren (README,
  `repos/.gitkeep`), ohne Repository-Discovery.
- User verwaltet pro Repo eine `.repo`-Datei mit exakt einer GitHub-URL.
- Loeschen der Datei beendet die Ueberwachung und deaktiviert nicht gestartete
  Ereignisse; bestehende GitHub-Daten bleiben bestehen.
- Board/Kanban/Issue-Formulare und Planning-Pipeline werden aus zentralen
  Factory-Defaults erstellt.
- GitHub-Scan, n8n-Orchestrierung, Worker- und Quota-Infrastruktur bleiben im
  selben Docker-Compose-Deployment.

---

## v5.15 – Kontingent-Monitor über status-only Provider-Container

- Eigene kurzlebige Codex-/Claude-/Gemini-Status-Container ohne Modell-Prompts.
- Codex App-Server-Quoten (prozentuale Belegung, Reset-Zeitfenster).
- Konservativ unbekannter Status bei fehlendem verlässlichem TUI-Quotenformat.
- Manager-API `/limits`, `/limits/refresh`, `/limits/check`, `/limits/availability`.
- Quotenprüfung vor GitHub-Kanban-Claim und nochmals vor Agent-Spawning.
- Neuer Workflow Factory 10 mit automatischem Scheduling und Import.
- Konfigurierbare Fail-Closed-Policy, TTL und Sicherheitsschwelle in `.env`.

## v5.14 – Entwicklung Eingang: höchste Priorität

- Neues GitHub-Issue-Formular `00-factory-development.yml` für neue Entwicklung und Änderungen an laufender Entwicklung (optional verknüpftes Issue/PR).
- GitHub-Label `factory:development` wird bei `github-boards-ensure` erstellt; Formular nur bei `intake.auto_install_forms=true` und nur wenn noch nicht vorhanden installiert.
- Kanban-Status `development_intake` (`Entwicklung Eingang`) wird pro Repository idempotent provisioniert; bestehende Karten und Status-IDs bleiben erhalten.
- Automatischer Intake startet **ausschließlich den Planner**. Keine ungeplante direkte Entwicklung; Rückfragen weiterhin im bestehenden Issue.
- Vererbte Herkunft `source=development` in den nativen Sub-Issues; neue Entwicklungs-Tasks können erst nach abgeschlossener Planung freigegeben werden.
- Globale Dispatch-Reihenfolge: **Entwicklung > Bug > Feature**; FIFO innerhalb derselben Priorität, keine Unterbrechung laufender Worker.
- Regressionsprüfungen für Intake, Label-Konflikte, Planung, Unter-Issues und Queue-Sortierung ergänzt.

---

## v5.13 – Typisierte Issue-Eingänge mit verpflichtender Planung und Bug-Priorität

- GitHub-Issue-Formulare für Bug Reports und Feature Requests mit bestehenden Typ-Labels.
- Idempotentes Anlegen fehlender Issue-Labels und optionaler Formulare in Ziel-Repositories.
- Zwei neue GitHub-Project-Statuskategorien `Bug Eingang` und `Feature Eingang`, falls fehlend.
- Optional automatischer Planungsstart direkt bei neuer Issue-Karte; alternativ Freigabe via `Bereit`.
- Pflicht-Planung vor Developer: Root-Issues können keine direkten Entwicklungsjobs erzeugen.
- Verknüpfte Fixbereiche/Feature-Gruppen und ausführbare Task-Unter-Issues; diese erben den Typ.
- `Bug` hat Vorrang vor `Feature` im technischen Job-Dispatcher (nicht-preemptiv).
- Keine Wiederaufnahme alter KI-Session; Rückfragen bleiben im ursprünglichen Ticket.
- Automatische Review-/CI-/PR-Pipeline aus v5.11 bleibt erhalten.

---

## Factory v5.12 - Automatic Kanban boards and issue-driven Planning Gate

- New n8n workflow 09 for manual board provisioning, plus mandatory board provisioning before every workflow 04 scan; no AI workers are used for setup.
- GitHub Projects v2 per monitored repository: create private project as needed, repository link, unique board view, missing Status options (including Planung), preserve existing option IDs.
- New optional repo YAML `planning.enabled`, `planning.provider`, `planning.max_tasks` and `kanban.auto_create`, `kanban.project_title`, `kanban.view_name`.
- A root planning issue receives a fresh `planner` worker; structured feature/task plan is validated and published as linked GitHub native sub-issues.
- Parent Planning Issue closes only when child publishing succeeded; task dispatch is gated on parent Done and dependency Done.
- Fix missing pipeline/planning settings in the event snapshot; add independent Codex, Claude and Gemini Planner profile mappings.
- n8n workflows auto-import and all previous Factory services remain in the same Compose deployment.

## v5.11 – Autonome Entwicklung, Review-Issues und CI-Merge-Gate

- Zwei Ticketarten (Features und Bugs) über dieselbe GitHub Projects v2 Kanban-Steuerung.
- Developer-Worker je Lauf frisch; trusted GitHub Data API Publisher pusht Code in `factory/issue-N` und eröffnet/aktualisiert Pull Requests, ohne einen GitHub-Schreibschlüssel an KI-Container zu geben.
- Frischer Reviewer prüft PR unabhängig, gibt JSON-Befunde und success/failure als GitHub Commit Status weiter.
- Bei fehlgeschlagenem Review/CI: verknüpftes `factory:review-defect`-Issue, Parent auf `In Arbeit`, Retry in neuem Container; begrenzte `max_review_cycles`.
- Merge-Workflow 08 prüft exakte CI-Checks, Head-SHA, Review-Ergebnis und GitHub-Branch-Schutzregeln; nach Merge Issue/QA-Defekte schließen.
- GitHub-Arbeitsverzeichnisse nur für den Registry-Publisher lesbar (Gruppenrechte); Containergrenzen und Daten-Bind-Mounts bleiben bestehen.
- Auto-Merge ist ausdrücklich opt-in (`FACTORY_GITHUB_AUTOMERGE_ENABLED=false` voreingestellt).

---

## v5.10 – Manuell freigegebene Rueckfrageschleife ueber n8n

- **Keine automatische** `Rueckfrage -> Bereit`-Umschaltung bei Kommentar oder Issue-Edit.
- Ausschliesslich manuell gesetzter GitHub-Projects-Status `Bereit` erlaubt n8n einen NEUEN Worker.
- Agent stellt Rueckfragen im bestehenden Issue, beendet Container und setzt `Rueckfrage`.
- Jeder frische Run prueft Antwort + aktuelle Issue-Beschreibung erneut; beliebig viele Rueckfragen.
- GitHub-Auftragskontext ist auf das Manager-Limit von 12.000 Zeichen begrenzt,
  neueste Kommentare werden bevorzugt.
- Striktes JSON-Ergebnisprotokoll fuer Issue-Worker, damit freie Textantworten
  nicht als erfolgreiches `Review` durchgehen. Manuelle Agent-API ist kompatibel.
- Keine neue Compose-Komponente, kein zweiter Worker zur Statusueberwachung.

## v5.9 – Issue-Status-zentrierte Factory
- GitHub Projects v2 `Status` als einzige fachliche Steuerung, kein Label-Ausloeser.
- Eigene Boards pro Repo mit konfigurierbarem Statusfeld und sieben Spalten.
- Neue Issues automatisch im Backlog, Ready-Karten in der n8n-Queue.
- Rueckfrage ausschliesslich als Kommentar im bestehenden Issue; Worker beendet.
- Menschliche Antwort oder relevante Titel-/Body-Aenderung -> Bereit -> neuer, zustandsloser Worker.
- n8n-Runner 07 mit kontrolliertem Start, Status-Polling und Ergebnis-Kommentar.
- Keine automatische KI-Ausfuehrung ohne doppelte Freigabe (globale .env + Repo-YAML).
- Developer/Tester-AutoRun bis GitHub-PR-Persistenz gesperrt.

## v5.8 (2026-11-18) – Privates GitHub Registry Repository

- Neuer `github-registry`-Dienst: lesender GitHub-API-Zugriff und YAML-Registry mit einer Datei pro Repo.
- Scans aus n8n via Factory 04, Issue Inbox via Factory 05, Health via Factory 06.
- Dedup/Scan-Checkpoints und Events im PostgreSQL-Schema `factory_registry`.
- Filter: enabled, open/closed/all, required/ignored labels, first-sync existing/new_only.
- Automatisches Publish fuer ausschliesslich Factory 04 optional via `FACTORY_GITHUB_AUTO_PUBLISH=true`.
- `factory.sh github-health|github-scan|github-events|github-logs`.
- Bestehendes `.env`-Upgrade ergaenzt optionale leere Werte korrekt.
- Keine neuen externen Ports und keine Aenderung der bestehenden Agent-Logins.

# Factory Changelog

## v5.7 - Destruktiver Datenreset mit Sicherheitspruefungen

- `./factory.sh reset-data` (Alias `reset`) setzt das komplette persistente
  Factory-Deployment zurueck, laesst aber Projektcode, `.env` und Workflow-JSON
  unangetastet.
- `--dry-run` zeigt alle betroffenen Host-Pfade ohne Aenderung.
- Interaktive Bestaetigung `RESET-FACTORY`; skriptgesteuerte Nutzung nur mit
  `--yes --confirm RESET-FACTORY`.
- Erlaubte Reset-Wurzeln stehen in `FACTORY_RESET_ALLOWED_ROOTS`, Standard
  `./data`. Keine Symlinks, ueberschneidenden Mounts oder zu breiten Verzeichnisse.
- Docker muss erfolgreich heruntergefahren werden, bevor geloescht wird.
- Fuenf Data-Bind-Mounts werden geleert; Workflow-Quellen werden explizit bewahrt.
- Neue Offline-Regressionstests fuer Fehler- und Schutzfaelle.

## v5.6 – Automatischer Workflow-Import beim Start

- Neuer Compose-Dienst `workflow-sync` (nur internes Netzwerk, ohne Docker-Socket).
- Automatischer Import neuer/geaenderter JSON-Dateien ueber n8n Server CLI.
- Read-only-Workflow-Quelle, eigener bind-gemounteter persistenter Import-State.
- Erneuter Start ueberschreibt keine unveraenderten Workflows.
- Retry nach n8n-Neustart bzw. sobald das Administratorkonto eingerichtet ist.
- Neue `.env`-Variablen und `./factory.sh workflows-sync-status`.
- `./factory.sh workflows-import` bleibt fuer bewussten Force-Import verfuegbar.

## v5.5 – Workflow-Import in n8n

- `./factory.sh workflows-import` registriert die gemounteten JSON-Dateien direkt in der n8n-Datenbank.
- Feste Workflow-IDs verhindern doppelte Datensaetze bei wiederholten Imports (Achtung: Reimport ueberschreibt UI-Aenderungen).
- `FACTORY_N8N_IMPORT_PROJECT_ID=owner` (optional: konkrete Projekt-ID) steuert die Zuordnung.
- `workflows-check` prueft weiterhin nur den Mount; `workflows-import` ist ein separater expliziter Schritt.
- Keine automatische Ausfuehrung oder Freischaltung von Workflows; keine neuen Container erforderlich.

# Factory – Änderungsprotokoll

## v5.4 – Workflow-Bind-Mount

- Alle `n8n-workflows/*.json` des Factory-Projektverzeichnisses sind im n8n-Container
  unter `/home/node/.n8n-files/workflows` schreibgeschuetzt verfuegbar.
- `FACTORY_N8N_WORKFLOWS_DIR` in `.env` steuert den Host-Pfad; fehlende Variable
  wird bei `./factory.sh repair-env` ergaenzt.
- `./factory.sh workflows-check` prueft im laufenden n8n-Container die Lesbarkeit
  und JSON-Gültigkeit der Dateien.
- Die drei n8n-Workflows aus v5.3 sind im Gesamtpaket enthalten.
- Es findet kein automatischer Import in die n8n-Datenbank statt.

## v5.3 – n8n-Workflows

- Systemstatus, manueller Agent-Auftrag mit Polling und provideruebergreifender Smoke-Test.

## v5.2 – Konfigurationsreparatur und Gesamtarchiv

- Vollständiges Deployment mit konsistenter Compose-Datei und zugehöriger `.env`.
- `POSTGRES_PASSWORD` und älteres `FACTORY_DB_PASSWORD` als synchronisierte Aliasse.
- Auch die Aliasnamen für Benutzer/DB (`FACTORY_DB_NAME` / `FACTORY_DB_USER`) werden unterstützt.
- Neues `./factory.sh repair-env` (Alias `upgrade-env`) ergänzt fehlende Einstellungen,
  bewahrt bestehende Secrets und sichert die alte `.env`.
- Konkurrierende, unterschiedliche DB-Passwörter werden nicht automatisch geändert.
- `./factory.sh stop` verwendet Docker-Projektlabels und funktioniert bei unvollständiger `.env`.
- Bestehender Workspace-Berechtigungsfix v5.1 bleibt enthalten.
- Drei unabhängig aktualisierbare Worker-Images, Bind-Mounts, getrennte Netzwerke bleiben bestehen.
- Offline-Regressionstests für DB-Alias, widersprüchliche Werte und defekte `.env` ergänzt.

## v5.1 – Berechtigungen

- Workspace-Reihenfolge `mkdir -> chmod -> chown`; kein `CAP_FOWNER` nötig.
- `doctor` und `repair-workspaces` ergänzt.

## v5 – Bind-Mounts und interne Netzwerke

- Konfigurierbare Host-Verzeichnisse für PostgreSQL, n8n, Login-Profile und Workspaces.
- Separates internes Netz und Internet-Egress-Netz.

## v4 – Multi-Provider Worker

- Eigenständige Images für Codex, Claude Code und Gemini CLI.
