# Nachbesserung des Code-Reviews vom 01.12.2026

Stand: 02.12.2026. Die sieben bestätigten Befunde sind korrigiert und durch
Regressionen geprüft; die optionale Verbesserung CR-052 ist ebenfalls umgesetzt.
Eine produktive Freigabe erfolgt nicht. Reale End-to-End-Abnahme, unabhängige
Gesamtprüfung und Bewertung der aktuellen Paket-Sicherheitstreffer bleiben offen.

## Ausgangsstand und Nachweisgrenze

Ausgangscommit: `a3b5a8972adb910176c90eb7c639f3884a1dce35`, Tree
`a10cbb4b9af5663d0c64fbf67ed521bf3d771e65`. Das geprüfte Archiv
`code-review-bericht-01-12-2026.zip` entspricht diesem Stand. Seine Prüfsummen,
das Review-Schema und die Befund-IDs der einzelnen Darstellungen wurden geprüft.
Review-ID: `ac874d82-0f82-4d60-bbdf-8dc09fe22d5e`.

Der unabhängige Bericht ist eine Teilprüfung: 13 Dateien vollständig, 15 teilweise,
200 nicht geprüft, eine Platzhalterdatei ausgenommen. Die folgenden Ergebnisse
ersetzen diesen historischen Bericht nicht und behaupten keine vollständige
Schwachstellenfreiheit. Der finale Quellstand ist der Commit, der diesen Bericht
und das neue [Verifikationsinventar](release-inventory/review-20261201/verification.json)
enthält. Das Inventar bindet die ausführbaren Quellen und Build-Kontexte zusätzlich
an SHA-256-Werte. Die vollständige Änderungsliste steht in
[changed-files.txt](release-inventory/review-20261201/changed-files.txt).

## Befunde und Korrekturen

| Befund | Ursache und vollständige Korrektur | Status |
|---|---|---|
| CR-042 | Vor Provider-/Docker-I/O erfasste Uhrzeit wurde für spätere Startfreigaben wiederverwendet. Zeit wird nach Ergebnis- und Generationsprüfung neu gelesen; unmittelbar vor Start werden Alter und alle Resets nochmals geprüft. Profilgeneration und Image werden an dieser Grenze erneut geprüft. Regulärer Start und Recovery verwenden dieselbe Freigabe. | Behoben |
| CR-046 | Verspätetes Speichern eines Probe-Fehlers nach Freigabe der Erzeugungssperre konnte neuere Erfolge überschreiben. Versuch und Login-Revision werden vor Vorbereitung erfasst; Fehler werden innerhalb derselben Sperre und nur für den passenden Versuch/Login gespeichert. | Behoben |
| CR-047 | Checkout-Helfer waren nach Managerabbruch keiner zuverlässigen Recovery zugeordnet. Deterministische Namen, Eigentümer-/Run-/Fingerprint-Prüfung, persistente Reservierungen vor Create und Bereinigung per Namen erfassen auch verlorene Create-Antworten. Startup, Sweeper, Dispatch-Wiederholung und Kontingentabfrage bereinigen verwaiste Helfer; partielle Workspaces und Login-Seeds werden entfernt. Aktive Vorbereitungen sind ausgenommen. Abbruch verhindert späteren Modellstart und Wiederanlauf desselben abgebrochenen Dispatches. | Behoben |
| CR-048 | Codex-/Gemini-Messungen waren nicht an tatsächliche Accountwechsel gebunden. Expliziter Login, Import und Logout setzen einen Änderungsmarker und erneuern atomar eine nicht geheime Revision. Dateiidentität und Änderungszeit erkennen auch externe Ersetzungen. Messungen und Credential-Kopien sind generationsgebunden; vor Modell-/Probe-Start wird erneut geprüft. Rollenwechsel verändern die Generation nicht. | Behoben |
| CR-049 | Synchroner Checkout bis 240 Sekunden traf auf äußere 30-Sekunden-Zeitlimits und hielt die globale Sperre. Checkout und Entschlüsselung erfolgen jetzt außerhalb dieser Sperre mit reservierter Kapazität und reserviertem Profil. Andere Profile können fortfahren. Registry-POST /jobs wartet bis 330 Sekunden, die beiden n8n-Startpfade bis 360 Sekunden. Transportzeitüberschreitungen werden datensparsam in den bestehenden kontrollierten Wiederholungsweg übersetzt. Pending-GET, Konflikte und gleiche Run-IDs bleiben eindeutig. | Behoben |
| CR-050 | Alte Hinweise verlangten getrennte Rollenlogins und beschrieben ausschließlich alte Registry-Formate. README, Registry-Dokumentation und Kommentare beschreiben jetzt einen gemeinsamen Login je Provider, frische spezialisierte Worker, sequentielle Profilnutzung und URL-/SOPS-Einträge. Historische Abschnitte sind ausdrücklich historisch. | Behoben |
| CR-051 | Registry und Manager akzeptierten unterschiedliche URL-Normalformen für authentifizierte SOPS-Dokumente. Beide prüfen jetzt dieselbe strikte HTTPS-GitHub-URL ohne Leerraum, abschließenden Slash, .git-Suffix oder abweichende Scheme-/Hostschreibweise. Owner-/Repo-Großschreibung bleibt erlaubt. Verschlüsselte Inhalte werden nicht umgeschrieben; alte einfache URL-Dateien behalten ihre Normalisierung. | Behoben |
| CR-052 | Bewegliche Branch-Referenzen konnten zwischen mehreren Registry-Leseaufrufen wechseln. Ein Vorgang löst die Referenz einmal in einen Commit auf; Verzeichnis und sämtliche Einträge werden mit diesem SHA gelesen. Bootstrap-Schreibziele bleiben Branches. | Optionale Verbesserung umgesetzt |

Die synchrone API bleibt absichtlich erhalten; CR-049 nutzt den im Review
vorgesehenen konsistenten Zeitlimitvertrag, ohne neue Queue oder Architektur.
Ein nicht gestarteter Container kann weiterhin verworfen und derselbe Dispatch
nach gültiger Messung neu vorbereitet werden. Laufende/abgeschlossene Modelle
werden nicht erneut gestartet. Ein Loginprofil wird nicht automatisch gewechselt.

## Regressionen und tatsächlich ausgeführte Prüfungen

Neue Datei `tests/test_review_20261201.py`: 17 Tests einschließlich Unterfällen.
Abgedeckt sind TTL-/Reset-Grenzen während I/O, Loginänderung während letzter
Imageprüfung, reale synthetische Auth-Dateiersetzung, Gemini-Finalfreigabe,
Rollenwechsel, Logout, veraltete positive/negative Messungen, zwei konkurrierende
Probeversuche, Fehler-Cooldown, alle relevanten Helferzustände, verlorene
Create-Antwort, fremder Dispatch, Abbruch, Profil-/Kapazitätsreservierung,
Fortschritt unabhängiger Profile, URL-Parität und unveränderliche Registry-Snapshots.

`tests/check_review_dispatch.py` prüft zusätzlich echten lokalen HTTP-Transport
mit 31 Sekunden synthetischer Checkout-Dauer. Pending-Abfrage funktioniert,
doppelter Dispatch und paralleler Worker/Probe desselben Profils werden abgewiesen,
ein anderes Providerprofil wird währenddessen verarbeitet und Wiederholung
startet das simulierte Modell genau einmal. Dieser Test benutzt keine Docker-
Engine und keinen Provider. Er ist wegen seiner Dauer ausdrücklich separat ausführbar.

| Prüfung | Tatsächliches Ergebnis |
|---|---|
| Python-Suite | 243 bestanden, 8 ohne PostgreSQL-DSN übersprungen, 174 Untertests bestanden |
| Separate PostgreSQL-Integration | 9 bestanden auf Wegwerf-PostgreSQL mit tmpfs und eigener Testdatenbank; deckt die 8 übersprungenen Datenbankfälle ab |
| Node Claude-Limit-Tests | 10 bestanden |
| Echter Agent SDK 0.3.332 mit synthetischer CLI | Bestanden, 0 Modellanfragen, 0 Modellaufrufe, private synthetische Identifikatoren entfernt |
| n8n-Sicherheitsprüfung im gepinnten Image | CommonJS/ESM und synchrone/asynchrone Zod-Größengrenzen bestanden |
| Shell | 5 Skripte bestanden; außerdem bash -n und git diff --check erfolgreich |
| Codex-Credential-Canary | Echter Client und Sandbox-Tools für 5 Leserollen gegen lokalen synthetischen Testserver erfolgreich; Credential-Pfade gesperrt |
| HTTP-Langlauf | Bestanden, 31,034 Sekunden für Startantwort; 0 echte Modellstarts, 0 Docker-Aufrufe |
| Echte Docker-Recovery | Manager mit SIGKILL beendet; Helfer created/running/exited bei Neustart entfernt, partielle Workspaces und Seeds entfernt, Dispatch-Reservierungen erhalten |
| Worker-Smokes | Codex, Claude und Gemini erfolgreich; nur Runtime-Prüfung, keine Inferenz |
| Persistenter Schlüssel nach Recovery | Bestehender öffentlicher Empfänger unverändert; synthetisches SOPS-Envelope mit aktuellem Manager verschlüsselt/entschlüsselt |
| Reproduzierbarkeit | Je 2 unabhängige Neubauten ohne Cache mit identischen Image-IDs |

Die vollständige Suite enthält weiterhin die bisherigen Manager-, Worker-,
Mehrprofil-, Parallelitäts-, Recovery-, Registry- und Pentest-Regressionen.
Bestehende Tests wurden nicht entfernt oder abgeschwächt. Fixtures tragen jetzt
Login-Generationen; ein älterer Test löst den Generationswechsel bei Create aus,
anstatt eine feste Anzahl interner Getter-Aufrufe vorauszusetzen.

Während der Implementierung schlugen zunächst veraltete Fixtures fehl, danach
ein neuer Test ohne vollständige Docker-Mock-Isolation. Diese wurden korrigiert.
Der SDK-Containertest benötigte die Ausführung unter dem SDK-Modulpfad.
Der erste Recovery-Harness konnte root-eigene Labormetadaten nicht schreiben;
der synthetische Harness wurde mit passenden lokalen Rechten wiederholt.
Die abschließenden oben genannten Prüfungen sind erfolgreich.

## Images und neue Sicherheitsnachweise

Plattform `linux/amd64`, nur im getrennten Labor gebaut und eingesetzt:

| Image | Identität beider reproduzierbarer Builds |
|---|---|
| factory-systemabnahme-manager:review-fixes | sha256:a99c124b4e859822dc5e0e682756a689eee2ca77de6ec62ad9eea2f73a0e6f27 |
| factory-systemabnahme-registry:review-fixes | sha256:7d2e36ab3eb4d7606851aa8afd462120869760229834d7dec212257ff0cf309f |

Verwendet wurde das im Repository vorgesehene BuildKit 0.34.0 mit gepinntem
Digest, SOURCE_DATE_EPOCH=1795824000, ohne Provenance und mit normalisierten
Zeitstempeln. Erste Kontrollbauten über den Standard-Docker-Exporter erzeugten
abweichende Layer; sie sind kein Reproduzierbarkeitsnachweis. Der abschließende
Nachweis stammt ausschließlich vom vorgesehenen separaten BuildKit.

Workerquellen, gemeinsame Workerdateien, SDK-Versionen und die bestehenden
Codex-/Claude-/Gemini-Images wurden nicht verändert. n8n-/PostgreSQL-Images sind
ebenfalls unverändert. Geänderte n8n-Workflows wurden im Labor über den vorhandenen
Importer übernommen. Image-IDs der verwendeten Laufzeiten stehen im Inventar.

Für beide neuen Images wurden mit Syft 1.57.2 neue SPDX-SBOMs und mit
`release-notices.py` die tatsächlich ausgelieferten Lizenz-/Attributionsdateien
erfasst. Grype 0.122.1 wurde mit Datenbankstand 01.12.2026 ausgeführt.
Komprimierte Originalberichte, Identitäten und Buildprotokolle liegen unter
[release-inventory/review-20261201](release-inventory/review-20261201).
Bestehende Paket-Locks, SOPS-/age-Lizenzdateien und historische Release-Inventare
bleiben erhalten; keine neue pauschale Ausnahme wurde eingetragen.

Der rohe Scan meldet beim Manager **7 kritische und 63 hohe**, bei der Registry
**82 hohe** Pakettreffer. Das sind Scanner-Matches, keine einzeln bestätigten
Factory-Schwachstellen. Für Go warnt der Scanner ausdrücklich vor fehlenden
Funktionssymbolen und möglicher Überschätzung bei Modulzuordnung. Eine neue
Einzelfallbewertung und gegebenenfalls Paketkorrekturen sind noch erforderlich.
Die Berichte werden weder als sauber dargestellt noch durch historische
Ausnahmen freigegeben. Diese Treffer blockieren eine produktive Freigabe.

## Offene Abnahme und Grenzen

- Der Benutzer meldet Fine-grained Test-Token und Codex/default noch nicht eingerichtet.
  Deshalb kein realer verschlüsselter GitHub-Checkout mit Nutzercredential und
  kein realer Planner-/Developer-/Reviewer-Durchlauf. Das Budget bleibt bei
  0 von maximal 3 echten Codex-Modellstarts; keine kostenpflichtige API-Nutzung.
- Keine echte Anmeldung oder OAuth-Erneuerung mit Nutzercredentials durch diese
  Nachbesserung. Frühere Claude-Live-Nachweise sind historisch separat dokumentiert.
- Kein vollständiger Host-Neustart, kein vollständiger Stack-Restore und kein
  neuer arm64-Build. Geprüft wurde gezielter Manager-Crash/Neustart im eigenen Labor.
- Der aktuelle Scan und eine unabhängige erneute Gesamtprüfung bleiben offen.
  Die sieben Codekorrekturen und die getesteten Sicherheitsgrenzen sind damit
  belegt, eine allgemeine Produktionsreife oder Schwachstellenfreiheit nicht.
- Keine produktive Bereitstellung, Veröffentlichung, Zusammenführung, GitHub
  Actions oder Merges. Automatische Auftragsausführung, Merge und Workflow-
  Veröffentlichung bleiben im Labor ausgeschaltet.

Die zuvor dokumentierten Störungen bei der ursprünglichen Laboreinrichtung
bleiben im privaten Laborbericht erhalten. Sie werden durch diese erfolgreichen
Factory-Regressionen nicht rückwirkend als fehlerfreie Einrichtung dargestellt.
