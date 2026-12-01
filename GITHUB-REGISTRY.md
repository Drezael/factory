# Factory v5.16 – Private GitHub-Registry als URL-Dateiliste

## Verschlüsselte Zugangsdaten und gemeinsame Provider-Logins

Die URL-Einträge bleiben unverändert gültig. Optional enthält eine `.repo`-Datei
jetzt ein SOPS-verschlüsseltes JSON-Dokument der Version 2 mit Repository-URL,
verschlüsseltem `clone_token` und age-Metadaten. Das ist keine Rückkehr zur
früheren YAML-Registry. Klartext-Tokens werden abgewiesen.
Einrichtung und Bedienung stehen in [REGISTRY-CREDENTIALS.md](REGISTRY-CREDENTIALS.md).

n8n ruft weiterhin den Registry-Steuerungsdienst für Bootstrap, Board-Einrichtung
und Scan auf. Dieser verwendet den Classic-Token. Die Board-Erstellung benötigt
keinen KI-Worker. Fine-grained Tokens werden erst im Manager für den jeweiligen
Checkout entschlüsselt; Modellcontainer erhalten weder GitHub-Token noch age-Key.

Neue Installationen verwenden ein Loginprofil `default` je Provider für sämtliche
Rollen. Vorhandene explizite Profilzuordnungen bleiben beim Upgrade erhalten.
Für eine bestehende Installation die gewünschten `FACTORY_*_PROFILE_*`-Werte
auf `default` setzen und den Manager kontrolliert neu konfigurieren. Die frühere
Sperre gegen identische Developer-/Reviewer-Profile entfällt; getrennte Worker,
Aufgabenprompts und die Sperre gegen parallele Profilnutzung bleiben erhalten.

## Upgrade der GitHub-Pipeline

Die Registry legt die neuen Tabellen und Felder beim Start an. Bereits
freigegebene Plan-Kinder ohne Herkunftsnachweis brauchen eine erneute Planung
über das ursprüngliche Issue, bevor die automatisierte Ausführung starten kann.
Ein Worker, dessen Checkout vor dem Upgrade nicht festgehalten wurde, muss
vor einer Veröffentlichung erneut laufen.

Nur die aktive Planrevision gibt neue Arbeit frei. Überholte Karten und ihre
GitHub-Historie bleiben sichtbar. Bei der ersten Migration verwendet die
Registry die jüngste abgeschlossene Planer-ID als Herkunftsnachweis.
Falls eine ältere Planung weitergeführt werden soll, das ursprüngliche Issue
erneut planen.

Ein frischer Lauf über **Bereit** kann nach einem geschlossenen PR oder einer
liegengebliebenen Factory-Branch einen eigenen Branch und PR erstellen.
Bei einem noch offenen PR mit geändertem Zielbranch blockiert die Factory
die Freigabe. Den genehmigten Basisbranch wiederherstellen, um ein neues Review
auszulösen. Bei einer beabsichtigten Zieländerung den alten PR schließen, die
Registry-Konfiguration aktualisieren und einen frischen Lauf freigeben.

Die Freigabe bindet den geprüften Head und die Git-Merge-Basis. Änderungen
daran erfordern eine neue Freigabe. Geschlossene Issues, konfigurierte
Hold-Labels und Karten außerhalb von **Review** blockieren einen neuen Merge.
Bereits bestätigte Merges werden weiterhin abgeschlossen.

Eine seit dem Worker-Start geänderte Kanban-Freigabe stoppt den automatischen
Abschluss. Der Worker-Workspace bleibt zur Sicherung bis zum Ablauf der
Quarantänefrist verfügbar. Für eine Fortsetzung ist eine erneute Freigabe
erforderlich.

Die Erstveröffentlichung erhält ausführbare Git-Dateimodi. Änderungen an
ausführbaren Dateien oder an deren Modus in einem bestehenden PR erfordern
einen manuellen Commit. Der atomare GraphQL-Rework-Pfad kann diese Modi
nicht zuverlässig setzen.

Fehlende oder archivierte Kanban-Karten beenden das betroffene Queue-Event.
Andere Events bleiben ausführbar. Vorübergehende API-Fehler werden pro Event
mit Backoff erneut geprüft. Das Event-Feld `claim_error` zeigt den Fehler oder
den Grund für die Beendigung. Nach dem Claim ist ein fehlendes Issue oder
eine fehlende Kanban-Karte ein terminaler Dispatch-Fehler. Der Run-Status
zeigt bei vorübergehenden Fehlern die letzte Ursache und den nächsten
Versuch. Die Wartezeit wächst auf bis zu einer Stunde. Wenn noch kein
Worker-Auftrag gespeichert wurde, endet der Run nach acht Fehlern.
Ein möglicherweise bereits gestarteter Auftrag bleibt für den Wiederanlauf
erhalten.

Nach einem CI-Fehler speichert die Registry den geplanten Kanban-Übergang.
Ein GitHub-Fehler kann anschließend erneut versucht werden. Ändert sich
die Freigabe, der PR-Head oder die Merge-Basis, stoppt der Übergang.
Bei einem bereits vor dem Upgrade steckengebliebenen CI-Fehler ist eine
erneute Freigabe über **Bereit** erforderlich.

Eine Featuregruppe wird erst abgeschlossen, wenn ihre vollständige
gespeicherte Aufgabenliste mit den nativen Links übereinstimmt und jede
Aufgabe auf genau einer sichtbaren Karte als **Erledigt** geführt wird.
Ältere Planrevisionen ohne gespeicherte Aufgabenliste müssen neu geplant
oder nach manueller Prüfung abgeschlossen werden. Das Registry-Log meldet
fehlende, archivierte oder widersprüchliche Zuordnungen.

Die Registry prüft das Planungs-Issue und die gleichrevidierten
Abhängigkeitskarten beim Claim, unmittelbar vor dem Worker-Auftrag und
vor der Veröffentlichung. Das gilt auch für automatische Nacharbeit und
für einen noch nicht begonnenen Auftrag im Wiederanlauf. Fehlen
Voraussetzungen nach dem Claim, wartet derselbe Run mit seinem reservierten
Event zwei Minuten bis zum nächsten Versuch. Der Wartestatus verbraucht
keinen technischen Startversuch. Ändert sich die Kanban-Freigabe während
der Wartezeit, braucht der Task eine neue Freigabe.

Der Dispatcher reserviert abwechselnd einen Claim für technische Recovery,
neue Queue-Ereignisse und fällige Abhängigkeitswartefälle. Jede Gruppe kommt
spätestens bei jedem dritten Claim-Aufruf zuerst an die Reihe. Ist in einer
Gruppe kein Auftrag ausführbar, kann der Aufruf Arbeit aus einer anderen
Gruppe übernehmen. Der Runner beendet den einzelnen Durchlauf bei
`blocked` regulär und zeigt den Grund und den frühesten neuen Versuch an.

Die Scheduler-Integrationstests verwenden `FACTORY_TEST_PG_DSN` für
einen isolierten PostgreSQL-Server. Sie erzeugen dort eine eigene
temporäre Datenbank und verwenden lokale Test-Fixtures für GitHub und
Worker-Aufträge.

Bei der Migration nimmt die Registry nur den neuesten, noch nicht
abgesendeten Run wieder auf, wenn der frühere technische Zähler
nachweislich an einer unerfüllten Planvoraussetzung erschöpft wurde.
Die Live-Freigabe und der aktuelle Plan werden vor jedem Start geprüft.

## Grundregel

**Nur das private Registry-Repository musst du selbst anlegen.** Danach reichen
GitHub-Repository-URL-Dateien als ausdrueckliche Allowlist. Es findet **keine
Suche nach weiteren Repositories** statt. Kein KI-Worker ist fuer Bootstrap,
Board-Anlage oder GitHub-Scanning noetig: n8n ruft den internen GitHub-Adapter auf.

```
factory-registry (private)
├── README.md                     # automatisch von n8n erzeugt
└── repos/
    ├── .gitkeep                  # automatisch von n8n erzeugt
    ├── backend.repo              # manuell angelegt, eine URL je Datei
    └── website.repo              # manuell angelegt, eine URL je Datei
```

Inhalt von `repos/backend.repo`:

```text
https://github.com/organisation/backend
```

Für die URL-Variante ist nicht mehr erforderlich: keine YAML-Felder, kein `enabled`
und keine Token-Angabe. Optional kann dieselbe `.repo`-Datei stattdessen das
verschlüsselte JSON-v2-Dokument enthalten (siehe REGISTRY-CREDENTIALS.md).
Die Factory ermittelt die Basisinformationen (Owner, Branch, Project-Owner)
aus der GitHub-API und verwendet zentrale Standardregeln:
- Eigenes Projects-v2-Board je Repository, alle Statuskategorien inklusive
  Entwicklung, Bug, Feature, Planung, Bereit, In Arbeit, Rueckfrage, Review,
  Erledigt und Fehler
- Die drei Issue-Formulare (Entwicklung > Bug > Feature)
- Pflicht-Planung vor allen Entwicklungs-/Bug-/Feature-Auftraegen
- Einmalige Worker-Container fuer Planung, Entwicklung und Review
- Rueckfragen nur im urspruenglichen Issue; neuer Worker erst nach manuellem
  Statuswechsel von `Rueckfrage` auf `Bereit`
- Modell-Logins und Quota-Gate wie bisher; AutoRun und AutoMerge bleiben in
  `.env` zunaechst **ausgeschaltet**

Die nicht vom User gelieferten Einstellungen stammen aus den versionierten
Factory-Defaults (`github-registry/bootstrap.py`), nicht aus weiteren Dateien
im Registry-Repository. Historische `*.yaml`-Repositoryeintraege werden von
v5.16 **nicht mehr eingelesen**. Bestehende YAML-Konfigurationen muessen bei
Bedarf in URL-Dateien umgewandelt werden.

## Einrichten

1. Ein **leeres, privates** GitHub-Repository, z. B.
   `organisation/factory-registry`, anlegen. Keine README erforderlich.
2. GitHub-Token in der lokalen `.env` hinterlegen. Er braucht `Contents: write`
   im Registry-Repository (erste README und Platzhalterdatei) und geeignete
   Issues-/Projects-/Content-/PR-Rechte fuer die ueberwachten Repos.
3. In `.env`:

   ```ini
   FACTORY_GITHUB_REGISTRY_REPO=organisation/factory-registry
   FACTORY_GITHUB_REGISTRY_REF=auto
   FACTORY_GITHUB_REGISTRY_DIR=repos
   FACTORY_GITHUB_REGISTRY_TOKEN=github_pat_...
   FACTORY_GITHUB_AUTO_PUBLISH=true
   FACTORY_GITHUB_AUTORUN_ENABLED=false
   FACTORY_GITHUB_AUTOMERGE_ENABLED=false
   ```

4. `sudo ./factory.sh start` ausfuehren. Workflow 04 initialisiert zuerst die
   leere Registry und scannt dann alle vorhandenen `.repo`-Dateien. Manuell:
   `sudo ./factory.sh github-bootstrap`, `github-boards-ensure`, `github-scan`.
5. Ein Repo durch eine Datei `repos/<name>.repo` mit genau einer
   `https://github.com/OWNER/REPO`-URL oder einem verschlüsselten JSON-v2-Eintrag aufnehmen und committen.

## Entfernen / Deaktivieren

Datei `repos/<name>.repo` loeschen und committen. Beim naechsten erfolgreichen
n8n-Scan (normalerweise ca. zwei Minuten) wird das Repo aus der Allowlist
entfernt. Der Adapter setzt ausstehende, **noch nicht gestartete** technische
Ereignisse dieses Repos auf erledigt. Der Job-Dispatcher liest die Allowlist
vor jeder neuen Beanspruchung; ein entferntes Repo kann nicht mehr neu
beansprucht werden. Bereits laufende Agent-Container werden nicht erzwungen
abgebrochen. Die GitHub-Daten (Board, Issues, PRs, Branches) bleiben erhalten.

**Wieder aufnehmen:** Neue `.repo`-Datei mit derselben URL anlegen. Beim
naechsten Scan wird das Repository wieder registriert.

## Fehlerverhalten und Sicherheit

- Die Registry ist eine Allowlist. Ungueltige URLs, doppelte Repositories,
  URLs zu anderen Hosts sowie private Repositories ohne ausreichenden Zugriff
  fuehren zu einem **sichtbaren Scan-Fehler**. Ein fehlerhafter Scan entfernt
  keine bestehende Konfiguration.
- Keine automatische Wiederherstellung geloeschter `.repo`-Dateien, kein
  Discovery-Endpoint, keine Terraform-/GitHub-Suche nach verfuegbaren Repos.
- Der GitHub-Zugriffstoken bleibt ausschliesslich im `github-registry`-Service.
  Die KI-Worker erhalten ihn nicht.
- Der Adapter behaelt das bisherige interne Netz `factory_internal`; Internet
  erreicht GitHub nur ueber das getrennte Egress-Netz.
- Offene Pull Requests oder bereits laufende Worker muessen ggf. manuell
  beendet werden, wenn eine sofortige Unterbrechung gewuenscht ist.

## Zentrale Defaults in `.env`

Da die `.repo`-Dateien ausschliesslich URLs enthalten, stellst du das
Verhalten fuer **alle** Repositories zentral ein:

```ini
FACTORY_GITHUB_DEFAULT_PLANNER_PROVIDER=codex
FACTORY_GITHUB_DEFAULT_DEVELOPER_PROVIDER=codex
FACTORY_GITHUB_DEFAULT_REVIEWER_PROVIDER=claude
FACTORY_GITHUB_DEFAULT_TIMEOUT_SEC=900
FACTORY_GITHUB_DEFAULT_MAX_REVIEW_CYCLES=3
FACTORY_GITHUB_DEFAULT_MAX_PLAN_TASKS=40
FACTORY_GITHUB_DEFAULT_AUTO_PLAN_ON_CREATE=true
FACTORY_GITHUB_DEFAULT_AUTO_INSTALL_FORMS=true
FACTORY_GITHUB_DEFAULT_REQUIRED_CHECKS=
FACTORY_GITHUB_DEFAULT_AUTO_MERGE=false
```

Automatischen Merge nur aktivieren, wenn du zusaetzlich die Namen der
notwendigen GitHub-CI-Checks in `FACTORY_GITHUB_DEFAULT_REQUIRED_CHECKS`
(kommagetrennt) gesetzt und die Branch-Protection konfiguriert hast.
`FACTORY_GITHUB_AUTOMERGE_ENABLED=true` aktiviert erst dann den zentralen
Merge-Workflow. Ein Merge ohne erforderliche Checks bleibt gesperrt.

**Hinweis:** Ein neuer Repo-Eintrag alleine startet niemals ein Modell,
solange `FACTORY_GITHUB_AUTORUN_ENABLED=false` ist. Die URL-Allowlist
berechtigt die Factory jedoch, Boards und Issue-Vorlagen einzurichten.
