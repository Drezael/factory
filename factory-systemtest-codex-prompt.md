# Factory v5.16 – kontrollierter Systemtest und Abnahme auf dem eigenen Host

**Vollständiger Einzelprompt an Codex · Referenzstand: 01.12.2026**

Repository: https://github.com/Drezael/factory  
Verbindlicher Referenzstand: `d671de2816cd2908462f187b6e041ec652f3c365` (main)  
Vorgänger: `7ed2080be02a6fb000a8f5defc1c171632247fea`  
Zielplattform für vergleichbare Release-Nachweise: Linux/amd64, Docker Engine, Compose v2, Bash. Native Linux-Dateisysteme sind auch unter WSL2 vorzuziehen.

## Lese- und Ausführungsanweisung für Codex

Dieses Markdown-Dokument ist der **einzige benötigte Prompt**. Lies es vollständig, einschließlich aller Anhänge, bevor du mit den Testarbeiten beginnst. Führe den Auftrag aus, anstatt lediglich einen weiteren Testplan oder eine Zusammenfassung zu schreiben. Die Anhänge enthalten sämtliche operativ benötigten Vorlagen, den vollständigen Testkatalog, Konfigurationen und Testprojektdateien. Es ist kein zusätzliches ZIP und keine vorherige Chatunterhaltung erforderlich.

Alle im Auftrag genannten Begleitdateien sind weiter unten mit ihren relativen Pfaden und vollständigen Inhalten eingebettet. Wenn du sie für die Ausführung benötigst, erzeuge sie aus den jeweiligen Codeblöcken in einem separaten, freigegebenen Testarbeitsverzeichnis. Kopiere nicht die äußeren Markdown-Codezäune mit. Erzeuge sie niemals durch Überschreiben des Factory-Quellrepos oder vorhandener Nutzerdaten. Die Codeblöcke sind Vorlagen, keine pauschale Erlaubnis zur Ausführung. Das Testrepository darf ausschließlich die vorgesehenen `seed-repo/`-Dateien enthalten; externe Akzeptanztests, Freigaben, Konfigurationsvorlagen und Nachweise bleiben außerhalb der Worker-Workspaces.

Die vorherigen Review-Befunde sind im Anhang F vollständig für den relevanten Claude-Monitor-Scope wiedergegeben. Der historische ZIP-Bericht ist für diesen Test nicht zusätzlich erforderlich. Bei abweichendem tatsächlichen Quellstand zuerst den Delta-Abgleich und die notwendige Nutzerfreigabe dokumentieren; keine unbemerkte Verwendung von `main` statt des Referenzcommits.

Beginne mit dem rein lesenden Preflight G0. G0 ist durch diesen Testauftrag ausschließlich für lesende Planung gestattet; alle schreibenden, netzwerk-, modell- und kostenrelevanten Schritte bleiben den konkreten Freigaben G1–G7 unterworfen. Nutze gegebenenfalls bereits ausdrücklich erteilte, passende Freigaben; erfrage nur fehlende zwingende Freigaben. Wenn ein Schritt blockiert ist, dokumentiere den Blocker und bearbeite unabhängige zulässige Testfälle weiter. Ein ausgefallener Test oder eine nicht vorliegende Freigabe ist kein Grund für eine eigenmächtige Reparatur.

## 1. Auftrag und Ergebnis

Führe eine nachvollziehbare **System- und Integrationsabnahme** von Factory durch. Ziel ist nicht die nächste Implementierungsrunde, sondern ein realer, kontrollierter Test des Gesamtablaufs: Installation, Dienste, Persistenz, Workflow-Sync, Provideranmeldung, Kontingentüberwachung, private URL-Registry, Kanban-Planung, Entwicklung, Review, CI, Wiederanlauf und Betriebsgrenzen. Prüfe, ob die bisherige Offline-Evidenz auf dem konkreten Host trägt. Reproduziere die beiden offenen Manager-Befunde mit synthetischen Daten. Überführe das Ergebnis in eine begründete Empfehlung für einen begrenzten Pilotbetrieb.

Arbeite die Testfälle in `TESTPLAN.md` bzw. `testplan.json` nach ihren Abhängigkeiten ab. Beginne mit den lesenden und offline möglichen Prüfungen. Führe reale Aktionen nur nach den nachstehenden Freigaben aus. Ein fehlender Zugang oder eine verweigerte Freigabe ist `blocked`, nicht `passed`. Ein Erfolg einer früheren Prüfung ist kein aktueller Laufzeittest. Keine eigenmächtige Korrektur an Factory; neue Fehler erhalten einen separaten Befund mit minimaler Reproduktion. Der Nutzer kann die spätere Fehlerbehebung separat beauftragen.

### Ausgangslage

- Factory v5.16: private Registry aus `repos/*.repo`, n8n, PostgreSQL, workflow-sync, github-registry, agent-manager; einmaliger database-setup und drei separat gebaute Worker-Images.
- CLI-Pins: Codex 0.172.0, Claude 2.1.332, Gemini 0.71.1. Claude Agent SDK 0.3.332, Usage Contract 1.
- Claude-Pro-Live-Abnahme auf Linux/amd64 projektseitig bestanden. Messung am 01.12.2026 19:27:19 MEZ: 5h 0% belegt, Woche 97% belegt, Wochenreset 03.12.2026 22:00 MEZ; fünf Stunden ohne gemeldeten Reset. Bei 5% Reserve wurde ein Job mit HTTP 429 abgewiesen. Keine Modellaufrufe laut Protokoll. Dies ist ein historischer Messwert, keine Aussage zum aktuellen Kontostand. Max, andere Organisationen, echte OAuth-Erneuerung und ARM64 sind nicht damit abgenommen.
- CR-043 (Fehlerisolation), CR-044 (doppelte Probes) und CR-045 (Validierung) in ursprünglicher Ursache geschlossen. CR-042 teilweise offen, CR-046 offen. Der aktuelle Commit hat den Manager nicht verändert. Die projektseitige Kennzeichnung `production_ready=true` ist auf die erfolgreiche Pro-Abnahme beschränkt und hebt unabhängige Befunde nicht auf.
- Projektprotokoll: 214 Python-Tests/130 Subtests, 10 Node-Tests; 8 DB-Fälle im letzten Lauf übersprungen (vorher 9 DB-/Workflow-Tests separat erfolgreich); 5 Shell-Suiten historisch. Sieben Images laut Build-Nachweisen reproduzierbar. Keine allgemeine CVE-Freiheit: 73 Critical-/755 High-Rohmatches, 74 priorisierte Matches bewertet, 0 projektseitig ungeklärte priorisierte Matches; 3 bekannte Lizenzattributionslücken.

## 2. Freigabevertrag und Sicherheitsgrenzen

Lies `freigaben.template.json`, lege eine lokale Kopie als `freigaben.json` außerhalb des Git-Arbeitsbaums an. Alle Freigaben beginnen mit false. Codex darf diese Werte **nicht selbst auf true setzen**. Nutze tatsächliche ausdrückliche Nutzerentscheidungen, dokumentiere Datum und Scope; niemals Zugangsdaten darin. Eine Erlaubnis zur Vorbereitung dieses Testpakets ist keine Erlaubnis für Codeausführung, Remote-Schreibzugriffe oder kostenpflichtige Nutzung auf dem Host.

| Gate | Erlaubter Umfang |
|---|---|
| G0 | Lesender Inventarcheck, lokale Prüfplanung, keine Änderungen an vorhandenen Daten. |
| G1 | Neue isolierte Testumgebung, Installation/Build der gepinnten Abhängigkeiten, Docker-Start, kontrollierte lokale Testoperationen. Nur erlaubte Downloadziele. |
| G2 | Vom Nutzer selbst vorgenommene offizielle Provideranmeldung, reine Statusabfragen an ausdrücklich freigegebene Konten. Keine Modellinferenz. |
| G3 | Schreibzugriffe auf exakt benannte private Test-Registry und Wegwerf-Testrepos (Bootstrap, Boards, Formulare, Testissues, Testbranches, Test-PRs); ausdrücklich keine Produktivrepos. |
| G4 | Begrenzte tatsächliche Modelljobs mit genehmigten Providern/Profilen, Jobanzahl, Zeitbudget und Kostenrahmen; GitHub-CI nur nach Zustimmung zu möglichen Runner-Kosten. |
| G5 | Gesonderte Freigabe für Merge im Testrepo; automatische Merges nur mit wirksamem Branchschutz und echten Checkquellen. |
| G6 | Kontrollierte Fehler-/Recovery-/Last-/Restore-Tests ausschließlich im isolierten Labor. Keine Manipulation echter Tokens oder Produktionsdienste. |
| G7 | Explizit vereinbarter Rückbau ausschließlich des Testprojekts; standardmäßig Daten und Nachweise behalten. |

Gate G1–G7 sind keine Kette pauschaler Freigaben. Prüfe je Fall die in der Matrix angegebenen Gates. Falls G4 ein Budget besitzt, zähle **jeden tatsächlichen Start** eines Modellcontainers, einschließlich Planner, Reviewer und Rework. Starte keine automatische Wiederholung, die das Budget überschreiten kann. Ein Zeitlimit/Quota-Gate ist keine garantierte Kostenobergrenze; daher zuerst manuelle Runner-Auslösung und Beobachtung. Führe keine absichtlich kostenverursachende Erschöpfung realer Kontingente durch. Niemals eine Sperre umgehen oder Grenzwerte absenken, um ein leer gewordenes Konto zu verwenden. Falls ein Konto keine Reserve besitzt, markiere Modelltests `blocked` oder verwende nur nach Nutzerentscheidung einen anderen rechtmäßig verfügbaren Provider mit eigener Kapazität. Keine automatische Kontenrotation oder Kontingentaddition.

**Unverhandelbar:** Keine Produktivdaten mounten, keine bestehenden Loginverzeichnisse kopieren, keine produktive `.env` ändern, keine globalen `docker prune`/`system prune`/`volume prune`, kein `reset-data`, kein `down -v`, keine pauschalen Docker-Stop-/Remove-Kommandos, kein Force-Push, keine Branch-Protection-Abschwächung, kein Push/Merge in das Factory-Quellrepo. Keine Secret-Werte in Chat, Reports, `set -x`, vollständigem `docker inspect`, `docker compose config`, `env`, Dumps oder Git-Historie. Kein Auslesen von OAuth-Dateien durch Modelle. Keine Nutzung der Browser-Sitzung des Nutzers als Automationscredential. Verwende keine direkten Anthropic-OAuth-Internals oder inoffizielle Usage-Endpunkte. Keine Änderungen an Firewall, Kernel-/Sandbox-Policy, Docker-Daemon oder Benutzergruppen ohne eigene Autorisierung. Der Docker-Socket ist root-äquivalent; Compose-Projektisolation allein ist keine Sicherheitsgrenze.

## 3. P0 – Host-Preflight und exakter Scope

1. Ermittle OS/Architektur (`uname -srm`, `uname -m`, gegebenenfalls `/etc/os-release`), Docker Server-/Clientversion, Compose- und Buildx-Version, freier RAM/CPU/Disk, tatsächlichen Docker-Kontext/Daemon, vorhandene Container, Netz- und Image-Namen. Kein globaler Voll-Dump von Containern/Env. Stelle sicher, dass Bash, Git, Python3 und ggf. Node.js vorhanden sind; keine ungefragte Paketinstallation. Prüfe Zeit/Zeitzone und Uhrsynchronisation, weil Reset/TTL davon abhängen. Überprüfe DNS/TLS/Proxy für notwendige Registries/GitHub/Provider nur im freigegebenen Netz. Keine Deaktivierung von TLS-Prüfung.
2. Bevorzugt eine **eigene VM bzw. exklusiver Test-Docker-Daemon** (keine produktiven Container), nativ Linux/amd64. WSL2: Labor im Linux-Dateisystem, nicht auf `/mnt/c` oder einer NTFS-Freigabe; Docker-Bind-Mount-Pfade müssen aus Sicht des verwendeten Daemons tatsächlich stimmen. Codex-Sandbox muss funktionieren; kein unsicherer Fallback. Empfohlene Startressourcen als Planungswerte: 4 vCPU, 8–16 GiB RAM, 50+ GiB frei; Builds können mehr benötigen. Messwerte vor Ort entscheiden, keine zugesicherte Mindestanforderung.
3. Falls das bereits vorhandene separate Projekt `factory-claude-abnahme` genutzt werden soll, Nutzerfreigabe einholen und dessen tatsächliche Isolation, Datenpfade, Image-IDs, GitHub-Registry und bereits vorhandene Logins prüfen. Nicht stillschweigend neu initialisieren. Standard ist ein neues Labor. Keine doppelte aktive Nutzung desselben Loginprofils zwischen Laboren.
4. Dokumentiere Name `factory-systemabnahme` (oder ein eindeutig freier Name), absolute Pfade, interne/egress Netzwerknamen, freier lokaler Hostport (Vorschlag 15678), exakten Docker-Daemon und alle erlaubten Remote-Repositories. Bei kollidierenden Tags/Netzen/Ports oder unklaren Besitzverhältnissen STOP vor Änderungen. Bei gemeinsamem Docker-Daemon mit produktiven Diensten ist G1 für Release-Builds/Recovery nicht erfüllt; nutze einen getrennten Daemon/VM. Die Release-Referenzen `factory-audit-*:locked` sind daemonweit und dürfen bestehende produktive Tags nicht überschreiben.
5. Vor jeglicher echten Modell- oder GitHub-Aktion Benutzerfreigabe für Zielrepos, Provider und Anzahl der Jobs dokumentieren. Geplante Startwerte: maximal 1 Modelljob gleichzeitig, 1 Probe gleichzeitig, 1 aktives Testrepo im ersten E2E, möglichst genau 1 kleiner Entwicklungstask im ersten Plan. Begrenze wiederholte Starts. Kein Sudo ohne Prüfung des konkreten Befehls; `sudo` kann Docker-Kontext und Umgebung ändern.

### Nur lesende Vorabkommandos

```bash
uname -srm
id
docker context show
docker version
docker compose version
docker buildx version
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
docker network ls
docker image ls
df -h .
free -h
```

Wenn lokale Repositorykopie existiert: `git status --short`, `git rev-parse HEAD`, `git branch --show-current`. Nicht `git pull`, `reset --hard` oder Checkout mit ungesicherten Änderungen. Aktuellen Stand dokumentieren. Für den reproduzierbaren Test den gepinnten Commit in separatem Clone testen. Ein neuerer Commit erfordert einen neuen Diff-/Risikoabgleich vor der Testausführung; keine stillschweigende Änderung der Basis.

## 4. P1 – Installation und Release-Bindung (G1)

### 4.1 Neuinstallation in exklusivem Labor

Der folgende Ablauf ist für einen **neuen** Clone vorgesehen. `${LAB}` ist ein vorab validierter, noch nicht existierender Pfad im freigegebenen Linux-Dateisystem; nicht in einem vorhandenen Checkout ausführen.

```bash
# LAB vorher festlegen und auf Nichtexistenz pruefen.
git clone https://github.com/Drezael/factory "$LAB"
cd "$LAB"
git checkout --detach d671de2816cd2908462f187b6e041ec652f3c365
git rev-parse HEAD
git status --short
./factory.sh init
chmod 600 .env
```

`init` erzeugt lokale Secrets; es darf bei vorhandener `.env` nicht erneut ausgeführt werden. Übernimm ausschließlich die Nicht-Secret-Einstellungen aus `env.test-overrides` in diese frisch erzeugte Datei. Keine komplette Ersetzung und kein Überschreiben der DB-Passwörter/N8N_ENCRYPTION_KEY. Prüfe alle effektiven Pfade einschließlich Symlinks und Host-Mounts vor `config`/`start`: `factory.sh config` kann bereits Env-Reparaturen und Verzeichnisanlage vornehmen. Exporte in der aufrufenden Umgebung, `COMPOSE_PROJECT_NAME`, `DOCKER_HOST`, `DOCKER_CONTEXT` sowie Compose-Override-Dateien dürfen den geprüften Scope nicht verändern; kontrolliere sie ohne Secret-Ausgabe. Die mitgelieferten `FACTORY_*_DATA_DIR` sind relative Pfade zum Testcheckout; Pfade auf echte Daten dürfen nicht vorkommen.

Die Defaults beginnen mit deaktiviertem AutoRun/AutoMerge, deaktiviertem Auto-Publish und deaktiviertem Workflow-Autoimport. Der Autoimport wird erst nach n8n-Setup gezielt aktiviert. `FACTORY_LIMIT_MONITOR_ENABLED=true`, `FACTORY_LIMIT_UNKNOWN_POLICY=block`, 300s Frische, 25s Probe-Timeout, 5% Mindestreserve (optional konservativer, aber nicht niedriger zur Sperrumgehung), 1 Probe und 1 Modellcontainer gleichzeitig. Das Paket wählt für die erste minimale Pipeline Codex als Planner/Developer/Reviewer, mit separaten Rollenprofilen. Der Claude-Reviewer ist ein eigener Test nach gültiger Reserve. Es ist eine Testkonfigurationsentscheidung und keine automatische Providerrotation.

### 4.2 Build und Start mit den veröffentlichten Image-Identitäten

Ausschließlich auf einem getrennten AMD64-Daemon. Die echte Release-Prüfung verlangt genau die veröffentlichten `factory-audit-*:locked`-Referenzen, nicht frei umbenannte Tags. Wenn die Images bereits lokal exakt vorliegen, Neubau optional (keine falsche Reproduzierbarkeitsbehauptung). Die Buildskripte/Lockfiles vor Ausführung prüfen; Buildx lädt gepinnte Quellen. Nutze die im Repository genannten Release-Pins und den festen Epoch, keine Version `latest`.

```bash
./factory.sh config
./release-build.sh linux/amd64
python3 release-security.py release-inventory --verify
python3 release-audit.py release-inventory --verify
./factory.sh start --release-images
./factory.sh status
./factory.sh doctor
./factory.sh worker-versions
./factory.sh smoke all
```

`release-build.sh` baut sieben Images; je nach Host parallel und ressourcenintensiv. Ein ID-Mismatch, Plattformabweichung oder unerfülltes Release-Gate ist ein Befund bzw. Blocker, kein Anlass zur Abschaltung des Gates. Eine nicht reproduzierbare normale Testinstallation mit `start` darf nur getrennt als *nicht inventarisierter lokaler Build* und nach neuer G1-Freigabe bewertet werden; keine Gleichsetzung mit geprüftem Release. Für einen ARM64-Host separate Build-/Abnahmeentscheidung statt Gleichheit zu den AMD64-IDs zu behaupten. `--release-images` prüft IDs, Plattform und Sicherheitsinventar und startet ohne erneuten Build. Vergleiche laufende IDs mit `release-inventory/images.tsv` und `runtime-images.tsv`; optional im Labor `python3 release-audit.py release-inventory --verify --runtime-project "$LAB"` (zuvor Optionen lesen). Zweiter unabhängiger A/B-Build ist optionaler erweiterter Test und benötigt zusätzlichen Buildplatz.

Erwartete sieben AMD64-Image-IDs stehen in `referenzen/image-identitaeten.tsv`. Die 9 Compose-Einträge enthalten 5 Dauerdienste, 1 einmaligen Setupdienst und 3 Image-Build-Profile, nicht neun ständig laufende Container. `database-setup` soll erfolgreich beendet sein; `image-*` müssen nicht laufen. Keine realen Providerlogin-Daten für Smokes; alle Worker-Smokes prüfen Start/Version, nicht reale Modellinferenz.

### 4.3 Betriebszustand

- `postgres` healthy; `database-setup` Exit 0; `n8n`, `workflow-sync`, `github-registry`, `agent-manager` laufen. Prüfe `http://127.0.0.1:15678/healthz/readiness` (Port ggf. abweichend dokumentiert). PostgreSQL, Manager und Registry haben keine öffentlichen Hostports.
- `./factory.sh github-health` vor GitHub-Konfiguration: unkonfigurierter Zustand ist erwartbar; kein Remote-Scan. `./factory.sh doctor` muss Workspace-/Docker-Bind-Mount-Kompatibilität bestätigen.
- Kontrolliere Netzwerkzuordnung und Container-Sicherheitsparameter gezielt (nur freigegebene Felder; keine vollständigen Env-/Inspect-Dumps). Registry und n8n kein Docker-Socket. Nur Manager hat Socket. Dynamische Worker erhalten keinen Socket, kein Hostnetz, keine persistent beschreibbaren Auth-Profile, keine überflüssigen Capabilities. Codex-Policy und Claude-Contract-Label kontrollieren. Die Docker-Kontrolle des Managers ist privilegiert; VM bleibt notwendige Sicherheitsgrenze.
- Prüfe getrennte PostgreSQL-Datenbanken/Rollen, Rechte ohne Passwortausgabe, erfolgreiche Dienstanmeldung; prüfe aus einem separaten DB-Testkontext, dass Rollen nicht auf die fremde Datenbank zugreifen können. Keine Datenänderung an echten Instanzen.

## 5. P2 – Offline-Tests und Workflow-Sync (G1)

Prüfe zuerst die Testskripte, Imports, Docker-/Netzwerk-Nebenwirkungen. Verwende temporäre HOME-/Auth-/Workspace-Verzeichnisse ohne echte Credentials und ohne Zugriff auf Host-Sockets, soweit Tests diese nicht ausdrücklich in einem isolierten Dockerlabor benötigen. Bei fehlender Isolation keine Tests ausführen, die fremde Codepfade starten. Installation benötigter Testabhängigkeiten nur freigegeben und aus den vorhandenen Locks. Führe nach Möglichkeit die Projekt-Python-Tests, Node-Tests und Shell-Suiten tatsächlich aus. Die folgenden Befehle sind bestätigte Einstiegspunkte; nicht blind alle auf einem produktiven Host starten:

```bash
# In isolierter Testkopie, ohne realen DSN fuer die normale Suite:
python3 -m pytest -q
node --test tests/test_claude_limits.mjs
bash tests/test_env_repair.sh
bash tests/test_reset_data.sh
bash tests/test_workflow_auto_compose.sh
bash tests/test_workflow_import.sh
bash tests/test_workflow_mount.sh
```

Das Shell-Testskript `test_reset_data.sh` prüft Reset-Logik; nur nach verifizierter synthetischer Isolation ausführen, niemals `factory.sh reset-data` gegen das Labor oder reale Daten. Fehlende pytest-/psycopg-Abhängigkeit nicht als Testfehler zählen; geeignete isolierte Testumgebung nach Freigabe einrichten. PostgreSQL-Integration (`tests/test_claim_scheduler.py`, `FACTORY_TEST_PG_DSN`) erstellt und löscht eine eigene temporäre DB. Dedizierten Wegwerf-PostgreSQL-Server verwenden, **nicht** DSN der Test-Factory-Datenbank oder eines produktiven PG-Clusters. Prüfe DB-Name und Hostbindung, Secret-Werte nicht ausgeben. Mit genehmigter Test-DSN `python3 -m unittest discover -s tests -p test_claim_scheduler.py -v` ausführen; anschließend kontrolliert bereinigen. CLI-/SDK-Protokolltests `tests/check_claude_protocol.mjs`, `tests/check_claude_sdk.mjs` benötigen gepinntes SDK/CLI im Claude-Image; untersuche den vorhandenen Testaufbau, verwende synthetische CLI bzw. Netzwerk `none`, keine echten Logins. Echten Codex-Credential-Canary `tests/check_codex_credentials.py` nur in seiner geprüften isolierten synthetischen Testumgebung ausführen. Bestehende Pentest-Regressionen (`tests/test_latest_pentest.py`, `tests/test_pentest_regressions.py`) mit der Python-Suite erfassen; kein aktiver Angriff auf reale Dienste.

### Workflow-Sync

Nutzer richtet n8n-Owner lokal im Browser ein. Nicht das Passwort im Bericht oder Chat erfassen. Bei leeren Workflow-Listen ist zunächst `FACTORY_N8N_AUTO_IMPORT=false` erwartbar. Nach Prüfung des lokalen Scope die Autoimport-Einstellung auf true setzen, AutoRun/AutoMerge/Auto-Publish weiterhin false. Container-Konfiguration muss neu angewendet werden; bloßer `docker restart` übernimmt keine Env-Änderung. Bei ruhigem Labor `./factory.sh start --release-images` oder einen gezielten freigegebenen Compose-Recreate des betroffenen Dienstes nutzen. Der Start kann vorhandene PG-Daten sichern und Clients neu starten, daher nur im Labor, nicht während aktiver Jobs. Anschließend:

```bash
./factory.sh workflows-check
./factory.sh workflows-sync-status
```

Vergleiche Anzahl und IDs mit den lokalen `n8n-workflows/*.json`; der Referenzstand enthält 12 JSON-Dateien. Kein Erfolg durch bloße Existenz der JSON-Dateien: die Workflows müssen im n8n-Owner-Projekt importiert sein. Stabile IDs, keine Duplikate nach Neustart, keine fremden UI-Workflows überschrieben. `workflow-sync` erzeugt die vorgesehenen verschlüsselten Header-Auth-Credentials; bei Bedarf kontrolliert durch Nutzer ergänzen, nicht in JSON hardcoden. Prüfe reale Funktionsfähigkeit der READ/CONTROL/ADMIN- und Manager-Credentials. Importierte Zeitpläne sind nicht zwingend veröffentlicht: 04 kann mit Auto-Publish aktiviert werden, 10 wird bei aktiviertem Limitmonitor automatisch publiziert; 07/08 zu Beginn nicht publizieren. Workflow 10 zunächst nur bei ausdrücklich erlaubten Statusabfragen verwenden; vor G2 keine echten Logins in das Labor einbringen.

## 6. P3 – Provideranmeldung und Quoten (G2)

Der Nutzer führt die offiziellen interaktiven Logins selbst durch. Codex begleitet nur mit lokaler Statusprüfung. Keine Passwort-/OAuth-Code-Übernahme in Prompts. Profilnamen sind `default`, `planner`, `requirements`, `architect`, `developer`, `tester`, `reviewer`, `security`. `env.test-overrides` lässt die separaten Standardprofile pro Rolle bestehen. Melde nur benötigte Rollen an, nicht alle 21 Profile. Gleiche Abonnements teilen Kontingente; gleiche Account-Refresh-Tokens in mehreren Profilen können sich beeinflussen. Unabhängige Entwickler-/Reviewer-Profile sind erforderlich; nicht dieselbe Auth-Datei mounten oder kopieren. Ein erfolgreiches Login ist keine Auftragsfreigabe.

```bash
# Je nach explizit freigegebenem Testumfang, interaktiv durch den Nutzer:
./factory.sh auth-login codex planner
./factory.sh auth-login codex developer
./factory.sh auth-login codex reviewer
./factory.sh auth-login claude reviewer
./factory.sh auth-login gemini developer
# Optional pro tatsaechlich konfigurierter Rolle:
./factory.sh auth-status codex planner
./factory.sh auth-status claude reviewer
./factory.sh auth-status gemini developer
./factory.sh limits-refresh
./factory.sh limits-status
```

Gemini-Login kann an der Browserweiterleitung scheitern. Die interaktive CLI nach erfolgreicher Anmeldung ohne Eingabe eines Modellprompts verlassen; die vorhandene `auth-import gemini <profil> <pfad>`-Funktion nur nach ausdrücklicher Genehmigung aus einem ausschließlich dafür erzeugten Testprofil nutzen. Kein Import echter Arbeits-/Produktionsprofile. Auth-Statusausgaben können Kontoidentifikatoren enthalten: nicht unverändert speichern. `limits-refresh` ist asynchron, nicht gleichbedeutend mit abgeschlossenen Messungen. `limits-status` mit begrenzter Polling-Frequenz und Gesamtdauer (z. B. 5 Sekunden, maximal 60 Sekunden für einen einzelnen Probe-Lauf; bei mehreren fälligen Profilen entsprechend sequenziell und begrenzt) lesen. Workflow 10: 1-Minuten-Trigger, 35s Warteknoten, 300s Frische. Bei fehlenden Profilen `missing_login`, bei belegtem Profil/Probe `checking` bzw. Block, ohne klare Daten `unknown`.

### Quoten-Abnahme je Provider

- Codex: strukturierte `account/rateLimits/read`-Fenster, Provider-gelieferte Dauer/Prozent/Reset, relevante Buckets gemäß `FACTORY_LIMIT_CODEX_BUCKETS=codex`. Keine pauschale Annahme, dass jeder Account exakt zwei Fenster liefert. Vergleiche mit der offiziellen Anzeige, protokolliere Fenster, Zeitstempel, Restwerte und Gate-Status.
- Claude: `claude_sdk_usage`, Contract 1, CLI/SDK-Pins, `model_calls=0`, Standardfenster fünf Stunden und Woche; nur tatsächlich gelieferte scoped Fenster. Nullable Reset bei 0% ist erlaubt. Kein erfundener Reset, keine zusätzlichen Credits aktivieren. Historische Pro-Messung dient ausschließlich als Referenz, nicht als aktueller Sollwert. Bestätige den Vergleich durch den Nutzer. Max und andere Pläne separat, nur wenn freigegeben. Eine reale positive Freigabe bei ausreichender Reserve und erfolgreiche echte Modellaufgabe sind getrennte Tests von der schon belegten negativen Freigabe.
- Gemini: aktueller TUI-Pfad `/model` ist eingeschränkt, keine vollständigen 5h-/Wochen-Prozentwerte garantieren. `unknown` bleibt gesperrt. Probe-Funktion kann dennoch korrekt arbeiten; eine echte Gemini-Entwicklungsaufgabe ist bei unbekannter Quote nicht freigegeben. Kein Wechsel zu `UNKNOWN_POLICY=allow` im realen Labor, um Tests zu erzwingen.
- Alle: tatsächliche Reservegrenze einschließlich Gleichheit (<= blockiert), exakte ungerundete Werte, Frische 300s und Resetgrenzen. Keine Addition gleicher Accounts. Logout-/Generationswechsel und Cacheinvalidierung nur im Labor und nach Freigabe; niemals echte Tokens manipulieren/ablaufen lassen. Für Grenzfälle (95%, NaN, Zeitübertritt, fehlende Fenster, verschiedene Scopes, Loginwechsel, alte Image-ID) synthetische Fixtures/Mocks statt realen Verbrauchs verwenden; UTC/Epoch und Europe/Berlin als Anzeige vergleichen.

### Einzelprobe und Manager-Freigabe

Das CLI bietet `limits-refresh`/`limits-status`. Für eine gezielte Einzelprobe gibt es die interne authentifizierte Manager-API `POST /limits/check` mit JSON `{"provider":"claude","role":"reviewer"}`; `GET /limits/availability?provider=claude&role=reviewer` liest die Freigabe. Verwende den internen Container-Aufruf aus `API-TESTS.md`, kein Publishing von Port 8080. Andere Statusprobes dürfen nicht gleichzeitig dasselbe Profil belegen. Ausschließlich Redaktionsausgaben (keine Rohlogs). Ein frisches exhausted-Ergebnis bestätigt die Funktion, aber erlaubt keinen realen Modellstart. Ein negativer POST-/jobs-Test mit bestätigter Sperre gehört in G4 (wenn unerwartet doch ein Modell starten könnte) bzw. in einen vollständig synthetischen Manager-Test ohne echte Auth. Der Nutzer muss keinem realen Modellaufruf für reine Statusprüfung zustimmen.

## 7. P4 – GitHub-Registry, Boards, Formulare (G3)

Nutzer benennt zwei **neue private** Repositorys unter einem ausdrücklich erlaubten Eigentümer: eine Registry und ein Testziel, z. B. `<OWNER>/factory-registry-systemtest` und `<OWNER>/factory-sandbox-systemtest`. Namen sind Platzhalter, nicht automatisch anlegen oder Produktion übernehmen. Registry anfangs leer (Bootstrap möglich), Testziel erhält den Inhalt von `seed-repo/` (kleines dependency-freies Python-Projekt). Die optionale Actions-CI-Vorlage liegt absichtlich außerhalb des Seed-Repos unter `testdaten/optional-ci/factory-tests.yml`. Kopiere sie erst bei ausdrücklicher Genehmigung realer CI-Läufe (G4) in `.github/workflows/` des Testrepos; der erste Seed-Push soll standardmäßig keine CI auslösen. Vor jedem Remote-Schritt prüfen, dass Owner, Repo, Branch und API-Ziel genau in der Allowlist stehen. Verwendete Repository-/Projektrechte des GitHub-Tokens minimal und nur für diese Testobjekte: Registry Contents Write für Bootstrap/Dateien, Zielrepo Contents/Issues/Pull Requests und nötige Projects-v2-/Metadaten-/CI-Leserechte; GitHub-Projektberechtigungen abhängig von persönlichem/Org-Project und Tokenart. Falls Formulare geschrieben werden: deren Contents-Berechtigung. Keine pauschalen Admin-/Org-Tokens. Branch-Schutz nur durch Nutzer/ausdrücklich erlaubte Admin-Aktion. Für private Klones separates nur lesendes Clone-Token `FACTORY_GITHUB_TOKEN`; Registry-Schreibtoken `FACTORY_GITHUB_REGISTRY_TOKEN` darf nicht in Worker/Checkout-Model-Umgebung landen. Der Nutzer trägt Token lokal ein, nicht in Bericht/Chat. Keine Credentials im URL-String.

```ini
FACTORY_GITHUB_REGISTRY_REPO=<OWNER>/<TEST-REGISTRY>
FACTORY_GITHUB_REGISTRY_REF=auto
FACTORY_GITHUB_REGISTRY_DIR=repos
FACTORY_GITHUB_AUTO_PUBLISH=false
FACTORY_GITHUB_AUTORUN_ENABLED=false
FACTORY_GITHUB_AUTOMERGE_ENABLED=false
FACTORY_GITHUB_DEFAULT_AUTO_MERGE=false
FACTORY_GITHUB_DEFAULT_AUTO_PLAN_ON_CREATE=false
```

Nach sicherer Env-Änderung betroffene Services kontrolliert neu konfigurieren (z. B. im quieszenten Labor `./factory.sh start --release-images`). Verifiziere die tatsächlichen Flags, ohne den Secret-Wert zu loggen. Manueller Bootstrap, danach mit Nutzerfreigabe genau eine `.repo`-Datei ins Test-Registry-Repo:

```text
repos/sandbox.repo
Inhalt: https://github.com/<OWNER>/<TEST-TARGET>
```

Keine YAML-Registry. Registry-Bootstrap/Board-Provisionierung können bereits schreiben; G3 muss vorher gelten. Test-Repo hat einen initialen Default-Branch und minimalen Seed-Commit, der mit den unabhängigen Akzeptanztests verglichen werden kann. Befehle:

```bash
./factory.sh github-health
./factory.sh github-bootstrap
./factory.sh github-scan
./factory.sh github-boards-ensure
./factory.sh github-scan
./factory.sh github-events
```

Erwarte exakt die allowlisteten Ziele und jeweils ein Board, native Issue-Formulare/Labels (nach ausdrücklicher Freigabe `FACTORY_GITHUB_DEFAULT_AUTO_INSTALL_FORMS=true` setzen und übernehmen), korrekte Statusoptionen. Die Reihenfolge bzw. Namen laut aktuellem `github-registry/bootstrap.py` und Project-Feld. Kein Repository-Discovery. Erneuter Bootstrap/Scan/Ensure erzeugt keine Duplikate. Bei ungültiger `.repo`-URL/Duplikat nur im privaten Test-Registry-Repo prüfen: Scanfehler, bisherige gültige Konfiguration nicht heimlich löschen. Danach Testzustand wiederherstellen. Keine Produktionsrepos als Negativziel benutzen. Negative Rechteprüfung mit ausschließlich Testidentitäten. Workflow 04 manuell starten, kontrollieren, dass Board-Ensure vor Scan erfolgt. Workflow 05/06 lesen. Workflow 09 manuelle Board-Prüfung. Bei AutoRun=false darf keine Modellpipeline starten, auch wenn ein Testissue auf Bereit steht.

## 8. P5 – Kontrollierter minimaler End-to-End-Ablauf (G3 + G4)

Erst wenn Installation, Isolation, Auth, gültige Quoten, GitHub-Allowlist und Testbudget geprüft sind. Verwende `testdaten/TESTISSUES.md` für eine kleine deterministische Aufgabenstellung. Die Basis-Tests im Seed sind vor Start grün. `testdaten/acceptance_external.py` ist das unveränderliche **externe Testorakel** und bleibt außerhalb des Testrepositories und jedes KI-Worker-Workspaces. Es überprüft später die vom Worker erzeugte Implementierung unabhängig von dessen Tests. Dokumentiere Baseline-Commit des Testrepos. Ein Planner entscheidet selbst über Aufgabenzerlegung; prüfe logische Gültigkeit und nicht, dass ein bestimmtes Sprachmodell exakt dieselbe Textstruktur erzeugt.

### 8.1 Minimaler Ablauf

1. Bestätige, dass Planner/Developer/Reviewer je gültiges Profil und verfügbare Quote haben; bei unklarer Quote stoppen. Konfiguriere zunächst Codex für diese drei Rollen mit verschiedenen Profilen. Andere Provider nur nach ausdrücklicher Wahl für einen neuen Testlauf. Claude-Review ist derzeit möglicherweise durch Wochenkontingent gesperrt; verwende historische 97% nicht als aktuelle Messung. Prüfe reale Daten. Halte `FACTORY_GITHUB_DEFAULT_AUTO_PLAN_ON_CREATE=false`, `FACTORY_GITHUB_AUTOMERGE_ENABLED=false`, `FACTORY_GITHUB_DEFAULT_AUTO_MERGE=false`, Workflow 07/08 unpubliziert. Aktiviere `FACTORY_GITHUB_AUTORUN_ENABLED=true` **nur** für dieses allowlistete Labor und nach Budgetfreigabe. Übernimm Env durch kontrolliertes Recreate im Leerlauf. 04 manuell scannen; 07 manuell auslösen, jeweils genau einen Claim beobachten. Ein n8n-Run kann selbst länger laufen; keine unkontrollierten parallelen manuellen Ausführungen.
2. Lege das Entwicklungs-Issue mit dem vorgegebenen Testtext an, überprüfe `factory:development` und Spalte `Entwicklung Eingang`. Vor Freigabe kein Planner. Nutzer verschiebt nach `Bereit`; Scan und manueller Runner starten genau einen frischen Planner. Beobachte Run-ID, Job-ID, Status und Budget. Keine Modelle für Scan/Board/Merge-Steuerung.
3. Prüfe die native Planhierarchie mit verknüpften Feature-/Task-Unterissues, aktive Planrevision und gültigen Abhängigkeiten. Parent erst erledigt/geschlossen nach erfolgreicher Veröffentlichung aller Plan-Kinder. Abhängige Kinder bleiben Backlog bis Voraussetzungen erfüllt sind. Kein Entwicklungslauf vor Planung. Die Minimalaufgabe ist absichtlich für genau einen ausführbaren Task ausgelegt. Bei mehreren Tasks deren Abhängigkeiten prüfen und pausieren: notwendige weitere Tasks, Zwischenmerges und zusätzliche Modelljobs benötigen passende Freigaben und Budget. Das externe Orakel prüft die vollständige Funktion, nicht den Zwischenstand eines isolierten Teil-Tasks.
4. Jeweils höchstens einen ausführbaren Task bearbeiten lassen: Scan → Claim → Start → Status → Finish. Tatsächlicher Checkout auf den festgehaltenen Commit, frischer Developer, eigener `factory/issue-...`-Branch und PR, Status Review. Verifiziere GitHub-Branch/Head-SHA, geänderte Dateien, Request-Fingerprint, zugehörige Issue-ID und dass keine anderen Repos/Branches geschrieben wurden. Externes Testorakel gegen eine getrennte, gepinnte Kopie des PR-Heads ausführen (Code zuerst lesen, isoliert, offline, keine Secrets). Baseline-Tests plus neue Tests müssen aussagekräftig sein. Keine manuelle Implementierung des Tasks durch den orchestrierenden Codex, kein direktes Pushen des Ergebnisses statt Factory-Flow.
5. Neuer unabhängiger Reviewer-Container, nicht Wiederverwendung des Developers; Review an exakten PR-Head und Merge-Base binden. Reviewer kann Pass, Fail oder Rueckfrage liefern; kein vorgetäuschter Erfolg. Bei Review-Fail prüfe verlinktes Fehler-Issue, failed Commitstatus, kanonischen Rework-Bericht und kontrollierten neuen Worker im Budget. Rework darf nur den zugehörigen PR betreffen. Neue Head-SHA verlangt neue unabhängige Prüfung. Änderungen am reinen Defekt-Issue-Text dürfen den kanonischen Auftrag nicht ersetzen (synthetische Ergänzungstests). Ein Review-Fail mit sinnvoller Meldung ist erwartbare Funktion, kein automatisch fehlgeschlagener Systemtest.
6. CI prüfen: `factory-tests` ist in `testdaten/optional-ci/factory-tests.yml` als geplanter Checkname vorgesehen, verifiziere den **tatsächlich** von GitHub gemeldeten CheckRun-Namen/Source-ID (kein erfundener App-ID-Wert). Nur unveränderte vertrauenswürdige CI-Definition verwenden, keine Zugriffstokens in Testcode, minimale `contents: read`-Permissions. Den tatsächlich verwendeten GitHub-gehosteten Runner und dessen Image-Version dokumentieren (Runner-Label `ubuntu-latest` ist veränderlich und kein reproduzierbarer Factory-Release-Pin). Wenn echte Actions nicht freigegeben, CI/Auto-Merge `blocked`, nicht simuliertes Ergebnis als reale Freigabe darstellen. Autorisiere Runner-Zeit gesondert. Ein CI-Check muss zum aktuellen Head passen. Bei AutoMerge=false darf Factory nicht automatisch mergen.
7. Optional (G5): Nutzer bestätigt manuellen Merge **nur** des Test-PR nach eigenem Review/CI/externer Akzeptanz; prüfe Reconciliation, Taskabschluss und abhängige Taskfreigabe. Ein Merge durch Nutzer ist kein Beleg für Auto-Merge. Für den automatischen Merge-Test siehe P7. Wenn die aktuelle Konfiguration eine automatische Finalisierung nach manuellem Merge nicht vorsieht, tatsächliches Verhalten dokumentieren, nicht manuell den Zustand korrigieren, um einen Pass zu behaupten.
8. Stelle nach jedem Testfall die Freigabeflags und Workflow-Aktivierung auf kontrollierten Zustand zurück. Nach dem minimalen E2E AutoRun wieder false, solange keine weitere Phase genehmigt ist. Vor Flag-Änderung keine aktiven Starts; stoppe/pausiere den Dispatcher kontrolliert und prüfe, ob bereits gestartete Jobs noch laufen. AutoRun=false stoppt nicht zwangsläufig vorhandene Worker.

### 8.2 Erweiterte Funktionsfälle

- Rueckfrage: separate absichtlich mehrdeutige Aufgabe. Erwartung: Kommentar im Original-Issue, Status Rueckfrage, Worker beendet, bloße Antwort erzeugt keinen neuen Start; manuelles Bereit erzeugt neuen Worker. Sprachmodellverhalten nicht erzwingen; wenn keine Rückfrage entsteht, reproduziere den Zustandsautomaten mit synthetischem Ergebnis und kennzeichne realen Pfad nicht abgenommen.
- Rework/CI-Fail: keine absichtliche Schwachstelle oder reale Secrets einbringen. Verwende im Labor synthetische Reviewer- und CI-Fehler, oder nach eigener Freigabe eine harmlose deterministisch fehlschlagende Test-Branch-Konstellation. Erwartung: fehlgeschlagener Check/Review führt zu Fehlerticket, gebundenem Rework, begrenztem Retry und neuer Review-Anforderung. LLM-Ergebnis nicht fabrizieren. AutoMerge bleibt off, bis P7 genehmigt ist.
- Priorität: Entwicklung vor Bug vor Feature, über mehrere Testrepos; aktive Worker nicht präemptieren. Deterministische Reihenfolge mit SQL-/Mock-Test prüfen, nicht unnötig reale Modelljobs starten. Echte Zweit-Registry-Datei erst nach zusätzlichem Zielscope G3. Prüfe 3-Gruppen-Fairness (Recovery, neue Events, Abhängigkeitswartefälle) und einmalige Claims mit isolierten PG-Tests. Jede Gruppe spätestens bei jedem dritten Claim zuerst berücksichtigt; Wartefälle verbrauchen keinen technischen Retry.
- Genehmigungsbindung: Änderung von Issue/Kommentar nach Bereit, geänderter Projektstatus, stale PR-Head/Base, archivierte Karte, entfernte Registry-URL: keine unzulässige Publikation/Neustart. Nutze synthetische Ereignisse und harmlose Test-Branches; keine fremden PRs ändern. Bei fehlendem Arbeitskontext oder unklarer Berechtigung keine Ausführung.

## 9. P6 – Zuverlässigkeit, Security-Grenzen, Recovery (G6)

Diese Phase ist bewusst **keine aktive Angriffssimulation auf produktive Systeme**. Verwende lokale Mocks, Testdaten und ein separates Labor. Keine erzwungene Provider-Quota-Erschöpfung, keine absichtlichen Lastspitzen, keine Secrets in künstlichen Exploit-Dateien, keine Manipulation echter Konten/Zeitsynchronisation.

### CR-042 und CR-046 verbindlich als gezielte Regressionstests

Lies die im Anhang F eingebetteten historischen Review-Befunde CR-042 bis CR-046 und ihre Fundstellen. Die beiden offenen Befunde CR-042 und CR-046 sind am Referenzstand nicht vollständig behoben und dürfen nicht als bestanden umgedeutet werden. Der frühere Review ist Referenzevidenz, kein neuer Testlauf.

**CR-042 (P1, mittel):** `manager/server.py:560–575` erfasst `now` vor `_probe_result`; die endgültige Prüfung in `final_claude_start()` 863–879 / `start_model_container()` 918–926 bzw. Recovery 929–942 verwendet den früheren Snapshot. Deterministische Fake-Uhr: bei Messalter 299s Eintritt, während Mock `_probe_result` auf 301s setzen; bzw. während Lesen den angegebenen Reset überschreiten. Prüfe sowohl regulären Modellstart als auch vorhandenen `created`-Container über `resume_job`. Erwartetes Soll: kein Docker-Start-API-Aufruf, kontrollierte Pending-/Seed-Bereinigung, erhaltene Request-Identität, späterer Retry mit frischer Messung zulässig. Referenzstand kann diese Prüfung verletzen. Keine echte Claude-Session verwenden; nur synthetischer Status und FakeEngine. Die vorhandenen Tests für Checkout-Verzögerung, Login-/Imagewechsel und Recovery bleiben zusätzlich relevant. Falls reproduziert `failed` mit CR-042 und Log ohne Credentials, kontrollierter Pilot möglich, keine unbedingte Freigabe.

**CR-046 (P2, niedrig):** `manager/server.py:534–536,607–627,648–734,749–762`. Zwei deterministisch synchronisierte Probe-Aufrufe A und B: A scheitert, seine Catch-Verarbeitung wird über Barrier pausiert, B startet und liefert neue gültige Messung, danach wird A fortgesetzt. Prüfe, ob `probe_failure` eine neue Fehlerzeit/Generation speichert und neueren Erfolg verdeckt. Zweiter Fall: Login-Generation ändert sich während A, alter Fehler wird neuer Generation zugeordnet. Soll: neuerer Erfolg/Generation bleibt maßgeblich; neuester echter Fehler blockiert; Persistenz und Cooldown bei Neustart korrekt. Nutze FakeEngine, synthetische Marker, temporären Workspace, kein echtes Konto. Kein Produktions-DoS-Test. Falls reproduziert `failed` mit CR-046; keine eigenmächtige Änderung am Projekt. Repro-Code nur separat im Testverzeichnis speichern.

### Recovery- und Persistenztests

- Quieszenten Neustart testen: n8n-Owner, verschlüsselte Credentials, Workflow-IDs, Registry-/Run-Historie und Authstatus bleiben erhalten. `./factory.sh stop` stoppt auch Worker und ist **kein** neutraler Managercrash-Test. `./factory.sh restart` stoppt Worker und startet neu. Nie auf Produktionsprojekt anwenden.
- Für gezielten Manager-Neustart im freigegebenen Labor kontrolliert nur `agent-manager` neu starten; bereits vorhandene Job-ID und Container-ID vor/nach erfassen. Nicht doppelt starten, Dispatch-Identität behalten, Pending-Freigabe erneut prüfen. Recovery-Fehler mit echten Modellen nur nach G4-Budget, vorzugsweise synthetisch.
- Registry-/n8n-/PG-Ausfall separat auf Labor oder Fake-Service simulieren. Kein Stoppen des globalen Docker-Daemons auf gemeinsamem Host. Überprüfe Backoff, Wiederanlauf, Konsistenz und keine Doppel-PRs. Bei unklarer Remote-Schreiboperation nicht blind erneut auslösen, erst GitHub-/DB-Zustand feststellen. Orphan-Checkout-Helper nach abruptem Abbruch als bekannter zu prüfender Betriebsfall; keine unautorisierte Bereinigung fremder Container.
- Timeout, Workspace-/Disk-Limits und Cleanup: mit synthetischen Worker-/Probe-Fixtures und temporär kleinen Laborbudgets statt vollschreiben des Host-Datenträgers. Prüfe ACK/Retention/Quarantäne, keine Löschung unbestätigter Ergebnisse vor Frist. Die tatsächlichen Zeiten in `.env` dokumentieren. Falls ein Test geänderte kurze Fristen nutzt, nur separate Fixture-Instanz; keine Uhr am Host manipulieren.
- Backup/Restore: ruhiger Testbetrieb, nur Labordaten mit synthetischen Zugangsdaten/ausdrücklich erlaubtem Backup, Zielverzeichnis mode 0700 und Dateien mode 0600; Backup niemals in Report/Repo packen. Wiederherstellung in separaten Wegwerf-DB-/Compose-Instanzen mit passenden Schlüsseln, keine automatische Rücksicherung auf die Ausgangsinstanz. Falls bestehendes Produktivupgrade später gewünscht, eigenständiger Migrationsplan, DB-Backup/Restore-Verifikation und Wartungsfenster; nicht Bestandteil dieses ersten Praxistests.
- Lokal interne Auth-Grenzen prüfen: Manager und Registry `GET /health` sind ohne Token im internen Netz erreichbar (Manager: Dockerstatus, Registry: Minimalstatus); alle sensiblen GET/POST erfordern passende Tokens. Gültige/nicht gültige synthetische Token, READ vs CONTROL vs ADMIN. DB-Rollen getrennt. Keine Brute Force. Teste Publisher/Secret-/YAML-Grenzen ausschließlich mit vorhandenen synthetischen Regressionen, keine echten Geheimnisse oder gefährlichen Payloads.
- Überprüfe begrenzten Probe-Scheduler: 1 Probe, keine Doppelabfragen, Messungen mit passender Generation/Image-ID, Fehlerisolierung, persistenter Cooldown. Keine freigegebene Modellarbeit bei unknown/exhausted/alte Messung; generelle `allow`-Policy wird nur im isolierten synthetischen Test geprüft, nicht auf realem Konto. Wenn ein Profil busy, keine parallele Probe für dieses Profil. Nicht behaupten, dass Profile desselben Kontos unabhängige Reserven garantieren.

## 10. P7 – Merge-Gate und CI (optional, G3/G4/G5/G6 je Fall)

Erst nach erfolgreichem Grundablauf und ausdrücklicher Freigabe. Im isolierten Testrepo einen minimalen vertrauenswürdigen CI-Check etablieren (optionale CI-Vorlage oder genehmigte Alternative), genaue CheckRun-Quelle ermitteln, echte GitHub-Branch-Protection/Ruleset mit verpflichtenden aktuellen Checks und ohne privilegierten Bypass sicherstellen. Falls Plan/Repo-Typ keine wirksamen Regeln erlaubt, Auto-Merge bleibt blockiert. In aktuellen Defaults gilt globale **und** repo-abgeleitete Freigabe: `FACTORY_GITHUB_AUTOMERGE_ENABLED=true` und `FACTORY_GITHUB_DEFAULT_AUTO_MERGE=true`; `FACTORY_GITHUB_DEFAULT_REQUIRED_CHECKS=<tatsaechlicher-name>`, `FACTORY_GITHUB_DEFAULT_CHECK_SOURCES={"<tatsaechlicher-name>":{"kind":"app","id":<tatsaechliche-App-ID>}}`. Platzhalter niemals ungeprüft verwenden. IDs aus tatsächlichen autorisierten Check-Run-/Branchschutz-Metadaten beziehen, keine geratenen IDs.

Zuerst negative Tests (Mocks bevorzugt): falsche Checkquelle, veraltete SHA, fehlender Check, pending/failed Check, Review nicht aktuell, retarget PR, Kartenstatus nicht Review, Hold/geschlossen. Soll: kein Merge. Dann genau ein autorisierter positiver Test im Wegwerf-Repo: echter unabhängiger Review für aktuellen Head/Base, CI grün aus gebundener Quelle, Branchschutz und aktuelle Freigabe, aktive Planvoraussetzungen. Manuellen Trigger von Workflow 08 nutzen, nicht ungeprüft dauernd publishen. Prüfe genau einen Merge, richtige SHA, korrekte Abschlusszustände und kein doppeltes Mergen bei Wiederholung. Bei API-Timeout zunächst tatsächlichen Mergezustand lesen. Reale AutoMerge-Abnahme darf nicht aus einem Mock oder manuellem Merge abgeleitet werden. Nach Test beide Mergeflags wieder false und Workflow 08 deaktivieren, Compose-Konfiguration neu anwenden und wirksamen Zustand prüfen.

## 11. P8 – Ressourcen, Pilotbetrieb und Stopp (G6/G7)

- Erst kurzer beobachteter Lauf, z. B. 15–30 Minuten ohne zusätzliche unbeaufsichtigte Modelljobs, nach Zustimmung optional 2h bzw. längerer 24h-Test mit explizitem Budget. Keine Zusage, dass solche Zeiten automatisch ausgeführt werden; bei Sitzungs-/Budgetgrenze Bericht mit offenem Rest. Messpunkte: Dienstzustände, Speicher/CPU/Disk, Workeranzahl, Probes, Schedulerwartezeit, Logs, Retry-/Quarantänefälle, keine Secrets. Verwende ausgewählte `docker stats --no-stream`-Felder für Laborcontainer, nicht Voll-Dump. Keine performance claims aus einer Stichprobe.
- Parallelitätstest nur nach separater Freigabe: max. 2 Worker/2 unabhängige Profile und geringe Taskzahl. Abhängigkeiten, kein Doppelclaim, FIFO/faire Priorität; Quotengates weiterhin wirksam. Kein absichtlich hoher Verbrauch.
- Notabbruch bei Scope-Verletzung, unexpected GitHub write, unerwarteter Modellinferenz, Credentials im Output, unsicherem Sandbox-Status, falschen Mounts/Daemon, nicht autorisiertem Kosten-/Jobbudget, Datenverlust, unkontrollierter Wiederholung, nicht beherrschbarem Ressourcenverbrauch. Keine weitere Automatik. Deaktiviere Workflow 07/08 bzw. stoppe das eindeutig identifizierte Testprojekt; vorhandene Worker ggf. gezielt stoppen. `./factory.sh stop` ist nur nach überprüfter `FACTORY_NAME`-/Daemon-/Owner-Bindung erlaubt. Belege sichern (redigiert), Status und mögliche Remote-Writes nachvollziehen. Keine eigenmächtige Löschung.
- Normaler Abschluss: Nutzer entscheidet, ob Labor erhalten bleiben soll. AutoRun/AutoMerge/AutoPublish aus, zeitgesteuerte Tests deaktiviert, keine laufenden/queued unautorisierten Jobs, aktuelle Konfiguration dokumentieren. `stop` nur Labor, optional `down` nur G7, niemals Volumes/Daten löschen oder Testrepos/Boards entfernen ohne klare separate Zustimmung. Nutzer verwaltet Logout und Tokenwiderruf selbst; keine Rotation produktiver Konten. Sichere Nachweise getrennt, keine Secrets/Dumps in Downloadarchiv.

## 12. Ergebnisbericht und Definition of Done

Benutze `ergebnis.template.json` als strukturierte Vorlage; fülle je Testfall Status `passed`, `failed`, `blocked`, `skipped`, `not_run` und tatsächlichen Scope. Mindestens Zeitstempel, Prüfmethode (static, mock, offline_runtime, live), Befehl redigiert, tatsächliches Ergebnis/Exitcode soweit vorhanden, erwartetes Ergebnis, Belegpfad, Abweichung, zugeordnete Finding-ID. Es gibt keine erfundenen Testwerte. Ein bekannter negativer Fall gilt als `passed`, wenn das erwartete Deny-Verhalten erreicht wird; ein reproduzierter CR-042-/CR-046-Defekt ist `failed` und dokumentiert. Keine Live-Tests als bestanden ausweisen, wenn nur Offline-Mocks vorliegen. Führe `python3 validate_results.py testplan.json ergebnis.json` nur lokal auf den eigenen Bericht aus. Validator ist strukturell, keine Wahrheits-/Sicherheitszertifizierung.

Beispielausgabe außerhalb des Factory-Checkouts: `FACTORY-SYSTEMTEST-ERGEBNIS-<datum>/BERICHT.md`, `ergebnis.json`, `findings.jsonl`, `evidence/`, `SHA256SUMS.txt` (nur redigierte Testnachweise). Notiere Host/OS/CPU/RAM/Disk, Docker/Compose/Buildx, Repo-Commit, lokale Build-/Image-IDs, tatsächliche Testrepo-Namen, Konfiguration **ohne Secrets**, Freigabezeitpunkte, Start/Ende, Providerprofile ohne Account-PII, alle ausgeführten und blockierten Tests, tatsächliche Modellstarts/Probes, Branch-/PR-/Run-/Job-IDs soweit freigegeben, CheckRun-Namen/Quellenbindungen, Ressourcenmesswerte, Abweichungen und nächste Schritte. Prüfe, dass keine anderen Repo-/Hoständerungen stattgefunden haben; wenn nicht verifizierbar, Grenze benennen. Liefere vollständigen Bericht und echte lokale Artefakte. ZIP nur nach Prüfung auf sensible Inhalte. Halte frühere Projektnachweise getrennt.

### Freigabeempfehlung

- `STOP`: Scope-/Sicherheitsverletzung, Datenverlust, ungeklärte Remote-Änderungen, unsicherer Docker-/Credentialzugriff, unkontrollierte Modellkosten, nicht beherrschbare Fehlstarts oder sonstige kritische Blocker.
- `OFFLINE_ONLY`: Installation oder Zugang/Live-Abnahme/GitHub-Freigaben fehlen; keine reale E2E-Aussage.
- `CONTROLLED_PILOT`: Basissicherheit/Isolation, Installations-/Workflow-/Quota-Gates und minimaler echter E2E-Lauf erfolgreich; bekannte CR-042/CR-046 und nicht abgenommene Provider/Pläne ausdrücklich benannt, AutoMerge aus und begrenzte manuelle Freigaben. Bei erschöpftem Claude-Pro kann ein anderer autorisierter Provider genutzt werden, Claude-Modelldurchlauf bleibt dann blockiert. Fehlgeschlagene obligatorische Sicherheits-/Datenintegritätsfälle dürfen nicht ignoriert werden.
- `RELEASE_REVIEW_REQUIRED`: alle für den gewählten Einsatzumfang erforderlichen Tests inklusive Recovery/negativem CI-/Merge-Gate und offenen CR-Befunden abgeschlossen, reale Providerpfade nachgewiesen, noch kein Produktions-Go durch diesen begrenzten Test. Vollständige Produktionsfreigabe erfordert gesonderten Release-/Security-/Betriebsreview, insbesondere Upgrade/Restore, längere Stabilität, GitHub-Berechtigungen und laufende Supply-Chain-Pflege.

**Priorisierte Reihenfolge:** Erst Minimalpfad P0–P5. Ist der Basistest funktionsfähig, die erweiterten Fälle P6–P8 in einzelnen Freigabeschritten. Liefere einen verwendbaren Zwischen-/Abschlussbericht auch dann, wenn Providerkontingent, Testrechte oder Zeitbudget weitere Tests blockieren. Keine künstliche Erfolgsquote und keine Behauptung, alle geplanten Testfälle seien gelaufen. Keine eigenmächtigen Codefixes, Pushes, Releases oder Produktionsdeployments.

---

# Eingebettete Anlagen zum selben Auftrag

## Anhang A – Vollständiger Testfallkatalog

Die folgenden 49 Testfälle sind verbindlich. Die maschinenlesbare Datei `testplan.json` im Anhang E enthält die identischen Fälle, Gate-Zuordnungen und Abhängigkeiten.

Verbindliche Basis: `d671de2816cd2908462f187b6e041ec652f3c365`. 49 Testfälle, davon 27 Kernfälle und 22 Erweiterungsfälle.

Kernfälle bilden den Pilotpfad, soweit die jeweiligen Gates erteilt sind. Erweiterungsfälle sind keine automatischen Freigaben. T49 ist auch bei Abbruch/Blockern zu bearbeiten. Die Matrix listet Abhängigkeiten als Mindestvoraussetzungen; alle relevanten Host-, Scope-, Login-, Budget- und Sicherheitsbedingungen aus dem Hauptauftrag dieses Dokuments gelten zusätzlich. Wenn ein Fall `mock` und `live` erlaubt, dokumentiere genau die tatsächliche Methode. Ein synthetischer Teiltest kann niemals einen ausdrücklich realen Nachweis ersetzen.

### P0 – Host und Freigaben

#### T01 – Host- und Docker-Inventar

**Umfang:** core · Gates G0 · Abhängigkeiten keine · Methoden static

**Durchführung:** OS, Architektur, Docker-Kontext/Version, Compose, Buildx, Ressourcen und Zeitsynchronisation lesen; VM/Daemon identifizieren.

**Soll:** Bekannter Linux-Host; keine unklaren Daemon-/Kontextwechsel; ausreichend Ressourcen oder klarer Blocker.

**Beleg:** Redigierte Hostdaten und Toolversionen.

#### T02 – Quellstand und Testscope

**Umfang:** core · Gates G0 · Abhängigkeiten T01 · Methoden static

**Durchführung:** HEAD/Commit und Git-Status lesen; freigegebene absolute Labordatenpfade, Projektname, Netze, Port, Zielrepos und Gates dokumentieren.

**Soll:** d671de2 oder genehmigter neu abgeglichener Stand; keine Kollision oder produktive Pfade.

**Beleg:** Commit, Dirty-State, Scope, Gate-Protokoll.

### P1 – Installation und Release

#### T03 – Frische Env und Isolation

**Umfang:** core · Gates G1 · Abhängigkeiten T02 · Methoden offline_runtime

**Durchführung:** Neuen Clone in exklusivem Labor anlegen, init einmalig, Nicht-Secret-Overrides übernehmen; config --quiet via factory.sh; Mount-/Netz-/Port-Scope prüfen.

**Soll:** Einzigartige Testkonfiguration, generierte Secrets getrennt, Loopback-Bind, Automatik aus, keine Änderungen außerhalb des Labors.

**Beleg:** Nur redigierte Config-Projektion und Pfad-/Name-Prüfung.

#### T04 – Release-Image-Identitäten

**Umfang:** core · Gates G1 · Abhängigkeiten T03 · Methoden offline_runtime

**Durchführung:** Gepinnte sieben Linux/amd64-Images laden/bauen, release-audit.py --verify, release-security.py --verify; mit Referenz-TSV abgleichen.

**Soll:** Sieben tatsächliche IDs/Plattformen entsprechen Referenz; Gate erfolgreich. Bei abweichendem Host/Build separate Freigabe und eindeutiger Blocker.

**Beleg:** IDs, Plattform, Exitcodes, redigierte Audit-Ergebnisse.

#### T05 – Factory-Dienste starten

**Umfang:** core · Gates G1 · Abhängigkeiten T04 · Methoden offline_runtime

**Durchführung:** start --release-images; status, n8n readiness, PostgreSQL health, database-setup exit, Manager und Registry health.

**Soll:** Fünf Dienste bereit, Setup Exit 0, nur n8n auf freigegebenem Loopback-Port.

**Beleg:** Gezielte Zustands-/Portausgabe, Healthcodes.

#### T06 – Workspace und Worker-Smokes

**Umfang:** core · Gates G1 · Abhängigkeiten T05 · Methoden offline_runtime

**Durchführung:** doctor, worker-versions, smoke all; vor/nach Labor-Container und Resultate vergleichen.

**Soll:** Drei Smoke-Erfolge ohne echte Modellinferenz; Versionen und Bind-Mount-Semantik korrekt.

**Beleg:** Versionen, Status, IDs und Exitcodes.

#### T07 – Container- und Credential-Isolation

**Umfang:** core · Gates G1 · Abhängigkeiten T05, T06 · Methoden offline_runtime, mock

**Durchführung:** Nur erforderliche Inspect-Felder; Manager-Socket exklusiv; n8n/Registry/Worker ohne Socket; Policies, seed read-only, tmpfs, User, Caps; synthetische Canary.

**Soll:** Keine Auth-Mount-/Policy-Regressionslücke im beobachteten Scope; keine Tokenwerte in Belegen.

**Beleg:** Redigierte Feldprojektion; Canary-Bools.

#### T08 – Datenbank- und Dienstrollen

**Umfang:** core · Gates G1 · Abhängigkeiten T05 · Methoden offline_runtime

**Durchführung:** DB-Setup, Rollen/Grants und getrennte Datenbanken lesen; minimaler Login-/Deny-Test nur mit Labordaten.

**Soll:** factory_n8n/factory_sync/factory_registry getrennt; Registry nicht in n8n-DB berechtigt; kein privilegierter Runtime-Login.

**Beleg:** Rollen/Grants ohne Passwörter; Verbindungsergebnisse.

### P2 – Offline-Tests und n8n

#### T09 – Python-Suite

**Umfang:** core · Gates G1 · Abhängigkeiten T03 · Methoden offline_runtime

**Durchführung:** Tests/Imports prüfen; isolierte Kopie ohne echte Secrets/DSN; pytest -q.

**Soll:** Keine unerwarteten Fehlschläge; Skips zählen und begründen. Historische 214/130 nur Vergleichswert.

**Beleg:** Befehl, Version, Exitcode, Test-/Subtest-/Skip-Zählung.

#### T10 – Node- und SDK-Regressionssuite

**Umfang:** core · Gates G1 · Abhängigkeiten T03 · Methoden offline_runtime

**Durchführung:** node --test tests/test_claude_limits.mjs; check_claude_protocol.mjs und check_claude_sdk.mjs mit gepinntem SDK und isoliertem synthetischem CLI/Netz none.

**Soll:** Mindestens alle vorhandenen Tests bestehen; render event streng geprüft; keine echte Modellanfrage; keine neue positive Freigabe ohne Report.

**Beleg:** Testzählung; synthetischer Trap-/Ledger-Nachweis.

#### T11 – Shell-Suiten

**Umfang:** extended · Gates G1 · Abhängigkeiten T03 · Methoden offline_runtime

**Durchführung:** Fünf bekannte Shell-Suiten nach Sicherheitsprüfung in isolierter Kopie mit synthetischen Pfaden ausführen.

**Soll:** Keine unerwarteten Fehler; keine Änderungen realer Bind-Mounts.

**Beleg:** Exitcodes und Testscope pro Suite.

#### T12 – PostgreSQL-Scheduler-Integration

**Umfang:** extended · Gates G1 · Abhängigkeiten T03 · Methoden offline_runtime

**Durchführung:** Dedizierten Test-PG-Server und nur dessen DSN für test_claim_scheduler.py; temporäre Datenbank und Cleanup kontrollieren.

**Soll:** DB-/Workflow-Integration besteht; Single-Claim, Fairness, Ownership- und Recovery-Verträge.

**Beleg:** Exitcode, Testanzahl, DB-Isolation/cleanup.

#### T13 – n8n-Owner und Workflow-Import

**Umfang:** core · Gates G1 · Abhängigkeiten T05 · Methoden offline_runtime

**Durchführung:** Nutzer richtet lokalen Owner ein; Autoimport im Labor aktivieren, config anwenden, workflows-check/sync-status, ID-Abgleich.

**Soll:** Alle 12 referenzierten JSONs importiert, stabile IDs, gültige Header-Auth; 07/08 nicht publiziert.

**Beleg:** Workflow-ID-Liste und nicht geheime Aktivierungszustände.

#### T14 – Workflow-Neustart/Idempotenz

**Umfang:** core · Gates G1 · Abhängigkeiten T13 · Methoden offline_runtime

**Durchführung:** Im Leerlauf nur Test-Workflow-Sync neu starten; Status vor/nach vergleichen.

**Soll:** Keine Duplikate oder unnötiger Reimport unveränderter Dateien; Owner/Credentials erhalten.

**Beleg:** Anzahl/IDs, Importerstatus.

### P3 – Provider und Kontingente

#### T15 – Codex-Anmeldung je benötigter Rolle

**Umfang:** core · Gates G2 · Abhängigkeiten T06, T13 · Methoden live

**Durchführung:** Nutzer meldet planner, developer, reviewer offiziell in separaten Testprofilen an; auth-status redigiert prüfen.

**Soll:** Benötigte Profile sind gültig; Reviewer und Developer getrennt; keine Aussage über separate Abo-Limits.

**Beleg:** Provider/Rolle/Profil und Loginstatus, keine PII.

#### T16 – Codex-Quota-Vertrag

**Umfang:** core · Gates G2 · Abhängigkeiten T15 · Methoden live

**Durchführung:** limits-refresh/status bzw. interne Leseabfrage; tatsächliche Buckets/Windows/Reset mit offizieller Anzeige vergleichen.

**Soll:** Frische strukturierte Messung; Werte korrekt, relevante Sperren wirksam; ausreichend Reserve für G4 nötig.

**Beleg:** Zeitstempel, normalisierte Fenster, Nutzerabgleich, Gate.

#### T17 – Claude-Pro-Quota-Live-Test

**Umfang:** extended · Gates G2 · Abhängigkeiten T06, T13 · Methoden live

**Durchführung:** Offizieller Login claude reviewer; gezielte Probe gemäß API-TESTS.md; Anzeigevergleich.

**Soll:** Contract 1, Versionspins, model_calls=0, echte 5h/Woche, ggf. Scopes, null Reset zulässig; Reserve korrekt bewertet.

**Beleg:** Datensparsame Messung und Nutzerabgleich.

#### T18 – Gemini-Status und Gate

**Umfang:** extended · Gates G2 · Abhängigkeiten T06, T13 · Methoden live

**Durchführung:** Nutzer meldet genehmigtes Gemini-Testprofil an; native Statusprobe auslösen; parse und Freigabe prüfen.

**Soll:** Kein erfundener Prozent-/Resetwert; unknown unter block-Policy gesperrt. Kein Modellstart bei unbekanntem Status.

**Beleg:** Status, Grund, Gate; keine rohe Terminalausgabe.

#### T19 – Quota-Sperren und Validierungsgrenzen

**Umfang:** core · Gates G1 · Abhängigkeiten T09 · Methoden mock, offline_runtime

**Durchführung:** Synthetische Fälle unknown/exhausted/checking/stale, Reserve-Gleichheit, fehlende Fenster, falsche Generation/Image-ID, malformed report; CR-045.

**Soll:** Kein Start bei ungültigen/unzureichenden Daten; keine Exception/positive Freigabe; gültige Werte erhalten.

**Beleg:** Mock-/Testassertions, Exitcode.

#### T20 – Workflow 10 und Frische

**Umfang:** core · Gates G2 · Abhängigkeiten T13, T16 · Methoden live

**Durchführung:** 1-Minuten-Workflow, asynchrone Probes, Zeitstempel/Fenster, max 1 Probe und Rollenzuordnung prüfen.

**Soll:** Zeitplan und Normalisierung korrekt; keine Modellturns; 300s TTL, keine unberechtigte Doppelprobe; unvollständige Probe bleibt checking/unknown.

**Beleg:** Workflow-Ausführungen, Job-IDs, Zeitstempel.

### P4 – GitHub-Registry

#### T21 – Private Test-Registry und Bootstrap

**Umfang:** core · Gates G3 · Abhängigkeiten T05, T13, T02 · Methoden live

**Durchführung:** Explizit genehmigte Registry und Seed-Ziel vorbereiten; Tokens getrennt; Bootstrap, eine gültige .repo-Datei, Scan.

**Soll:** Nur Testrepo in Allowlist, Bootstrap einmalig; kein Modellstart; keine Remote-Änderung außerhalb Scope.

**Beleg:** Registry- und Testrepo-ID/Branch, Scanstatus.

#### T22 – Boards, Status und Issue-Formulare

**Umfang:** core · Gates G3 · Abhängigkeiten T21 · Methoden live

**Durchführung:** auto_install_forms nur jetzt aktivieren; boards-ensure, scan, erneut ensure; Statusoptionen/Labels/Formulare/Links prüfen.

**Soll:** Ein Board je Ziel, keine Duplikate, 3 Eingangstypen, korrekte native Statuswerte.

**Beleg:** Board/Statusoptionen, Form-/Label-Nachweise.

#### T23 – AutoRun aus und Allowlist-Negativtest

**Umfang:** core · Gates G3 · Abhängigkeiten T22 · Methoden live

**Durchführung:** Autorisierte Testkarte Bereit, AutoRun=false; nur Test-Registry ungültige/doppelte URL testen und wiederherstellen.

**Soll:** Kein Modellstart, ungültiger Scan sichtbar, gültige Alt-Konfiguration bleibt; keine Discovery.

**Beleg:** Workerzählung, Scan-/Deny-Status, wiederhergestellte Allowlist.

#### T24 – Registry- und Manager-Auth-Grenzen

**Umfang:** core · Gates G1 · Abhängigkeiten T05 · Methoden offline_runtime, mock

**Durchführung:** Interne minimal health; nicht autorisierte GET/POST mit synthetischen Tokens, READ/CONTROL/ADMIN-Matrix ohne tatsächlichen Remote-Write.

**Soll:** Health minimal; sensible Manager-API 401 ohne Token; Registry 401/403 passend, role-spezifische Grenzen.

**Beleg:** HTTP-Statusmatrix, keine Tokenwerte.

### P5 – Minimaler End-to-End-Ablauf

#### T25 – Seed-Baseline und Issue-Freigabe

**Umfang:** core · Gates G3, G4 · Abhängigkeiten T16, T19, T20, T21, T22, T23, T24, T07, T08, T09, T10, T14 · Methoden live

**Durchführung:** Seed ohne CI standardmäßig; Python-Tests grün; E2E-01 Issue; Budget, separate Profile; AutoRun gezielt aktivieren, auto_plan_on_create=false, 07 manuell. CI-Vorlage nur mit ausdrücklich genehmigten Runner-Läufen kopieren.

**Soll:** Keine Arbeit vor Bereit; nur genehmigte Testkarte und ein frischer Planner nach Freigabe.

**Beleg:** Seed-Commit, Issue-/Run-/Job-ID, Freigabezeitpunkt.

#### T26 – Planergebnis und native Taskabhängigkeiten

**Umfang:** core · Gates G3, G4 · Abhängigkeiten T25 · Methoden live

**Durchführung:** Planner-Ausgabe, Unterissue-Links, aktive Planrevision und Status prüfen; keine erzwungene Textgleichheit.

**Soll:** Vollständiger gültiger Plan; Parent erst nach Veröffentlichung erledigt; nur unblocked Tasks Bereit. Ein ausführbarer Task angestrebt; bei mehreren Tasks Budget und Zwischenmerges getrennt freigeben.

**Beleg:** Plan-/Task-IDs, native Links, Statusübergänge.

#### T27 – Frischer Developer und Veröffentlichung

**Umfang:** core · Gates G3, G4 · Abhängigkeiten T26 · Methoden live

**Durchführung:** Nur eine genehmigte ausführbare Aufgabe starten, Checkout-Commit, Branch/PR und geänderte Pfade prüfen.

**Soll:** Ein neuer Worker, richtiger PR/Head, ausschließlich erlaubte Dateien; keine direkten menschlichen Ersatzcommits.

**Beleg:** Job-/Run-ID, Base/Head, PR, Diff-Übersicht.

#### T28 – Unabhängige fachliche Akzeptanz

**Umfang:** core · Gates G1 · Abhängigkeiten T27 · Methoden offline_runtime

**Durchführung:** Vollständigen Feature-Stand (ein PR oder genehmigt abgeschlossene Teilaufgaben) gepinnt getrennt auschecken; Code vor Ausführung prüfen; eigene Unit-Tests plus acceptance_external.py offline isoliert.

**Soll:** Baseline erhalten und 5 externe Akzeptanztests bestanden; keine Änderung des Orakels/CI zur Erfolgsmanipulation.

**Beleg:** Test-Exitcodes und SHA des Orakels/PR-Heads.

#### T29 – Unabhängiger echter Review

**Umfang:** core · Gates G3, G4 · Abhängigkeiten T27 · Methoden live

**Durchführung:** Gültiges getrenntes Reviewerprofil, neuer Container, Review an Head/Base gebunden; Pass/Fail/Rueckfrage nachvollziehen.

**Soll:** Review findet tatsächlich statt und richtige Folgeaktion; End-to-End-Erfolg verlangt nach allen zulässigen Korrekturen Pass für aktuellen Head.

**Beleg:** Review-/Job-ID, Head/Base, Status/Fehlerbericht.

#### T30 – Rückfrage und manuelle Fortsetzung

**Umfang:** extended · Gates G3, G4 · Abhängigkeiten T25 · Methoden live, mock

**Durchführung:** E2E-02 oder synthetisches needs_input; Originalkommentar, Antwort ohne Bereit, dann manuelle Freigabe.

**Soll:** Worker endet; keine automatische Fortsetzung durch Antwort; nach Freigabe neuer Job.

**Beleg:** Issue-/Job-IDs, Statusverlauf; Methode eindeutig.

#### T31 – Review-Fail, Rework und Retry-Grenze

**Umfang:** extended · Gates G3, G4 · Abhängigkeiten T29 · Methoden live, mock

**Durchführung:** Genehmigten echten Review-Fail oder synthetischen gebundenen Report verarbeiten; geändertes Defekt-Issue nicht als neuen Auftrag nutzen; Wiederholungsgrenze.

**Soll:** Fehler-Issue, canonical report, gleiche PR, neuer Worker/Head/Review, begrenzte Retries.

**Beleg:** Run-/PR-/Head- und Berichtsdigest-Verknüpfung.

#### T32 – Priorität, Fairness, keine Präemption

**Umfang:** extended · Gates G6 · Abhängigkeiten T12 · Methoden mock, offline_runtime

**Durchführung:** Deterministische SQL-/Mock-Fälle für Entwicklung>Bug>Feature, Recovery/neue/Dependency-Queue und laufenden Worker.

**Soll:** Globale Priorität, jede Gruppe bevorzugt spätestens dritter Claim, keine Präemption und keine Doppelclaims.

**Beleg:** Scheduler-Testassertions und DB-Scope.

#### T33 – Automatische Merge-Sperre im Minimalpfad

**Umfang:** core · Gates G3, G4 · Abhängigkeiten T29 · Methoden live

**Durchführung:** AutoMerge-Flags false, CI-Status lesen (falls G4-CI genehmigt), Workflow 08 nur kontrolliert im Testscope prüfen.

**Soll:** PR nicht durch Factory automatisch gemergt; Sperrgrund korrekt.

**Beleg:** Flag-/PR-Zustand, aktuelle SHA.

### P6 – Recovery und Schutzgrenzen

#### T34 – CR-042: TTL/Reset während letzter Leseoperation

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock

**Durchführung:** FakeEngine/FakeClock: in _probe_result Alter 299 auf 301s bzw. Reset überschreiten. Regulär und resume_job; gültiger Retry.

**Soll:** Soll: kein Modellstart, Pending bereinigt, Dispatchidentität erhalten. Referenzdefekt erwartbar; bei Repro failed.

**Beleg:** Konkrete Mock-Startaufrufe und Zeit-/State-Assertions.

#### T35 – CR-046: verspäteter Fehlerstatus

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock

**Durchführung:** Deterministische Barrier A Fehler, B neuer Erfolg, A verspätete Catch-Verarbeitung; zusätzlich Loginwechsel; echter neuester Fehler.

**Soll:** Soll: neuester Erfolg/Generation maßgeblich; neuester Fehler blockiert; Referenzdefekt erwartbar, bei Repro failed.

**Beleg:** Interleaving, Status vor/nach, Cooldown ohne Rohdaten.

#### T36 – Probe-Scheduler und isolierte Fehler

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock

**Durchführung:** FakeEngine: fehlendes Image, defekte Metadaten, Profile A/B, parallele Refreshes, fast abgeschlossene Probe, limit max.

**Soll:** CR-043/044 regressionsfrei: weitere Profile, keine unnötigen Duplikate, Kapazitätsgrenze; globaler Ausfall separat.

**Beleg:** Start-/Skip-Counts und sanitizierte Fehler.

#### T37 – Freigabe- und Credential-Generation

**Umfang:** extended · Gates G6 · Abhängigkeiten T19 · Methoden mock

**Durchführung:** Generation/Imagewechsel während Checkout, Recovery created, Logout/cache; synthetische Seed-Files und sichere Repro.

**Soll:** Alte Messung/Seed nicht freigegeben, kein doppelter Start, neue legitime Messung ermöglicht Retry.

**Beleg:** Mock-Docker und Workspace-Status.

#### T38 – Quiescenter Factory-Neustart

**Umfang:** extended · Gates G6 · Abhängigkeiten T14, T21 · Methoden offline_runtime

**Durchführung:** Aktive Jobs ausschließen; nur identifiziertes Labor stoppen/starten, vorher/nach DB/Workflow-/Registry-State prüfen.

**Soll:** Daten und Secrets bleiben erhalten; keine unbeauftragten Worker oder doppelten Objekte.

**Beleg:** Vor-/Nach-IDs, Dienstzustände und Backup-Existenz.

#### T39 – Manager-Recovery und Orphan-Checkout

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock, offline_runtime

**Durchführung:** Separater Fake-/Labor-Managerabbruch vor/nach Checkout/Create; bestehende Run-ID erneut dispatchen; orphan helper erfassen.

**Soll:** Kein Doppelstart oder kollidierende Reservation; gezielte Cleanup-Regeln; sichtbarer Blocker falls orphan bleibt.

**Beleg:** Container-/Run-IDs, Recovery-/Cleanup-Evidenz.

#### T40 – Dienstfehler und Recovery

**Umfang:** extended · Gates G6 · Abhängigkeiten T05 · Methoden mock, offline_runtime

**Durchführung:** Registry/n8n/PG separat im Testkontext kurz ausfallen lassen, keine realen Modellstarts während Störung.

**Soll:** Kontrollierter Fehler/Backoff, Wiederanlauf, keine Doppelpublikation; keine globalen Daemon-Eingriffe.

**Beleg:** Fehlercodes, Retryzeit, Zustände vor/nach.

#### T41 – Retention, Timeout, Workspace-Budgets

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock, offline_runtime

**Durchführung:** Synthetische kurze Fristen, ACK, Quarantäne, volle logische Kapazität und fehlerhafte Jobs; nicht physisch Datenträger füllen.

**Soll:** Timeout/Cap greifen; unbestätigte Daten geschützt, nur eigene Testressourcen bereinigt.

**Beleg:** Fristen, Status, bereinigte Test-IDs.

#### T42 – Backup und separater Restore

**Umfang:** extended · Gates G6 · Abhängigkeiten T08, T38 · Methoden offline_runtime

**Durchführung:** Ruhiges Labor sichern, ausschließlich in separates Wegwerfziel mit passenden Schlüsseln wiederherstellen; Datenintegrität prüfen.

**Soll:** Verifizierte Wiederherstellung, keine realen Daten überschrieben; Backup bleibt lokal privat.

**Beleg:** Restored Counts/Checks, keine Dump-Dateien im Bericht.

#### T43 – Freigabe-/Publikationsgrenzen und historische Security-Regressionsfälle

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock

**Durchführung:** Vorhandene synthetische Tests: Approval-Änderung, entfernte Allowlist, archivierte Karte, DAG, Review-/Rework-Bindung, Secret-/YAML-Budgets, Credential-Policy.

**Soll:** Keine unzulässigen Writes/Starts, fail-closed, keine neuen Regressionen.

**Beleg:** Benannte Tests und Assertions; keine echten Secrets.

### P7 – CI und Merge

#### T44 – Reale CI-Quelle und Branchschutz

**Umfang:** extended · Gates G3, G4, G5 · Abhängigkeiten T28, T29 · Methoden live

**Durchführung:** Separate optionale CI-Vorlage nur nach CI-Freigabe in .github/workflows des Testrepos aufnehmen; aktuellen Head, tatsächlichen CheckRun-Namen/App-ID und wirksame strikte Branch-Protection prüfen.

**Soll:** Vertrauenswürdiger aktueller Check erfolgreich; Admin-BYPASS ausgeschlossen; falls nicht möglich blockiert.

**Beleg:** CheckRun-ID/App-ID/SHA, Regel-Nachweis, CI-Budget.

#### T45 – Negative Merge-Gates

**Umfang:** extended · Gates G6 · Abhängigkeiten T09 · Methoden mock

**Durchführung:** Falsche Quelle, alte SHA, fehlender/pending/failed Check, stale Review/Base, Hold, geschlossen, statusfalsch, flags false.

**Soll:** Keine Merge-Aktion in sämtlichen Negativfällen; kontrollierte Fehlermeldung.

**Beleg:** Mock-Merge-Call-Count und Statusmatrix.

#### T46 – Ein echter Auto-Merge im Testrepo

**Umfang:** extended · Gates G3, G4, G5 · Abhängigkeiten T44, T45 · Methoden live

**Durchführung:** Beide Mergeflags nur nach Freigabe true, richtige Check-Bindung, genau ein autorisierter Workflow-08-Trigger; Ergebnis und Wiederholung prüfen, flags zurücksetzen.

**Soll:** Nur korrekter aktueller Test-PR gemergt; keine Duplikate; Abschluss/Abhängigkeiten korrekt.

**Beleg:** Merge-SHA, Checksource, PR/Board, Flags zurück false.

### P8 – Betrieb und Abschluss

#### T47 – Ressourcen und beobachteter Leerlauf

**Umfang:** extended · Gates G2, G6 · Abhängigkeiten T05, T20 · Methoden offline_runtime, live

**Durchführung:** Genehmigte kurze Beobachtung; CPU/RAM/Disk/Worker-/Probe-Counts und Stabilität; keine zusätzlichen Modelljobs.

**Soll:** Keine unerwarteten Neustarts, Daten-/Jobduplikate oder unkontrolliertes Wachstum im beobachteten Zeitraum.

**Beleg:** Tatsächliche Dauer und Stichproben, keine extrapolierte SLA.

#### T48 – Optionale parallele E2E-Last

**Umfang:** extended · Gates G3, G4, G6 · Abhängigkeiten T28, T29, T32 · Methoden live

**Durchführung:** Nur eigenes genehmigtes Budget, max 2 Modellworker, unabhängige Profilbelegung und kleine Aufgaben; keine Lastspitzen.

**Soll:** Kapazität, keine Doppelclaims, keine unberechtigte Freigabe, korrekte Abhängigkeiten.

**Beleg:** Job-/Profil-/Zeit-/Ressourcenmatrix.

#### T49 – Kontrollierter Abschluss und Bericht

**Umfang:** core · Gates G0 · Abhängigkeiten T02 · Methoden static, offline_runtime

**Durchführung:** Nach jedem Lauf (auch Blocker) alle Fallstatus erfassen, Beobachtung/Restaufgaben, tatsächlich angewandte Flags und verbleibende Worker; Laborstopp nur G7 oder ausdrücklich erlaubter Sicherheitsstopp.

**Soll:** Keine unbeauftragte Automatik; klare Restgrenzen, Ergebnisbericht validiert; kein Produktions-Go behauptet.

**Beleg:** Bericht, Findings, Evidence, Freigabeempfehlung.


## Anhang B – Testkonfiguration, Freigaben und API-Prüfungen

Nur die nicht geheimen Einstellungen in eine frisch erzeugte Labor-.env übernehmen. Das Freigabetemplate bleibt bis zu tatsächlichen Nutzerfreigaben unverändert.

### B.1 – Nicht geheime Konfigurationswerte

**Dateipfad:** `env.test-overrides`

````dotenv
# Non-secret overrides ONLY. Merge by key into the fresh laboratory .env.
# Verify all names/paths/ports are unused. Use a separate Docker daemon or VM.
FACTORY_NAME=factory-systemabnahme
FACTORY_BIND_IP=127.0.0.1
FACTORY_HTTP_PORT=15678
N8N_HOST=localhost
N8N_PORT=5678
N8N_PROTOCOL=http
N8N_EDITOR_BASE_URL=http://localhost:15678/
N8N_WEBHOOK_URL=http://localhost:15678/
N8N_SECURE_COOKIE=false
FACTORY_INTERNAL_NETWORK=factory_systemabnahme_internal
FACTORY_EGRESS_NETWORK=factory_systemabnahme_egress
FACTORY_POSTGRES_DATA_DIR=./data/postgres
FACTORY_N8N_DATA_DIR=./data/n8n
FACTORY_N8N_WORKFLOWS_DIR=./n8n-workflows
FACTORY_N8N_SYNC_DATA_DIR=./data/n8n-workflow-sync
FACTORY_AUTH_DATA_DIR=./data/auth
FACTORY_WORKSPACE_DATA_DIR=./data/workspaces
FACTORY_RESET_ALLOWED_ROOTS=./data
FACTORY_AGENT_IMAGE_PREFIX=factory-audit
FACTORY_AGENT_IMAGE_TAG=locked
FACTORY_AGENT_MANAGER_IMAGE=factory-audit-manager:locked
FACTORY_GITHUB_REGISTRY_IMAGE=factory-audit-registry:locked
FACTORY_N8N_IMAGE=factory-audit-n8n:locked
FACTORY_POSTGRES_IMAGE=factory-audit-postgres:locked
FACTORY_N8N_AUTO_IMPORT=false
FACTORY_GITHUB_AUTO_PUBLISH=false
FACTORY_GITHUB_AUTORUN_ENABLED=false
FACTORY_GITHUB_AUTOMERGE_ENABLED=false
FACTORY_GITHUB_DEFAULT_AUTO_MERGE=false
FACTORY_GITHUB_DEFAULT_AUTO_PLAN_ON_CREATE=false
FACTORY_GITHUB_DEFAULT_AUTO_INSTALL_FORMS=false
FACTORY_GITHUB_DEFAULT_PLANNER_PROVIDER=codex
FACTORY_GITHUB_DEFAULT_DEVELOPER_PROVIDER=codex
FACTORY_GITHUB_DEFAULT_REVIEWER_PROVIDER=codex
FACTORY_GITHUB_DEFAULT_MAX_PLAN_TASKS=4
FACTORY_GITHUB_DEFAULT_MAX_REVIEW_CYCLES=2
FACTORY_GITHUB_DEFAULT_TIMEOUT_SEC=900
FACTORY_AGENT_MAX_CONCURRENT=1
FACTORY_LIMIT_MONITOR_ENABLED=true
FACTORY_LIMIT_UNKNOWN_POLICY=block
FACTORY_LIMIT_REFRESH_SEC=300
FACTORY_LIMIT_CHECK_TIMEOUT_SEC=25
FACTORY_LIMIT_MIN_REMAINING_PERCENT=5
FACTORY_LIMIT_CODEX_BUCKETS=codex
FACTORY_LIMIT_MAX_PROBES=1
# Leave generated secrets, provider profile mappings and image/version pins intact.
# No registry URL/token until G3; enable auto_install_forms only after G3.
````

### B.2 – Freigabeprotokoll

**Dateipfad:** `freigaben.template.json`

````json
{
  "schema_version": "1.0.0",
  "reference_commit": "d671de2816cd2908462f187b6e041ec652f3c365",
  "note": "G0 ist nur lesende Planung. Alle realen Aktionen benötigen die ausdrückliche Nutzerfreigabe. Keine Werte eigenmächtig setzen. Keine Secrets.",
  "lab": {
    "name": null,
    "absolute_root": null,
    "docker_daemon": null,
    "dedicated": null,
    "port": null
  },
  "scope": {
    "registry_repo": null,
    "test_repositories": [],
    "provider_profiles": [],
    "download_hosts": [],
    "model_job_budget": null,
    "ci_runner_budget": null,
    "cost_limit": null,
    "deadline_utc": null
  },
  "gates": [
    {
      "id": "G0",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G1",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G2",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G3",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G4",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G5",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G6",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    },
    {
      "id": "G7",
      "approved": false,
      "approved_at": null,
      "scope": null,
      "user_confirmation": null
    }
  ]
}
````

### B.3 – Interne API-Testanweisungen

**Dateipfad:** `API-TESTS.md`

````markdown
# Interne API-Testaufrufe und erlaubte Beobachtungen

Referenz: d671de2816cd2908462f187b6e041ec652f3c365, `manager/server.py`, `github-registry/app.py`, `factory.sh`. Alle Aufrufe ausschließlich innerhalb des verifizierten Testprojekts; nicht aus dem Internet. Keine Bearer-Tokens als CLI-Parameter oder in Ausgaben, keine Modell-Jobs über einen beliebigen API-Client auslösen. `factory.sh config` und Start vorher erfolgreich, effektive Compose-Datei/Daemon/Pfade geprüft. Die hier gezeigten Python-Snippets werden nur im isolierten Labor nach jeweiliger Freigabe ausgeführt, nicht durch das Erstellen dieses Pakets.

## Health/Authentifizierung (G1)

Manager `GET /health` ist wie Registry `GET /health` ohne Token erreichbar; Manager meldet Dockerstatus, Registry nur Minimalstatus. `GET /roles`, `/limits`, `/jobs/...` benötigen Manager-Bearer. Registry: GET (READ oder CONTROL oder ADMIN), POST `/bootstrap`, `/boards/ensure`, `/scan` (ADMIN), sonstige POST (CONTROL oder ADMIN); falsches Token 401, gültige unzureichende Rolle 403. Registry-POST akzeptiert keinen nichtleeren Body, anders als Manager. Negative Tests nur mit synthetischen Testidentitäten, keine Rate-/Brute-Force-Tests. Für positive Rechte-Tests GET `/limits` nutzen; schreibende Ziele nur G3/G4. Keine HTTP-Error-Rohtexte weitergeben.

## Gezielte Claude-Statusprobe (G2)

`factory.sh limits-refresh` startet fällige Probes. Folgender Aufruf startet ausdrücklich eine Probe für das dem Reviewer zugeordnete Claude-Profil; bei aktivem Profil oder ausgeschöpfter Probe-Kapazität nicht erneut versuchen. Vorab prüfen, ob eine automatische Probe läuft. Freigabe für echte Providerabfrage erforderlich.

```bash
docker compose --env-file .env exec -T agent-manager python3 - <<'PY'
import json, os
from urllib.request import Request, urlopen
from urllib.error import HTTPError
url='http://127.0.0.1:8080/limits/check'
req=Request(url, method='POST', data=json.dumps({'provider':'claude','role':'reviewer'}).encode(), headers={'Authorization':'Bearer '+os.environ['FACTORY_AGENT_API_TOKEN'],'Content-Type':'application/json'})
try:
    with urlopen(req, timeout=30) as r:
        d=json.load(r)
        print(json.dumps({'http_status':r.status, **{k:d.get(k) for k in ('job_id','provider','profile','status')}}))
except HTTPError as e:
    print(json.dumps({'http_status':e.code,'result':'rejected'}))
PY
```

HTTP 201 zeigt gestartete Probe an, nicht fertige Quote. Bounded polling (keine Endlosschleife). Folgende Leseabfrage gibt nur ausgewählte strukturierte Daten aus:

```bash
docker compose --env-file .env exec -T agent-manager python3 - <<'PY'
import os,json
from urllib.request import Request,urlopen
from urllib.error import HTTPError
url='http://127.0.0.1:8080/limits/availability?provider=claude&role=reviewer'
req=Request(url, headers={'Authorization':'Bearer '+os.environ['FACTORY_AGENT_API_TOKEN']})
try:
    with urlopen(req,timeout=30) as r:
        d=json.load(r); detail=d.get('details',{})
        windows=[{k:w.get(k) for k in ('window','window_minutes','used_percent','remaining_percent','resets_at')} for b in detail.get('buckets',{}).values() for w in b.get('windows',[])]
        print(json.dumps({**{k:d.get(k) for k in ('provider','profile','status','available','fresh','checked_at','age_seconds','worker_image')},'method':detail.get('method'),'contract_version':detail.get('contract_version'),'cli_version':detail.get('cli_version'),'sdk_version':detail.get('sdk_version'),'model_calls':detail.get('model_calls'),'windows':windows}))
except HTTPError as e:
    print(json.dumps({'http_status':e.code,'result':'rejected'}))
PY
```

Scope-Labels ggf. nach zusätzlicher Sichtprüfung redigiert ergänzen. Ausgabe mit offizieller Kontingentanzeige abgleichen. Nur wenn `status=available` UND `fresh=true` UND `available=true`, korrekter Rolle/Profil, Generation und Imagebindung, kann ein autorisierter Job vorgesehen werden. Quote ist keine Reservierung. Fehlergründe auf feste, unkritische Codes reduzieren. `unknown`/`checking`/`exhausted`/stale blockieren. Modell-Start-/Deny-Tests mit FakeEngine, oder real nur wenn ein potenzieller Start im G4-Budget genehmigt ist. Für Modelldurchläufe die reguläre n8n-/GitHub-Pipeline verwenden, nicht das direkte Manager-API als Abkürzung.

## Beobachtungen

- `docker ps` mit Filter `label=factory.owner=<EXAKT-VERIFIZIERTER-LABORNAME>` und `label=factory.managed=true` für dynamische Worker; Dienste über eindeutigen Compose-Projektnamen. Keine Container fremder Projekte stoppen.
- `docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' <test-image>` vergleicht Image-ID und Plattform ohne Umgebungswerte. Weitere Inspect-Ausgabe nur gezielt projiziert (ReadOnly, CapDrop, SecurityOpt, Mount-Ziele/ReadOnly, Labels, State), nie ganzes JSON und keine `Config.Env`-Werte. Für Token-Abwesenheit nur Namen prüfen und Boolean berichten.
- GitHub-Status mit autorisierter API oder UI lesen: Testrepo, Issue-ID, Boardstatus, Branch, PR-Head, Base, Check-Name, App-ID, Abschlussstatus. Kein Token in URLs, keine PII/Accountkennungen in öffentlichen Berichten. Änderungen immer gegen den genehmigten Scope prüfen.
- Logs nur begrenzt und redigiert; `factory.sh github-logs` folgt live (nicht für unbegrenzte Automationsläufe). `docker compose logs --tail=80 <service>` nur im Labor, vor Speicherung redigieren. Kein Download von Providerrohtexten. Schütze n8n-Ausführungshistorie/DB-Backups.
````

## Anhang C – Vollständiges Testrepository und unabhängige Testdaten

Erzeuge die vier Seed-Dateien unter einem gesonderten Testrepo. Der Verzeichnisprefix `seed-repo/` bezeichnet nur den Ablageort des Templates, nicht einen zusätzlichen Unterordner im Zielrepository. Kein echter GitHub-Push ohne G3. Kopiere die optionale CI-Datei erst nach entsprechender CI-Freigabe. Halte das externe Testorakel unverändert außerhalb des Testrepos.

### C.1 – .gitignore

**Dateipfad:** `seed-repo/.gitignore`

````gitignore
__pycache__/
*.pyc
.env
.env.*
.venv/
````

### C.2 – Projektbeschreibung

**Dateipfad:** `seed-repo/README.md`

````markdown
# Factory sandbox sample

Throwaway repository for a controlled Factory integration test. Python standard library only. Current baseline: `normalize_label(value)` strips surrounding whitespace and casefolds text.

Run `python3 -m unittest discover -s tests -v` from the repository root.

No network, secrets, application dependencies or deployment. The seed contains no CI workflow; an optional read-only CI template is supplied separately and may only be installed after approval. Do not copy the external acceptance oracle or Factory's system test package into this repository.
````

### C.3 – Python-Ausgangsprojekt

**Dateipfad:** `seed-repo/factory_sample.py`

````python
"""Harmless test project for Factory system acceptance."""


def normalize_label(value: str) -> str:
    """Trim whitespace and normalize Unicode case."""
    return value.strip().casefold()
````

### C.4 – Basistests

**Dateipfad:** `seed-repo/tests/test_sample.py`

````python
import unittest
from factory_sample import normalize_label


class BaselineTests(unittest.TestCase):
    def test_strip_and_case(self):
        self.assertEqual(normalize_label('  Test  '), 'test')

    def test_empty(self):
        self.assertEqual(normalize_label(' \t '), '')

    def test_unicode(self):
        self.assertEqual(normalize_label('Stra\u00dfe'), 'strasse')


if __name__ == '__main__':
    unittest.main()
````

### C.5 – Konkrete GitHub-Testaufträge

**Dateipfad:** `testdaten/TESTISSUES.md`

````markdown
# Kleine, kontrollierte Entwicklungsaufträge

Diese Texte sind Vorlagen, keine bereits erstellten Issues. Ausschließlich in das ausdrücklich genehmigte Wegwerf-Testrepo übernehmen. Jeden Fall einzeln freigeben. Ein Issue ist kein Auftrag an den orchestrierenden Codex, den Code außerhalb der Factory-Pipeline selbst zu implementieren.

## E2E-01 – Entwicklung Eingang

**Titel:** Factory-Systemtest: normalisierte Labels zählen

**Text:** Ergänze im kleinen Python-Projekt `factory_sample.py` eine öffentliche Funktion `count_labels(values: list[str]) -> dict[str, int]`. Sie soll jedes Label mit der bestehenden Funktion `normalize_label` normalisieren, leere normalisierte Strings ignorieren und die Häufigkeit der übrigen normalisierten Labels als Dictionary zurückgeben. Die Eingabeliste darf nicht verändert werden. Beispiele: `['  Rot ', 'ROT', '', ' Blau ']` ergibt `{'rot': 2, 'blau': 1}`, `[]` ergibt `{}`. Auch Unicode-Casefolding muss funktionieren. Verwende ausschließlich die Python-Standardbibliothek. Ergänze aussagekräftige Unit-Tests in `tests/test_sample.py`; erhalte die vorhandenen Tests und das bisherige Verhalten. Änderungen ausschließlich in `factory_sample.py`, `tests/test_sample.py` und optional `README.md`. Keine Änderungen an CI/Workflows, Credentials, Abhängigkeiten oder an anderen Repositorys. Erstelle eine möglichst kleine Planung (genau ein ausführbarer Task, sofern fachlich möglich); Abhängigkeiten nur falls sinnvoll. Keine produktive Bereitstellung. Das Ergebnis wird unabhängig anhand einer externen Testsuite geprüft.

**Label/Status:** `factory:development`, `Entwicklung Eingang`, manuelle Freigabe nach `Bereit`.

## E2E-02 – Rückfrage (optional)

**Titel:** Ausgabeformat für Labelstatistik präzisieren

**Text:** Ergänze eine Textausgabe für die Labelstatistik. Das gewünschte konkrete Ausgabeformat ist noch nicht entschieden. Bitte vor Implementierung die fehlende Ausgabeformat-Anforderung im ursprünglichen Issue erfragen. Keine Annahme treffen oder Änderungen außerhalb der bestehenden kleinen Python-Dateien vornehmen.

**Erwartung:** Keine Änderung vor Klärung; Rückfrage im Original-Issue, Worker beendet, Antwort allein startet keinen Folgejob. Nach der Nutzerantwort z. B. "je Zeile ein Label und die Anzahl, alphabetisch sortiert" manuell Bereit setzen. Das Modell kann anders reagieren; ein synthetischer Test des Zustandsautomaten ersetzt keinen realen Beleg.

## E2E-03 – Bug / Feature / Priorität (optional)

Lege getrennte Testissues mit den nativen Formularen an: Bug zum definierten Leerstring-Verhalten, Feature für eine kleine alphabetische Ausgabe. Für die Prioritätsprüfung ist kein tatsächlicher Modellverbrauch erforderlich: zunächst AutoRun aus, Labels/Spalten/Queue mit synthetischen Dispatcher-Fällen prüfen. Nur bei genehmigter echter Ausführung konkrete kleine Aufgaben formulieren und tatsächliche verbleibende Budgets prüfen. Kein absichtlich fehlerhafter oder unsicherer Code in produktive Branches einbringen.
````

### C.6 – Externes Akzeptanztestorakel

**Dateipfad:** `testdaten/acceptance_external.py`

````python
"""Independent acceptance oracle. Run only on a reviewed, isolated test checkout.
Usage: python3 acceptance_external.py /absolute/path/to/checked-out-pr-head
The target module is executed; do not run it before reviewing it and isolating it.
Do not put this file in the worker repository. It must remain unchanged.
"""
import importlib.util
import pathlib
import sys
import unittest

if len(sys.argv) != 2:
    raise SystemExit('Provide the separately reviewed test checkout path.')
root = pathlib.Path(sys.argv.pop(1)).resolve(strict=True)
path = root / 'factory_sample.py'
if not path.is_file() or path.is_symlink():
    raise SystemExit('Expected regular factory_sample.py in approved checkout.')
spec = importlib.util.spec_from_file_location('sandbox_sample', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Acceptance(unittest.TestCase):
    def test_baseline(self):
        self.assertEqual(module.normalize_label('  TeSt  '), 'test')
        self.assertEqual(module.normalize_label('Stra\u00dfe'), 'strasse')
        self.assertEqual(module.normalize_label(' \t'), '')

    def test_counts(self):
        self.assertEqual(module.count_labels(['  Rot ', 'ROT', '', ' Blau ']), {'rot': 2, 'blau': 1})

    def test_empty(self):
        self.assertEqual(module.count_labels([]), {})
        self.assertEqual(module.count_labels(['', ' ', '\t\n']), {})

    def test_unicode_and_immutability(self):
        labels = ['Stra\u00dfe', 'STRASSE', '  A ', 'a', '  ']
        original = labels.copy()
        self.assertEqual(module.count_labels(labels), {'strasse': 2, 'a': 2})
        self.assertEqual(labels, original)

    def test_independent_results(self):
        result = module.count_labels(['a', 'b', 'a'])
        self.assertEqual(result, {'a': 2, 'b': 1})
        self.assertEqual(module.count_labels(['b']), {'b': 1})
        self.assertEqual(result, {'a': 2, 'b': 1})


if __name__ == '__main__':
    unittest.main()
````

### C.7 – Optionale CI-Vorlage

**Dateipfad:** `testdaten/optional-ci/factory-tests.yml`

````yaml
name: Factory sandbox tests
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  factory-tests:
    name: factory-tests
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2, verified tag reference
        with:
          persist-credentials: false
      - run: python3 -m unittest discover -s tests -v
````

## Anhang D – Ergebnisbericht und Ergebnisdaten

Materialisiere die Vorlagen nur im Testarbeitsverzeichnis. Alle 49 Fälle beginnen mit `not_run`. Die Datei `ergebnis.json` ist eine Arbeitskopie der Vorlage, keine Änderung am Testkatalog.

### D.1 – Berichtsvorlage

**Dateipfad:** `BERICHT-VORLAGE.md`

````markdown
# Factory – Systemtestbericht

> Vorlage. Alle Angaben mit tatsächlich beobachteten Daten befüllen. Keine Secrets, Roh-OAuth-Daten, Account-PII oder vollständigen Env-/Inspect-Dumps. Keine aus historischen Projektprotokollen übernommenen Resultate als neu ausgeführt ausweisen.

## 1. Zusammenfassung und Entscheidung

- Referenzcommit: d671de2816cd2908462f187b6e041ec652f3c365
- Tatsächlicher Commit / Tree / Arbeitsbaum:
- Zeitraum (UTC und lokale Zeitzone):
- Empfehlung: STOP / OFFLINE_ONLY / CONTROLLED_PILOT / RELEASE_REVIEW_REQUIRED
- Begründung, reale End-to-End-Abdeckung, kritische Blocker:
- Anzahl geplant / ausgeführt / bestanden / fehlgeschlagen / blockiert / übersprungen / nicht ausgeführt:

## 2. Scope und Freigaben

- Testhost, OS, Architektur, RAM/CPU/Disk, Docker/Compose/Buildx, exklusiver Test-Daemon:
- Testprojekt, Datenpfade, Port, Netzwerke:
- Genehmigte Testrepos/Registry, Provider/Rollenprofile (keine Account-IDs):
- Freigaben G1–G7, Genehmigungszeitpunkte, Budget für Modellstarts und CI, tatsächlich verbrauchte Starts/Probes:
- Nachweis der Abgrenzung zur bestehenden Installation:
- Abweichungen vom Paket und Nutzerentscheidung:

## 3. Technische Abnahme

- Sieben erwartete/geladene Image-IDs und Plattformen, tatsächlicher Release-Gate-Status:
- Dienst-/DB-/Workflowzustand und Auth-/Containergrenzen:
- Tatsächlich ausgeführte Python-/Node-/Shell-/DB-/SDK-Tests (je Version, Befehl, Exitcode, Testanzahl, Skip-Gründe):
- Quoten je Provider und Rolle: Messzeit, Fenster, verbraucht/frei, Reset, fresh, Freigabe, Nutzerabgleich; keine erfundenen Fenster.
- GitHub-Registry/Boards/Labels, Plan-/Task-Zusammenhänge, Run-/Job-ID, PR-Head/Base, Review- und CI-Nachweis:
- Externes Testorakel: Hash des unveränderten Orakels, Zielcommit, Ergebnis und Isolation:
- Recovery/Retention/Restore, tatsächlich beobachtete Ressourcen und Testdauer:

## 4. Fallprotokoll

Alle 49 Testfälle aus `testplan.json` müssen in `ergebnis.json` genau einmal erscheinen. Je Fall: ID, erwartetes Verhalten, tatsächliches Ergebnis, Prüfmethode, Start/Ende, redigierter Befehl, Exitcode soweit vorhanden, Status und Belegpfad. Negative Deny-Fälle sind erfolgreich, wenn das erwartete Deny-Verhalten eintritt. Reproduzierte Defekte bleiben failed. Nicht ausgeführte Fälle mit Begründung und ohne erfundene Exitcodes.

## 5. Befunde

Je Befund stabile ID, Schweregrad, konkrete Voraussetzung, beobachtete Auswirkung, Commit, Pfad/Symbol/Zeile, reproduzierbarer harmloser Test, Soll/Ist, Evidenz, empfohlene Korrektur, Abnahmekriterium. CR-042 und CR-046 separat; bei unverändertem Referenzstand nicht wegen eines anderen erfolgreichen Tests schließen. Keine eigenmächtige Reparatur im Rahmen der Abnahme.

## 6. Offene Aufgaben und Abschlusszustand

- Nicht abgenommene Provider/Pläne und fehlende Rechte/Ressourcen:
- AutoRun/AutoMerge/AutoPublish und Workflow-Aktivierung nach Abschluss:
- Laufende/queued Jobs, verbliebene Container, Daten und Testrepos:
- Tatsächliche Remote-Writes im erlaubten Scope und ggf. ungeklärte Vorgänge:
- Rückbau nur nach Freigabe; keine Löschung produktiver Daten:
- Nächste Tests, Fixes und Voraussetzungen für eine separate Produktionsfreigabe:

## 7. Anlagen

`ergebnis.json`, `findings.jsonl`, redigierte `evidence/`, `SHA256SUMS.txt`; Status des Offline-Validators. Ein strukturell gültiger Bericht ist kein Beweis, dass seine Angaben wahr sind.
````

### D.2 – Maschinenlesbare Ergebnisvorlage

**Dateipfad:** `ergebnis.template.json`

````json
{
  "schema_version": "1.0.0",
  "reference_commit": "d671de2816cd2908462f187b6e041ec652f3c365",
  "actual_commit": null,
  "run_id": null,
  "started_at": null,
  "finished_at": null,
  "environment": {
    "host_os": null,
    "architecture": null,
    "docker_version": null,
    "compose_version": null,
    "buildx_version": null,
    "lab_name": null,
    "scope_verified": false
  },
  "approved_gates": [],
  "actual_model_starts": null,
  "actual_status_probes": null,
  "image_identities": [],
  "recommendation": "OFFLINE_ONLY",
  "findings": [],
  "limitations": [
    "Vorlage: noch keine Prüfung ausgeführt."
  ],
  "tests": [
    {"id":"T01","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T02","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T03","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T04","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T05","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T06","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T07","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T08","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T09","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T10","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T11","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T12","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T13","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T14","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T15","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T16","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T17","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T18","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T19","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T20","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T21","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T22","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T23","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T24","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T25","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T26","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T27","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T28","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T29","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T30","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T31","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T32","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T33","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T34","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T35","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T36","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T37","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T38","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T39","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T40","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T41","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T42","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T43","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T44","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T45","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T46","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T47","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T48","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."},
    {"id":"T49","status":"not_run","method":null,"started_at":null,"finished_at":null,"command":null,"exit_code":null,"observed":null,"evidence":[],"finding_ids":[],"reason":"Noch nicht ausgeführt."}
  ]
}
````

### D.3 – Ergebnisvalidator

**Dateipfad:** `validate_results.py`

````python
"""Offline structural validation only; never runs a test or connects to a service."""
import json
import sys
from pathlib import Path, PurePosixPath


def require(value, message):
    if not value:
        raise ValueError(message)


def validate(plan, report):
    require(report.get('schema_version') == plan['schema_version'] == '1.0.0', 'Unsupported schema version')
    require(report.get('reference_commit') == plan['reference_commit'], 'Wrong reference commit')
    tests = {t['id']: t for t in plan['tests']}
    result = {t['id']: t for t in report['tests']}
    require(len(tests) == len(plan['tests']) and len(result) == len(report['tests']), 'Duplicate test ID')
    require(set(tests) == set(result), 'Missing or unknown test IDs')
    gates = {g for g in report['approved_gates']}
    require(gates <= {f'G{i}' for i in range(8)}, 'Invalid approval gate ID')
    require(report['recommendation'] in {'STOP', 'OFFLINE_ONLY', 'CONTROLLED_PILOT', 'RELEASE_REVIEW_REQUIRED'}, 'Invalid recommendation')
    counts = dict.fromkeys(('passed', 'failed', 'blocked', 'skipped', 'not_run'), 0)
    for key, t in result.items():
        require(t['status'] in counts, f'{key}: invalid status')
        counts[t['status']] += 1
        executed = t['status'] in {'passed', 'failed'}
        if executed:
            require(set(tests[key]['gates']) - {'G0'} <= gates, f'{key}: missing recorded gates')
            require(t['method'] in tests[key]['methods'], f'{key}: unexpected method')
            require(bool(t['observed']) and bool(t['evidence']), f'{key}: missing observed result or evidence')
            require(t['started_at'] and t['finished_at'], f'{key}: missing execution timestamps')
            require(bool(t['command']), f'{key}: missing test procedure or redacted command')
        else:
            require(t['exit_code'] is None, f'{key}: nonexecuted test has exit code')
            require(bool(t['reason']), f'{key}: missing reason')
        require(isinstance(t['evidence'], list), f'{key}: evidence must be list')
        for name in t['evidence']:
            path = PurePosixPath(name)
            require(not path.is_absolute() and '..' not in path.parts and '\\' not in name, f'{key}: evidence path must be safe and relative')
        for dep in tests[key]['depends_on']:
            require(dep in tests and dep != key, f'{key}: unknown/self dependency')
            if t['status'] == 'passed':
                require(result[dep]['status'] == 'passed', f'{key}: dependency {dep} not passed; clarify actual test plan/scope')
    if report['recommendation'] in {'CONTROLLED_PILOT', 'RELEASE_REVIEW_REQUIRED'}:
        require(report['environment']['scope_verified'] is True, 'Scope not verified')
        require(bool(report['actual_commit']), 'Actual commit missing')
        require(all(result[k]['status'] == 'passed' for k,r in tests.items() if r['tier'] == 'core'), 'Not all core test cases passed')
        require(result['T27']['method'] == result['T29']['method'] == 'live', 'No actual development/review proof')
        require(isinstance(report['actual_model_starts'], int) and report['actual_model_starts'] > 0, 'Actual model start count required')
    if report['recommendation'] == 'RELEASE_REVIEW_REQUIRED':
        require(all(result[k]['status'] == 'passed' for k in ('T34','T35','T38','T39','T40','T42','T43','T45')), 'Required recovery and CR regression evidence missing')
    return counts


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('Usage: python3 validate_results.py testplan.json ergebnis.json')
    try:
        plan, report = [json.loads(Path(p).read_text(encoding='utf-8')) for p in sys.argv[1:]]
        counts = validate(plan, report)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise SystemExit('INVALID: ' + str(exc)) from None
    print(json.dumps({'structural_validation': 'passed', 'counts': counts}, indent=2))
````

## Anhang E – Maschinenlesbarer vollständiger Testkatalog

Speichere den folgenden JSON-Block als `testplan.json`. Er enthält alle 49 Testfälle unverändert gegenüber dem ursprünglichen Paket; lediglich die JSON-Formatierung wurde komprimiert. Verwende ihn für die Abhängigkeitsreihenfolge und die abschließende Strukturprüfung.

### E.1 – Testplan

**Dateipfad:** `testplan.json`

````json
{
  "schema_version": "1.0.0",
  "project": "Factory v5.16",
  "reference_commit": "d671de2816cd2908462f187b6e041ec652f3c365",
  "scope": "Kontrollierter System- und Integrationstest, kein Produktions-Go",
  "phases": [
    {
      "id": 0,
      "title": "Host und Freigaben"
    },
    {
      "id": 1,
      "title": "Installation und Release"
    },
    {
      "id": 2,
      "title": "Offline-Tests und n8n"
    },
    {
      "id": 3,
      "title": "Provider und Kontingente"
    },
    {
      "id": 4,
      "title": "GitHub-Registry"
    },
    {
      "id": 5,
      "title": "Minimaler End-to-End-Ablauf"
    },
    {
      "id": 6,
      "title": "Recovery und Schutzgrenzen"
    },
    {
      "id": 7,
      "title": "CI und Merge"
    },
    {
      "id": 8,
      "title": "Betrieb und Abschluss"
    }
  ],
  "tests": [
    {"id":"T01","phase":0,"title":"Host- und Docker-Inventar","gates":["G0"],"depends_on":[],"methods":["static"],"tier":"core","procedure":"OS, Architektur, Docker-Kontext/Version, Compose, Buildx, Ressourcen und Zeitsynchronisation lesen; VM/Daemon identifizieren.","expected":"Bekannter Linux-Host; keine unklaren Daemon-/Kontextwechsel; ausreichend Ressourcen oder klarer Blocker.","evidence":"Redigierte Hostdaten und Toolversionen.","known_findings":[]},
    {"id":"T02","phase":0,"title":"Quellstand und Testscope","gates":["G0"],"depends_on":["T01"],"methods":["static"],"tier":"core","procedure":"HEAD/Commit und Git-Status lesen; freigegebene absolute Labordatenpfade, Projektname, Netze, Port, Zielrepos und Gates dokumentieren.","expected":"d671de2 oder genehmigter neu abgeglichener Stand; keine Kollision oder produktive Pfade.","evidence":"Commit, Dirty-State, Scope, Gate-Protokoll.","known_findings":[]},
    {"id":"T03","phase":1,"title":"Frische Env und Isolation","gates":["G1"],"depends_on":["T02"],"methods":["offline_runtime"],"tier":"core","procedure":"Neuen Clone in exklusivem Labor anlegen, init einmalig, Nicht-Secret-Overrides übernehmen; config --quiet via factory.sh; Mount-/Netz-/Port-Scope prüfen.","expected":"Einzigartige Testkonfiguration, generierte Secrets getrennt, Loopback-Bind, Automatik aus, keine Änderungen außerhalb des Labors.","evidence":"Nur redigierte Config-Projektion und Pfad-/Name-Prüfung.","known_findings":[]},
    {"id":"T04","phase":1,"title":"Release-Image-Identitäten","gates":["G1"],"depends_on":["T03"],"methods":["offline_runtime"],"tier":"core","procedure":"Gepinnte sieben Linux/amd64-Images laden/bauen, release-audit.py --verify, release-security.py --verify; mit Referenz-TSV abgleichen.","expected":"Sieben tatsächliche IDs/Plattformen entsprechen Referenz; Gate erfolgreich. Bei abweichendem Host/Build separate Freigabe und eindeutiger Blocker.","evidence":"IDs, Plattform, Exitcodes, redigierte Audit-Ergebnisse.","known_findings":[]},
    {"id":"T05","phase":1,"title":"Factory-Dienste starten","gates":["G1"],"depends_on":["T04"],"methods":["offline_runtime"],"tier":"core","procedure":"start --release-images; status, n8n readiness, PostgreSQL health, database-setup exit, Manager und Registry health.","expected":"Fünf Dienste bereit, Setup Exit 0, nur n8n auf freigegebenem Loopback-Port.","evidence":"Gezielte Zustands-/Portausgabe, Healthcodes.","known_findings":[]},
    {"id":"T06","phase":1,"title":"Workspace und Worker-Smokes","gates":["G1"],"depends_on":["T05"],"methods":["offline_runtime"],"tier":"core","procedure":"doctor, worker-versions, smoke all; vor/nach Labor-Container und Resultate vergleichen.","expected":"Drei Smoke-Erfolge ohne echte Modellinferenz; Versionen und Bind-Mount-Semantik korrekt.","evidence":"Versionen, Status, IDs und Exitcodes.","known_findings":[]},
    {"id":"T07","phase":1,"title":"Container- und Credential-Isolation","gates":["G1"],"depends_on":["T05","T06"],"methods":["offline_runtime","mock"],"tier":"core","procedure":"Nur erforderliche Inspect-Felder; Manager-Socket exklusiv; n8n/Registry/Worker ohne Socket; Policies, seed read-only, tmpfs, User, Caps; synthetische Canary.","expected":"Keine Auth-Mount-/Policy-Regressionslücke im beobachteten Scope; keine Tokenwerte in Belegen.","evidence":"Redigierte Feldprojektion; Canary-Bools.","known_findings":[]},
    {"id":"T08","phase":1,"title":"Datenbank- und Dienstrollen","gates":["G1"],"depends_on":["T05"],"methods":["offline_runtime"],"tier":"core","procedure":"DB-Setup, Rollen/Grants und getrennte Datenbanken lesen; minimaler Login-/Deny-Test nur mit Labordaten.","expected":"factory_n8n/factory_sync/factory_registry getrennt; Registry nicht in n8n-DB berechtigt; kein privilegierter Runtime-Login.","evidence":"Rollen/Grants ohne Passwörter; Verbindungsergebnisse.","known_findings":[]},
    {"id":"T09","phase":2,"title":"Python-Suite","gates":["G1"],"depends_on":["T03"],"methods":["offline_runtime"],"tier":"core","procedure":"Tests/Imports prüfen; isolierte Kopie ohne echte Secrets/DSN; pytest -q.","expected":"Keine unerwarteten Fehlschläge; Skips zählen und begründen. Historische 214/130 nur Vergleichswert.","evidence":"Befehl, Version, Exitcode, Test-/Subtest-/Skip-Zählung.","known_findings":[]},
    {"id":"T10","phase":2,"title":"Node- und SDK-Regressionssuite","gates":["G1"],"depends_on":["T03"],"methods":["offline_runtime"],"tier":"core","procedure":"node --test tests/test_claude_limits.mjs; check_claude_protocol.mjs und check_claude_sdk.mjs mit gepinntem SDK und isoliertem synthetischem CLI/Netz none.","expected":"Mindestens alle vorhandenen Tests bestehen; render event streng geprüft; keine echte Modellanfrage; keine neue positive Freigabe ohne Report.","evidence":"Testzählung; synthetischer Trap-/Ledger-Nachweis.","known_findings":[]},
    {"id":"T11","phase":2,"title":"Shell-Suiten","gates":["G1"],"depends_on":["T03"],"methods":["offline_runtime"],"tier":"extended","procedure":"Fünf bekannte Shell-Suiten nach Sicherheitsprüfung in isolierter Kopie mit synthetischen Pfaden ausführen.","expected":"Keine unerwarteten Fehler; keine Änderungen realer Bind-Mounts.","evidence":"Exitcodes und Testscope pro Suite.","known_findings":[]},
    {"id":"T12","phase":2,"title":"PostgreSQL-Scheduler-Integration","gates":["G1"],"depends_on":["T03"],"methods":["offline_runtime"],"tier":"extended","procedure":"Dedizierten Test-PG-Server und nur dessen DSN für test_claim_scheduler.py; temporäre Datenbank und Cleanup kontrollieren.","expected":"DB-/Workflow-Integration besteht; Single-Claim, Fairness, Ownership- und Recovery-Verträge.","evidence":"Exitcode, Testanzahl, DB-Isolation/cleanup.","known_findings":[]},
    {"id":"T13","phase":2,"title":"n8n-Owner und Workflow-Import","gates":["G1"],"depends_on":["T05"],"methods":["offline_runtime"],"tier":"core","procedure":"Nutzer richtet lokalen Owner ein; Autoimport im Labor aktivieren, config anwenden, workflows-check/sync-status, ID-Abgleich.","expected":"Alle 12 referenzierten JSONs importiert, stabile IDs, gültige Header-Auth; 07/08 nicht publiziert.","evidence":"Workflow-ID-Liste und nicht geheime Aktivierungszustände.","known_findings":[]},
    {"id":"T14","phase":2,"title":"Workflow-Neustart/Idempotenz","gates":["G1"],"depends_on":["T13"],"methods":["offline_runtime"],"tier":"core","procedure":"Im Leerlauf nur Test-Workflow-Sync neu starten; Status vor/nach vergleichen.","expected":"Keine Duplikate oder unnötiger Reimport unveränderter Dateien; Owner/Credentials erhalten.","evidence":"Anzahl/IDs, Importerstatus.","known_findings":[]},
    {"id":"T15","phase":3,"title":"Codex-Anmeldung je benötigter Rolle","gates":["G2"],"depends_on":["T06","T13"],"methods":["live"],"tier":"core","procedure":"Nutzer meldet planner, developer, reviewer offiziell in separaten Testprofilen an; auth-status redigiert prüfen.","expected":"Benötigte Profile sind gültig; Reviewer und Developer getrennt; keine Aussage über separate Abo-Limits.","evidence":"Provider/Rolle/Profil und Loginstatus, keine PII.","known_findings":[]},
    {"id":"T16","phase":3,"title":"Codex-Quota-Vertrag","gates":["G2"],"depends_on":["T15"],"methods":["live"],"tier":"core","procedure":"limits-refresh/status bzw. interne Leseabfrage; tatsächliche Buckets/Windows/Reset mit offizieller Anzeige vergleichen.","expected":"Frische strukturierte Messung; Werte korrekt, relevante Sperren wirksam; ausreichend Reserve für G4 nötig.","evidence":"Zeitstempel, normalisierte Fenster, Nutzerabgleich, Gate.","known_findings":[]},
    {"id":"T17","phase":3,"title":"Claude-Pro-Quota-Live-Test","gates":["G2"],"depends_on":["T06","T13"],"methods":["live"],"tier":"extended","procedure":"Offizieller Login claude reviewer; gezielte Probe gemäß API-TESTS.md; Anzeigevergleich.","expected":"Contract 1, Versionspins, model_calls=0, echte 5h/Woche, ggf. Scopes, null Reset zulässig; Reserve korrekt bewertet.","evidence":"Datensparsame Messung und Nutzerabgleich.","known_findings":[]},
    {"id":"T18","phase":3,"title":"Gemini-Status und Gate","gates":["G2"],"depends_on":["T06","T13"],"methods":["live"],"tier":"extended","procedure":"Nutzer meldet genehmigtes Gemini-Testprofil an; native Statusprobe auslösen; parse und Freigabe prüfen.","expected":"Kein erfundener Prozent-/Resetwert; unknown unter block-Policy gesperrt. Kein Modellstart bei unbekanntem Status.","evidence":"Status, Grund, Gate; keine rohe Terminalausgabe.","known_findings":[]},
    {"id":"T19","phase":3,"title":"Quota-Sperren und Validierungsgrenzen","gates":["G1"],"depends_on":["T09"],"methods":["mock","offline_runtime"],"tier":"core","procedure":"Synthetische Fälle unknown/exhausted/checking/stale, Reserve-Gleichheit, fehlende Fenster, falsche Generation/Image-ID, malformed report; CR-045.","expected":"Kein Start bei ungültigen/unzureichenden Daten; keine Exception/positive Freigabe; gültige Werte erhalten.","evidence":"Mock-/Testassertions, Exitcode.","known_findings":["CR-045"]},
    {"id":"T20","phase":3,"title":"Workflow 10 und Frische","gates":["G2"],"depends_on":["T13","T16"],"methods":["live"],"tier":"core","procedure":"1-Minuten-Workflow, asynchrone Probes, Zeitstempel/Fenster, max 1 Probe und Rollenzuordnung prüfen.","expected":"Zeitplan und Normalisierung korrekt; keine Modellturns; 300s TTL, keine unberechtigte Doppelprobe; unvollständige Probe bleibt checking/unknown.","evidence":"Workflow-Ausführungen, Job-IDs, Zeitstempel.","known_findings":[]},
    {"id":"T21","phase":4,"title":"Private Test-Registry und Bootstrap","gates":["G3"],"depends_on":["T05","T13","T02"],"methods":["live"],"tier":"core","procedure":"Explizit genehmigte Registry und Seed-Ziel vorbereiten; Tokens getrennt; Bootstrap, eine gültige .repo-Datei, Scan.","expected":"Nur Testrepo in Allowlist, Bootstrap einmalig; kein Modellstart; keine Remote-Änderung außerhalb Scope.","evidence":"Registry- und Testrepo-ID/Branch, Scanstatus.","known_findings":[]},
    {"id":"T22","phase":4,"title":"Boards, Status und Issue-Formulare","gates":["G3"],"depends_on":["T21"],"methods":["live"],"tier":"core","procedure":"auto_install_forms nur jetzt aktivieren; boards-ensure, scan, erneut ensure; Statusoptionen/Labels/Formulare/Links prüfen.","expected":"Ein Board je Ziel, keine Duplikate, 3 Eingangstypen, korrekte native Statuswerte.","evidence":"Board/Statusoptionen, Form-/Label-Nachweise.","known_findings":[]},
    {"id":"T23","phase":4,"title":"AutoRun aus und Allowlist-Negativtest","gates":["G3"],"depends_on":["T22"],"methods":["live"],"tier":"core","procedure":"Autorisierte Testkarte Bereit, AutoRun=false; nur Test-Registry ungültige/doppelte URL testen und wiederherstellen.","expected":"Kein Modellstart, ungültiger Scan sichtbar, gültige Alt-Konfiguration bleibt; keine Discovery.","evidence":"Workerzählung, Scan-/Deny-Status, wiederhergestellte Allowlist.","known_findings":[]},
    {"id":"T24","phase":4,"title":"Registry- und Manager-Auth-Grenzen","gates":["G1"],"depends_on":["T05"],"methods":["offline_runtime","mock"],"tier":"core","procedure":"Interne minimal health; nicht autorisierte GET/POST mit synthetischen Tokens, READ/CONTROL/ADMIN-Matrix ohne tatsächlichen Remote-Write.","expected":"Health minimal; sensible Manager-API 401 ohne Token; Registry 401/403 passend, role-spezifische Grenzen.","evidence":"HTTP-Statusmatrix, keine Tokenwerte.","known_findings":[]},
    {"id":"T25","phase":5,"title":"Seed-Baseline und Issue-Freigabe","gates":["G3","G4"],"depends_on":["T16","T19","T20","T21","T22","T23","T24","T07","T08","T09","T10","T14"],"methods":["live"],"tier":"core","procedure":"Seed ohne CI standardmäßig; Python-Tests grün; E2E-01 Issue; Budget, separate Profile; AutoRun gezielt aktivieren, auto_plan_on_create=false, 07 manuell. CI-Vorlage nur mit ausdrücklich genehmigten Runner-Läufen kopieren.","expected":"Keine Arbeit vor Bereit; nur genehmigte Testkarte und ein frischer Planner nach Freigabe.","evidence":"Seed-Commit, Issue-/Run-/Job-ID, Freigabezeitpunkt.","known_findings":[]},
    {"id":"T26","phase":5,"title":"Planergebnis und native Taskabhängigkeiten","gates":["G3","G4"],"depends_on":["T25"],"methods":["live"],"tier":"core","procedure":"Planner-Ausgabe, Unterissue-Links, aktive Planrevision und Status prüfen; keine erzwungene Textgleichheit.","expected":"Vollständiger gültiger Plan; Parent erst nach Veröffentlichung erledigt; nur unblocked Tasks Bereit. Ein ausführbarer Task angestrebt; bei mehreren Tasks Budget und Zwischenmerges getrennt freigeben.","evidence":"Plan-/Task-IDs, native Links, Statusübergänge.","known_findings":[]},
    {"id":"T27","phase":5,"title":"Frischer Developer und Veröffentlichung","gates":["G3","G4"],"depends_on":["T26"],"methods":["live"],"tier":"core","procedure":"Nur eine genehmigte ausführbare Aufgabe starten, Checkout-Commit, Branch/PR und geänderte Pfade prüfen.","expected":"Ein neuer Worker, richtiger PR/Head, ausschließlich erlaubte Dateien; keine direkten menschlichen Ersatzcommits.","evidence":"Job-/Run-ID, Base/Head, PR, Diff-Übersicht.","known_findings":[]},
    {"id":"T28","phase":5,"title":"Unabhängige fachliche Akzeptanz","gates":["G1"],"depends_on":["T27"],"methods":["offline_runtime"],"tier":"core","procedure":"Vollständigen Feature-Stand (ein PR oder genehmigt abgeschlossene Teilaufgaben) gepinnt getrennt auschecken; Code vor Ausführung prüfen; eigene Unit-Tests plus acceptance_external.py offline isoliert.","expected":"Baseline erhalten und 5 externe Akzeptanztests bestanden; keine Änderung des Orakels/CI zur Erfolgsmanipulation.","evidence":"Test-Exitcodes und SHA des Orakels/PR-Heads.","known_findings":[]},
    {"id":"T29","phase":5,"title":"Unabhängiger echter Review","gates":["G3","G4"],"depends_on":["T27"],"methods":["live"],"tier":"core","procedure":"Gültiges getrenntes Reviewerprofil, neuer Container, Review an Head/Base gebunden; Pass/Fail/Rueckfrage nachvollziehen.","expected":"Review findet tatsächlich statt und richtige Folgeaktion; End-to-End-Erfolg verlangt nach allen zulässigen Korrekturen Pass für aktuellen Head.","evidence":"Review-/Job-ID, Head/Base, Status/Fehlerbericht.","known_findings":[]},
    {"id":"T30","phase":5,"title":"Rückfrage und manuelle Fortsetzung","gates":["G3","G4"],"depends_on":["T25"],"methods":["live","mock"],"tier":"extended","procedure":"E2E-02 oder synthetisches needs_input; Originalkommentar, Antwort ohne Bereit, dann manuelle Freigabe.","expected":"Worker endet; keine automatische Fortsetzung durch Antwort; nach Freigabe neuer Job.","evidence":"Issue-/Job-IDs, Statusverlauf; Methode eindeutig.","known_findings":[]},
    {"id":"T31","phase":5,"title":"Review-Fail, Rework und Retry-Grenze","gates":["G3","G4"],"depends_on":["T29"],"methods":["live","mock"],"tier":"extended","procedure":"Genehmigten echten Review-Fail oder synthetischen gebundenen Report verarbeiten; geändertes Defekt-Issue nicht als neuen Auftrag nutzen; Wiederholungsgrenze.","expected":"Fehler-Issue, canonical report, gleiche PR, neuer Worker/Head/Review, begrenzte Retries.","evidence":"Run-/PR-/Head- und Berichtsdigest-Verknüpfung.","known_findings":[]},
    {"id":"T32","phase":5,"title":"Priorität, Fairness, keine Präemption","gates":["G6"],"depends_on":["T12"],"methods":["mock","offline_runtime"],"tier":"extended","procedure":"Deterministische SQL-/Mock-Fälle für Entwicklung>Bug>Feature, Recovery/neue/Dependency-Queue und laufenden Worker.","expected":"Globale Priorität, jede Gruppe bevorzugt spätestens dritter Claim, keine Präemption und keine Doppelclaims.","evidence":"Scheduler-Testassertions und DB-Scope.","known_findings":[]},
    {"id":"T33","phase":5,"title":"Automatische Merge-Sperre im Minimalpfad","gates":["G3","G4"],"depends_on":["T29"],"methods":["live"],"tier":"core","procedure":"AutoMerge-Flags false, CI-Status lesen (falls G4-CI genehmigt), Workflow 08 nur kontrolliert im Testscope prüfen.","expected":"PR nicht durch Factory automatisch gemergt; Sperrgrund korrekt.","evidence":"Flag-/PR-Zustand, aktuelle SHA.","known_findings":[]},
    {"id":"T34","phase":6,"title":"CR-042: TTL/Reset während letzter Leseoperation","gates":["G6"],"depends_on":["T09"],"methods":["mock"],"tier":"extended","procedure":"FakeEngine/FakeClock: in _probe_result Alter 299 auf 301s bzw. Reset überschreiten. Regulär und resume_job; gültiger Retry.","expected":"Soll: kein Modellstart, Pending bereinigt, Dispatchidentität erhalten. Referenzdefekt erwartbar; bei Repro failed.","evidence":"Konkrete Mock-Startaufrufe und Zeit-/State-Assertions.","known_findings":["CR-042"]},
    {"id":"T35","phase":6,"title":"CR-046: verspäteter Fehlerstatus","gates":["G6"],"depends_on":["T09"],"methods":["mock"],"tier":"extended","procedure":"Deterministische Barrier A Fehler, B neuer Erfolg, A verspätete Catch-Verarbeitung; zusätzlich Loginwechsel; echter neuester Fehler.","expected":"Soll: neuester Erfolg/Generation maßgeblich; neuester Fehler blockiert; Referenzdefekt erwartbar, bei Repro failed.","evidence":"Interleaving, Status vor/nach, Cooldown ohne Rohdaten.","known_findings":["CR-046"]},
    {"id":"T36","phase":6,"title":"Probe-Scheduler und isolierte Fehler","gates":["G6"],"depends_on":["T09"],"methods":["mock"],"tier":"extended","procedure":"FakeEngine: fehlendes Image, defekte Metadaten, Profile A/B, parallele Refreshes, fast abgeschlossene Probe, limit max.","expected":"CR-043/044 regressionsfrei: weitere Profile, keine unnötigen Duplikate, Kapazitätsgrenze; globaler Ausfall separat.","evidence":"Start-/Skip-Counts und sanitizierte Fehler.","known_findings":["CR-043","CR-044"]},
    {"id":"T37","phase":6,"title":"Freigabe- und Credential-Generation","gates":["G6"],"depends_on":["T19"],"methods":["mock"],"tier":"extended","procedure":"Generation/Imagewechsel während Checkout, Recovery created, Logout/cache; synthetische Seed-Files und sichere Repro.","expected":"Alte Messung/Seed nicht freigegeben, kein doppelter Start, neue legitime Messung ermöglicht Retry.","evidence":"Mock-Docker und Workspace-Status.","known_findings":["CR-042"]},
    {"id":"T38","phase":6,"title":"Quiescenter Factory-Neustart","gates":["G6"],"depends_on":["T14","T21"],"methods":["offline_runtime"],"tier":"extended","procedure":"Aktive Jobs ausschließen; nur identifiziertes Labor stoppen/starten, vorher/nach DB/Workflow-/Registry-State prüfen.","expected":"Daten und Secrets bleiben erhalten; keine unbeauftragten Worker oder doppelten Objekte.","evidence":"Vor-/Nach-IDs, Dienstzustände und Backup-Existenz.","known_findings":[]},
    {"id":"T39","phase":6,"title":"Manager-Recovery und Orphan-Checkout","gates":["G6"],"depends_on":["T09"],"methods":["mock","offline_runtime"],"tier":"extended","procedure":"Separater Fake-/Labor-Managerabbruch vor/nach Checkout/Create; bestehende Run-ID erneut dispatchen; orphan helper erfassen.","expected":"Kein Doppelstart oder kollidierende Reservation; gezielte Cleanup-Regeln; sichtbarer Blocker falls orphan bleibt.","evidence":"Container-/Run-IDs, Recovery-/Cleanup-Evidenz.","known_findings":[]},
    {"id":"T40","phase":6,"title":"Dienstfehler und Recovery","gates":["G6"],"depends_on":["T05"],"methods":["mock","offline_runtime"],"tier":"extended","procedure":"Registry/n8n/PG separat im Testkontext kurz ausfallen lassen, keine realen Modellstarts während Störung.","expected":"Kontrollierter Fehler/Backoff, Wiederanlauf, keine Doppelpublikation; keine globalen Daemon-Eingriffe.","evidence":"Fehlercodes, Retryzeit, Zustände vor/nach.","known_findings":[]},
    {"id":"T41","phase":6,"title":"Retention, Timeout, Workspace-Budgets","gates":["G6"],"depends_on":["T09"],"methods":["mock","offline_runtime"],"tier":"extended","procedure":"Synthetische kurze Fristen, ACK, Quarantäne, volle logische Kapazität und fehlerhafte Jobs; nicht physisch Datenträger füllen.","expected":"Timeout/Cap greifen; unbestätigte Daten geschützt, nur eigene Testressourcen bereinigt.","evidence":"Fristen, Status, bereinigte Test-IDs.","known_findings":[]},
    {"id":"T42","phase":6,"title":"Backup und separater Restore","gates":["G6"],"depends_on":["T08","T38"],"methods":["offline_runtime"],"tier":"extended","procedure":"Ruhiges Labor sichern, ausschließlich in separates Wegwerfziel mit passenden Schlüsseln wiederherstellen; Datenintegrität prüfen.","expected":"Verifizierte Wiederherstellung, keine realen Daten überschrieben; Backup bleibt lokal privat.","evidence":"Restored Counts/Checks, keine Dump-Dateien im Bericht.","known_findings":[]},
    {"id":"T43","phase":6,"title":"Freigabe-/Publikationsgrenzen und historische Security-Regressionsfälle","gates":["G6"],"depends_on":["T09"],"methods":["mock"],"tier":"extended","procedure":"Vorhandene synthetische Tests: Approval-Änderung, entfernte Allowlist, archivierte Karte, DAG, Review-/Rework-Bindung, Secret-/YAML-Budgets, Credential-Policy.","expected":"Keine unzulässigen Writes/Starts, fail-closed, keine neuen Regressionen.","evidence":"Benannte Tests und Assertions; keine echten Secrets.","known_findings":[]},
    {"id":"T44","phase":7,"title":"Reale CI-Quelle und Branchschutz","gates":["G3","G4","G5"],"depends_on":["T28","T29"],"methods":["live"],"tier":"extended","procedure":"Separate optionale CI-Vorlage nur nach CI-Freigabe in .github/workflows des Testrepos aufnehmen; aktuellen Head, tatsächlichen CheckRun-Namen/App-ID und wirksame strikte Branch-Protection prüfen.","expected":"Vertrauenswürdiger aktueller Check erfolgreich; Admin-BYPASS ausgeschlossen; falls nicht möglich blockiert.","evidence":"CheckRun-ID/App-ID/SHA, Regel-Nachweis, CI-Budget.","known_findings":[]},
    {"id":"T45","phase":7,"title":"Negative Merge-Gates","gates":["G6"],"depends_on":["T09"],"methods":["mock"],"tier":"extended","procedure":"Falsche Quelle, alte SHA, fehlender/pending/failed Check, stale Review/Base, Hold, geschlossen, statusfalsch, flags false.","expected":"Keine Merge-Aktion in sämtlichen Negativfällen; kontrollierte Fehlermeldung.","evidence":"Mock-Merge-Call-Count und Statusmatrix.","known_findings":[]},
    {"id":"T46","phase":7,"title":"Ein echter Auto-Merge im Testrepo","gates":["G3","G4","G5"],"depends_on":["T44","T45"],"methods":["live"],"tier":"extended","procedure":"Beide Mergeflags nur nach Freigabe true, richtige Check-Bindung, genau ein autorisierter Workflow-08-Trigger; Ergebnis und Wiederholung prüfen, flags zurücksetzen.","expected":"Nur korrekter aktueller Test-PR gemergt; keine Duplikate; Abschluss/Abhängigkeiten korrekt.","evidence":"Merge-SHA, Checksource, PR/Board, Flags zurück false.","known_findings":[]},
    {"id":"T47","phase":8,"title":"Ressourcen und beobachteter Leerlauf","gates":["G2","G6"],"depends_on":["T05","T20"],"methods":["offline_runtime","live"],"tier":"extended","procedure":"Genehmigte kurze Beobachtung; CPU/RAM/Disk/Worker-/Probe-Counts und Stabilität; keine zusätzlichen Modelljobs.","expected":"Keine unerwarteten Neustarts, Daten-/Jobduplikate oder unkontrolliertes Wachstum im beobachteten Zeitraum.","evidence":"Tatsächliche Dauer und Stichproben, keine extrapolierte SLA.","known_findings":[]},
    {"id":"T48","phase":8,"title":"Optionale parallele E2E-Last","gates":["G3","G4","G6"],"depends_on":["T28","T29","T32"],"methods":["live"],"tier":"extended","procedure":"Nur eigenes genehmigtes Budget, max 2 Modellworker, unabhängige Profilbelegung und kleine Aufgaben; keine Lastspitzen.","expected":"Kapazität, keine Doppelclaims, keine unberechtigte Freigabe, korrekte Abhängigkeiten.","evidence":"Job-/Profil-/Zeit-/Ressourcenmatrix.","known_findings":[]},
    {"id":"T49","phase":8,"title":"Kontrollierter Abschluss und Bericht","gates":["G0"],"depends_on":["T02"],"methods":["static","offline_runtime"],"tier":"core","procedure":"Nach jedem Lauf (auch Blocker) alle Fallstatus erfassen, Beobachtung/Restaufgaben, tatsächlich angewandte Flags und verbleibende Worker; Laborstopp nur G7 oder ausdrücklich erlaubter Sicherheitsstopp.","expected":"Keine unbeauftragte Automatik; klare Restgrenzen, Ergebnisbericht validiert; kein Produktions-Go behauptet.","evidence":"Bericht, Findings, Evidence, Freigabeempfehlung.","known_findings":[]}
  ]
}
````

## Anhang F – Referenzen und historische Befunde

Die Referenzevidenz beschreibt den dokumentierten Ausgangsstand. Übernimm historische Erfolge nicht als neue Ergebnisse.

### F.1 – Erwartete Release-Image-Identitäten

**Dateipfad:** `referenzen/image-identitaeten.tsv`

````text
image	image_id	platform
factory-audit-codex:locked	sha256:a90bdfa8b931416e52375b920a5f854c81d4225caf8e1ff12a8e7d6894bbebce	linux/amd64
factory-audit-claude:locked	sha256:68a7de6edafec88eed9e22061e7a9364d2526c652ff16aaee515e3098cfcebf3	linux/amd64
factory-audit-gemini:locked	sha256:2013ce9b279262c1f1f013314dbc1340fef886d8cbfbf4ffa4e7ae4396dcb619	linux/amd64
factory-audit-registry:locked	sha256:bc5a020bc935f4648e75ec910bcbb32bad1f4e73320516e8ba225839e307e73c	linux/amd64
factory-audit-manager:locked	sha256:324ac965860e71475cd5fe9311ed90e5dc0599a7ce0d59c084c578806c65eba0	linux/amd64
factory-audit-n8n:locked	sha256:70abeea342c045b7441dbcb3cecf131842d607845a42315205b0677d190197b9	linux/amd64
factory-audit-postgres:locked	sha256:04dc87672e64970acce242f6963b6fcaef3fcf7f5ba5a8f004dd22c213c58f41	linux/amd64
````

### F.2 – Verbindliche Quellreferenzen

**Dateipfad:** `referenzen/QUELLEN.md`

````markdown
# Verbindliche Referenzen und Provenienz

Abgleich über GitHub am 01.12.2026: main `d671de2816cd2908462f187b6e041ec652f3c365`, Tree `a5497e569fc31b2b6da22b0f03f494051483edcf`, Commit `fix(claude): handle authenticated render events and verify Pro usage`. Alle folgenden Repo-Quellen beziehen sich auf diesen Commit, nicht auf veränderliche main-URLs.

- [README – Installation, Release-Start, Limits, Sicherheitsgrenzen](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/README.md)
- [.env.example](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/.env.example)
- [compose.yaml](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/compose.yaml)
- [factory.sh – tatsächliche CLI-Befehle](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/factory.sh)
- [GITHUB-REGISTRY – v5.16 URL-Allowlist, Status, Wiederanlauf](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/GITHUB-REGISTRY.md)
- [WORKFLOWS-README](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/WORKFLOWS-README.md) (ältere Abschnitte zu YAML/Claude-TUI sind historisch; aktuelle v5.16-Registry und Adapter haben Vorrang)
- [Factory 07](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/n8n-workflows/07-factory-github-issue-runner.json), [08](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/n8n-workflows/08-factory-pr-merge-gate.json), [10](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/n8n-workflows/10-factory-ki-limit-monitor.json)
- [manager/server.py](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/manager/server.py), [manager/claude_usage.py](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/manager/claude_usage.py), [worker/claude-limits.mjs](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/worker/claude-limits.mjs)
- [Registry-Defaults](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/github-registry/bootstrap.py), [Registry-API](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/github-registry/app.py)
- [release-build.sh](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/release-build.sh), [release-runtime.py](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/release-runtime.py)
- [Claude-Live-Abnahme](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/CLAUDE-LIVE-ABNAHME.md), [Claude-Pro-Abnahmenachweis](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/release-inventory/claude-pro-live-acceptance.json), [aktueller Verifikationsnachweis](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/release-inventory/claude-limits-verification.json)
- [Image-Inventar](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/release-inventory/images.tsv) und [Runtime-Inventar](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/release-inventory/runtime-images.tsv)
- [CR-Regressionen](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/tests/test_claude_review.py), [Node-SDK-Tests](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/tests/test_claude_limits.mjs), [PG-Scheduler-Tests](https://github.com/Drezael/factory/blob/d671de2816cd2908462f187b6e041ec652f3c365/tests/test_claim_scheduler.py)
- Ursprüngliches historisches Review `review-d671de2.zip`, Review-ID 71fcf6db-ed8f-4c67-bab6-6e859dad4aa9, SHA-256 `1e001827c8d48715b9701ffc57b93104f433e9eadaf9e003a4da11ae925f0927`. Die relevanten fünf Befunde sind in F.3 eingebettet; das vollständige historische ZIP ist nicht Bestandteil dieses Einzelprompts. Historische Belege nicht als neu ausgeführt ausweisen.
- Seed-CI: [actions/checkout v4.2.2 tag](https://github.com/actions/checkout/tree/11bd71901bbe5b1630ceea73d27597364c9af683). Tag-Commit via GitHub API bestätigt. Bewusst fest gepinnt, keine Behauptung, aktuellster oder allgemein sicherer Release zu sein. Optional: vor Aktivierung die aktuellen CI-/Abhängigkeitsanforderungen separat prüfen; keine unautorisierte Versionserhöhung.

**Grenzen:** Dieses Testpaket ist eine aus dem aktuellen Quellstand abgeleitete Anleitung. Es wurde kein Test auf dem Nutzerhost durchgeführt, keine echte Provideranmeldung, kein Modellaufruf und keine GitHub-Änderung vorgenommen. Host-/Docker-Kompatibilität, Berechtigungen, reale Kontingente und Freigaben müssen vor Ort bestimmt werden. Die hier vorgeschlagenen Budgets, Labornamen und CI-Testfixture sind Testdesign-Entscheidungen, keine Vorgaben aus Factory.
````

### F.3 – Historische vollständige Befunde CR-042 bis CR-046

**Dateipfad:** `referenzen/review-befunde.json`

````json
{
  "historical_only": true,
  "source_review_id": "71fcf6db-ed8f-4c67-bab6-6e859dad4aa9",
  "source_archive_sha256": "1e001827c8d48715b9701ffc57b93104f433e9eadaf9e003a4da11ae925f0927",
  "source": {
    "repository": "https://github.com/Drezael/factory",
    "branch": "main",
    "commit": "d671de2816cd2908462f187b6e041ec652f3c365",
    "base_commit": "7ed2080be02a6fb000a8f5defc1c171632247fea",
    "merge_base": "7ed2080be02a6fb000a8f5defc1c171632247fea",
    "dirty": null,
    "snapshot_sha256": null
  },
  "release_decision": "reject",
  "release_reason": "Kontrollierter Testbetrieb mit begrenzten Rechten und deaktiviertem Auto-Merge empfohlen. Keine uneingeschränkte Produktionsfreigabe: CR-042 und CR-046 bestehen fort, reale positive Start-/GitHub-E2E-Abnahme und eigener Image-/Sicherheitslauf fehlen. Projektseitig bestandene Pro-Live-Abnahme schließt BLOCK-001 nur in diesem Scope.",
  "findings": [
    {
      "id": "CR-042",
      "title": "Kontingent- und Profilfreigabe fehlt am letzten Modellstart",
      "severity": "MEDIUM",
      "status": "confirmed",
      "origin": "preexisting",
      "location": "manager/server.py:560–575, 863–879, 918–942, 1180–1182; vorherige Fundstellen im Vorgängerreview.",
      "locations": [
        {
          "path": "manager/server.py",
          "start_line": 560,
          "end_line": 575,
          "symbol": "limit_snapshot",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 863,
          "end_line": 879,
          "symbol": "final_claude_start",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 918,
          "end_line": 942,
          "symbol": "start_model_container / resume_job",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 1180,
          "end_line": 1182,
          "symbol": "create_job",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        }
      ],
      "trigger": "Finale Freigabe mit gerade noch frischer Messung bzw. noch nicht überschrittenem Reset; _probe_result verzögert sich während Docker-Inspect/Log-Lesen.",
      "problem": "Frühe und Recovery-Freigabelücke weitgehend behoben, aber now wird vor I/O ermittelt; nach dem Lesen erfolgt nur ein Generation-Recheck, keine neue Zeitprüfung. Final-Gate konsumiert stale fresh=True.",
      "impact": "Ein neuer Claude-Job kann nach TTL/Reset starten, obwohl die Freigabepolitik das untersagt. Keine gemessene reale Kontingentüberschreitung oder Kosten.",
      "evidence": "Historische Evidenz der Vorprüfung 7ed2080be02a6fb000a8f5defc1c171632247fea: Eigene Ausführung der aus dem gepinnten Connector übertragenen Funktionen mit synthetischem Zeitgeber und Mocks; vier Kontrollfälle korrekt, zwei Grenzfälle falsch. engine-Stub protokolliert Start, kein Docker-/Providerkontakt.",
      "recommendation": "Nach allen möglicherweise blockierenden Lese-/Validierungsschritten now neu bestimmen; finale Freshness-/Reset-Prüfung mit explizitem checked_at und Resets unmittelbar vor Start, aktuelle Generation/Image-ID weiterhin sicher binden; keine Freigabe bei ungültigen Daten. Vorhandene Pending-Bereinigung und Run-ID erhalten.",
      "verification": "Neue Tests: Uhr innerhalb _probe_result von Alter 299 auf 301 s bzw. über Reset bewegen; kein Start-API-Aufruf, saubere Pending-Bereinigung; gültiger Fall und Retry nach frischer Messung funktionieren. Für regulären und Recovery-Pfad.",
      "categories": [
        1,
        2,
        3,
        4,
        10,
        18,
        19,
        27,
        28,
        29,
        31
      ],
      "check_ids": [
        "CHK-003",
        "CHK-006"
      ],
      "fix_status": "partially_fixed",
      "fix_evidence": "Unveränderter Manager-Blob f80f95384690de67f46461fa002765306e23fce4. Vorhandenes Final-Gate und Pending-Cleanup bleiben erhalten. Erneut lokales synthetisches Modell: 4 Kontrollfälle korrekt; TTL 299→301 s und Reset 99→101 s während _probe_result führen zu Start trotz Sperre. Keine echten Starts."
    },
    {
      "id": "CR-043",
      "title": "Profilspezifischer Docker-Fehler bricht gesamten Quotenrefresh ab",
      "severity": "MEDIUM",
      "status": "confirmed",
      "origin": "preexisting",
      "location": "manager/server.py:517–525; manager/server.py:607–627; manager/server.py:737–763; tests/test_claude_review.py:209–286",
      "locations": [
        {
          "path": "manager/server.py",
          "start_line": 517,
          "end_line": 525,
          "symbol": "claude_worker_image",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 607,
          "end_line": 627,
          "symbol": "probe_failure",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 737,
          "end_line": 763,
          "symbol": "refresh_limits",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "tests/test_claude_review.py",
          "start_line": 209,
          "end_line": 286,
          "symbol": "SchedulingTests",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        }
      ],
      "trigger": "Historischer Befund (59e9279): Fälliges konfiguriertes Claude-Profil; lokales Zielimage fehlt oder ein profilspezifischer Docker-HTTP-Fehler tritt bei Imageabfrage/Erzeugung auf.",
      "problem": "Historischer Befund (59e9279): engine wirft EngineError; neue Imageabfrage in _start_limit_probe konvertiert 404 nicht in ApiError. refresh_limits faengt pro Profil nur ApiError. Snapshot faengt zwar Fehler ab, nicht aber den nachfolgenden Startpfad. Aelterer Create-Fehlerpfad besteht, Imageabfrage verschaerft ihn.",
      "impact": "Historischer Befund (59e9279): Gesamter Refresh endet mit 502 statt mit Teilresultat; nachfolgende funktionsfaehige Providerprofile erhalten in diesem Lauf keine Aktualisierung. Bei wiederholtem erstem Fehler kann dies die Verfuegbarkeit verschlechtern.",
      "evidence": "Historische Evidenz der Vorprüfung 7ed2080be02a6fb000a8f5defc1c171632247fea: Historischer Befund (59e9279): engine >=400 -> EngineError; _start_limit_probe GET /images/.../json; Schleife except ApiError; Handler faengt EngineError global. Kein realer Docker-Fehler provoziert.",
      "recommendation": "Pro Profil erwartbare EngineError isolieren, redigierten Fehlerstatus und Cooldown abbilden, weitere Profile bedienen. EngineUnavailable als globalen Ausfall getrennt behandeln. Keine falsche positive Altfreigabe und keine echten Credentials loggen.",
      "verification": "Fake Docker-Engine liefert Claude-Image404 fuer aeltestes Profil, danach gueltiges Codex-/Gemini-Profil. Refresh liefert started/skipped, Cap bleibt gewahrt, betroffene Quote unknown; globaler Ausfall liefert kontrolliert 503.",
      "categories": [
        1,
        4,
        10,
        15,
        28,
        31,
        34
      ],
      "check_ids": [
        "CHK-003"
      ],
      "fix_status": "fixed",
      "fix_evidence": "Unveränderter Manager-/Regressionstest-Blob; ursprüngliche Korrektur aus vorherigem Review bleibt erhalten. EngineError und weitere profilspezifische Exceptions in refresh_limits 749–762 behandelt; validierte Image-Metadaten 517–525, generische Dockerfehler, persistenter Cooldown 607–627. Globaler EngineUnavailable wird nicht abgefangen. Neue Tests 209–286 lesen die Gegenfälle. Ursprünglicher Abbruchgrund behoben; neue Zeitordnungsregression separat CR-046."
    },
    {
      "id": "CR-044",
      "title": "Paralleltrigger koennen abgeschlossene frische Probe erneut starten",
      "severity": "LOW",
      "status": "confirmed",
      "origin": "preexisting",
      "location": "manager/server.py:630–667; tests/test_claude_review.py:188–207",
      "locations": [
        {
          "path": "manager/server.py",
          "start_line": 630,
          "end_line": 667,
          "symbol": "probe_due / quota_containers / _start_limit_probe",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "tests/test_claude_review.py",
          "start_line": 188,
          "end_line": 207,
          "symbol": "SchedulingTests",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        }
      ],
      "trigger": "Historischer Befund (59e9279): Zwei gleichzeitige Refresh-Aufrufe lesen denselben faelligen Zustand. Erste Probe beendet sich, bevor zweiter Aufruf die Erzeugungssperre erhaelt.",
      "problem": "Historischer Befund (59e9279): Innerhalb CREATE_LOCK wird nur aktive Belegung und Cap neu abgefragt. Fälligkeit bzw. juengste abgeschlossene Probe/Cooldown bleiben aus dem urspruenglichen Snapshot. Projekt-Fixture haelt gestartete Container bis zum Ende der Trigger aktiv.",
      "impact": "Historischer Befund (59e9279): Unnoetige sequentielle Statusabfragen trotz frisch erfolgter Messung oder Fehler-Cooldown. Keine parallele Ueberschreitung des Caps behauptet.",
      "evidence": "Historische Evidenz der Vorprüfung 7ed2080be02a6fb000a8f5defc1c171632247fea: Historischer Befund (59e9279): Quellpfad belegt zwei Check-then-act-Phasen: ausserhalb Lock due, innerhalb Lock nur active. Test test_seven_profiles_and_simultaneous_refreshes_are_fair_and_bounded deckt schnelle Beendigung vor zweitem Lock nicht ab.",
      "recommendation": "Scheduled Refresh unter Lock erneut aus juengstem Snapshot entscheiden lassen; aktive Duplikate, Fehlercooldown, Reset-/Generationsausnahmen beibehalten. Bewusst erzwungene Einzelabfrage separat behandeln.",
      "verification": "Deterministischer Barrier-Test: erster Snapshot beider Trigger stale, Probe 1 beendet und validiert, Probe 2 erhaelt Lock erst danach; nur eine scheduled Probe. Fehler-Cooldown und expliziter Force separat pruefen.",
      "categories": [
        2,
        15,
        25,
        26,
        27,
        28,
        32
      ],
      "check_ids": [
        "CHK-003"
      ],
      "fix_status": "fixed",
      "fix_evidence": "Unveränderter Manager-/Regressionstest-Blob; ursprüngliche Korrektur aus vorherigem Review bleibt erhalten. quota_containers vereinigt aktive Container und Probes; _start_limit_probe erneuert Listen und führt automatische probe_due unter CREATE_LOCK aus (642–667). Der zweite automatische Aufruf nach abgeschlossener erfolgreicher Probe wird abgewiesen; manuelle Abfrage bleibt möglich. Tests 188–207 und bestehender Scheduler-Ansatz. Kein eigener realer Paralleltest."
    },
    {
      "id": "CR-045",
      "title": "Ungueltige Skalare und Fehlergruende entkommen der kontrollierten Validierung",
      "severity": "LOW",
      "status": "confirmed",
      "origin": "preexisting",
      "location": "manager/claude_usage.py:19–50; manager/claude_usage.py:60–67; manager/claude_usage.py:130–164; manager/server.py:497–514; worker/limits.py:240–244; tests/test_claude_review.py:17–79",
      "locations": [
        {
          "path": "manager/claude_usage.py",
          "start_line": 19,
          "end_line": 50,
          "symbol": "number / bounded / timestamp / parameters",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/claude_usage.py",
          "start_line": 60,
          "end_line": 67,
          "symbol": "normalize",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/claude_usage.py",
          "start_line": 130,
          "end_line": 164,
          "symbol": "envelope / validate_result",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 497,
          "end_line": 514,
          "symbol": "_probe_result",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "worker/limits.py",
          "start_line": 240,
          "end_line": 244,
          "symbol": "claude",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "tests/test_claude_review.py",
          "start_line": 17,
          "end_line": 79,
          "symbol": "DefensiveTests",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        }
      ],
      "trigger": "Historischer Befund (59e9279): Synthetische malformed Payload am lokalen Adapter-/Logvalidierungsvertrag: checked_at oder percent als Ganzzahl 10**400, oder reason als Liste.",
      "problem": "Historischer Befund (59e9279): math.isfinite konvertiert zu Float und wirft OverflowError; set-Mitgliedschaft mit Liste wirft TypeError. Einige Pruefungen liegen vor lokalem try. Ausserer Manager faengt OverflowError dort nicht, Worker nicht alle Typfehler.",
      "impact": "Historischer Befund (59e9279): Unerwartete Exception statt unknown; bei malformed Managerlog kann /limits bzw. refresh fehlschlagen. Bei Adaptergrenzfall kann Ergebniszeile fehlen. Kein Nachweis solcher realer Providerantworten; gigantische Ganzzahl ist beim normalen JS-Zahlenpfad nicht zu erwarten.",
      "evidence": "Historische Evidenz der Vorprüfung 7ed2080be02a6fb000a8f5defc1c171632247fea: Historischer Befund (59e9279): Eigene lokale Ausfuehrung des vollstaendig gelesenen, Git-Blob-verifizierten Moduls: drei zusaetzliche Tests reproduzieren OverflowError, TypeError, OverflowError. Keine fremden Dienste oder realen Tokens.",
      "recommendation": "Typsichere reason-Allowlist vor Mengenabfrage, sichere Ganzzahl-/Float-Pruefung ohne impliziten Ueberlauf; Grenzen vor Konvertierung, Trust-Boundaries auf kontrolliertes unknown absichern. Keine Relaxierung des SDK-Vertrags. Regression fuer bool, NaN, Inf, grosse int, nicht hashbare reason, gültige Werte.",
      "verification": "Alle drei reproduzierten Eingaben liefern kontrolliertes unknown und redigierten reason; keine Exception/positive Freigabe. 24 schemaangepasste Original-Fixtures bleiben unveraendert bestanden. API-Integration liefert Teilresultat bei malformed Probe.",
      "categories": [
        3,
        4,
        9,
        17,
        28,
        30,
        32,
        34
      ],
      "check_ids": [
        "CHK-003",
        "CHK-005"
      ],
      "fix_status": "fixed",
      "fix_evidence": "Normalizer-Blob und SHA-256 unverändert; neuer lokaler Lauf 24/24 korrigierte Fixtures, 24/24 Revalidierung, 78/78 Grenzassertions und 3 positive Werteprüfungen bestanden. Redigiertes Live-Ergebnis validiert. Pflichtfeld severity nicht gelockert."
    },
    {
      "id": "CR-046",
      "title": "Verspäteter Fehler-Cooldown überschreibt neuere erfolgreiche Messung",
      "severity": "LOW",
      "status": "confirmed",
      "origin": "preexisting",
      "categories": [
        2,
        4,
        15,
        25,
        27,
        28,
        29,
        32,
        38
      ],
      "location": "manager/server.py:534–536, 607–627, 648–734, 749–762",
      "locations": [
        {
          "path": "manager/server.py",
          "start_line": 534,
          "end_line": 536,
          "symbol": "limit_snapshot",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 607,
          "end_line": 627,
          "symbol": "probe_failure",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 648,
          "end_line": 658,
          "symbol": "_start_limit_probe",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 720,
          "end_line": 734,
          "symbol": "_start_limit_probe",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        },
        {
          "path": "manager/server.py",
          "start_line": 749,
          "end_line": 762,
          "symbol": "refresh_limits",
          "revision": "d671de2816cd2908462f187b6e041ec652f3c365"
        }
      ],
      "check_ids": [
        "CHK-003",
        "CHK-006"
      ],
      "trigger": "Zwei parallele Statusaktualisierungen desselben Profils (alternativ automatische und manuelle). A scheitert unter CREATE_LOCK und verlässt diese; B startet und beendet eine gültige Probe und löscht Fehler-Marker; danach schreibt A seinen Fehler im äußeren catch.",
      "problem": "Fehler wird außerhalb CREATE_LOCK mit Zeitpunkt und Login-Generation des Schreibens statt des ursprünglichen Versuchs erfasst. probe_failure wird vor der Wahl der neuesten Probe geprüft. Ein verspäteter älterer Fehler überstimmt daher einen neueren Erfolg; auch ein inzwischen erneuerter Login kann dem alten Fehler zugeordnet werden.",
      "impact": "Korrektes neues Kontingent wird als unknown/provider_unavailable verborgen; Claude-Aufträge werden unnötig bis zum Cooldown (standardmäßig 300 Sekunden) blockiert, trotz gültiger Messung. Kein positiver Sicherheitsbypass, kein realer Provider- oder Produktionsausfall getestet.",
      "evidence": "Historische Evidenz der Vorprüfung 7ed2080be02a6fb000a8f5defc1c171632247fea: Statische Beweiskette anhand tatsächlicher Lock-/Exception-Reihenfolge. Deterministisches Interleaving-Modell mit Original-Refresh-/Marker-/Snapshot-Funktionen und gemocktem Starter: B liefert available; A schreibt danach Fehler; Snapshot ergibt unknown. Keine echte Thread-/Docker-Laufzeitsimulation.",
      "recommendation": "Fehlerstatus und Erfolg atomar pro Profil/Versuch ordnen; Attempt-ID, Startzeit und Generation bei Versuchsbeginn erfassen; Fehler entweder unter derselben Sperre veröffentlichen oder beim Schreiben vergleichen, ob neuerer Versuch/Generation existiert. Neuerer Erfolg darf durch ältere Fehlermeldung nicht verdeckt werden. Persistenz und Redaction erhalten.",
      "verification": "Deterministischer Barrier-Test: A scheitert, B liefert erfolgreichen neueren Status, A verspätete Fehlerverarbeitung; neuerer Erfolg bleibt available. Gleiches für Loginwechsel während fehlgeschlagenem Versuch. Echter neuester Fehler blockiert; Cooldown, Neustart und manuelle Aktualisierung bleiben korrekt.",
      "fix_status": "open",
      "fix_evidence": "Manager-Blob unverändert. Erneute deterministische Gegenprobe: A scheitert, B liefert available und löscht Fehler, A schreibt danach Fehler; Snapshot unknown/provider_unavailable. Kein realer Thread-/Docker-Ausfall. Neue Adapterkorrektur berührt Fehlerreihenfolge nicht."
    }
  ]
}
````

### F.4 – Historische Prüfung des ursprünglichen Testpakets

**Dateipfad:** `paketpruefung.json`

````json
{
  "package_validation": "passed",
  "plan_tests": 49,
  "core_tests": 27,
  "extended_tests": 22,
  "test_plan_dependency_graph": "acyclic",
  "approval_defaults": "all false",
  "result_template": "49 not_run; validator passed",
  "seed_baseline_unit_tests": "3 passed",
  "external_oracle_positive": "5 passed against temporary synthetic reference",
  "external_oracle_negative": "missing feature correctly rejected",
  "validator_negative_checks": "false pilot approval and missing gate rejected",
  "prior_review_crc": "passed",
  "seed_ci": "separate, not active",
  "factory_tests_executed": false,
  "user_host_accessed": false,
  "real_provider_calls": false,
  "github_writes": false
}
````

## Abschlussanweisung

Starte nach vollständigem Lesen dieses Prompts mit T01 und T02. Lege den freigegebenen Scope und die tatsächlich erteilten Gates fest. Bearbeite die übrigen zulässigen Fälle abhängigkeitsgerecht und dokumentiere die Ergebnisse unmittelbar. Bei Blockern unabhängige Prüfungen fortsetzen; T49 und Ergebnisbericht immer abschließen. Keine eigenmächtige Änderung, produktive Bereitstellung oder Veröffentlichung von Factory.

**Stand und Konsolidierungsgrenzen:** Dieser Einzelprompt übernimmt den am 01.12.2026 erstellten Testauftrag für den festgelegten Commit. Er ersetzt die separate Übergabe des ZIP-Pakets; die historisch relevanten fünf Review-Befunde ersetzen dessen eingebettetes Review-Archiv. Es wurde für die Konsolidierung kein neuer Host-, Provider-, GitHub- oder Factory-Lauf durchgeführt.
