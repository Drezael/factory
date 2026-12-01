# Claude-Limit-Monitor: Implementierung und Abnahme

Stand: Umsetzung nach `factory-claude-limits-anweisung.md`, Referenz
`08d57104a12de869a95bdcf00aa9909f3211409d`. Die reale Abnahme mit einem ausdrücklich freigegebenen Pro-Testprofil auf
linux/amd64 ist bestanden; **BLOCK-001 ist für diese Konfiguration geschlossen**.
Nachweis und Grenzen stehen in `CLAUDE-LIVE-ABNAHME.md`. Es wurde keine produktive
Bereitstellung oder Veröffentlichung vorgenommen.

Die zusätzlich genannten sechs Pläne, `plan.json`, Quellensammlung und
ursprünglichen Fixtures waren im Workspace nicht vorhanden. Maßgeblich
waren die vollständige Hauptanweisung und die lokal verifizierten Typen des
exakt gepinnten SDK. Die neuen Testdaten sind ausschließlich synthetisch.

## Nachbesserung CR-042 bis CR-045

Geprüfter Ausgangscommit: `59e9279dcba226126fda466787ab67366f4beb3b`.
Alle vier Befunde waren zu Beginn noch vorhanden. Die Architektur und die
gepinnten Versionen bleiben bestehen. Der [Implementierungsbericht](CLAUDE-LIMITS-CR-042-045.md)
ordnet die neuen Tests, Images und verbleibenden Einschränkungen zu.

Die abschließende Startfreigabe liegt unmittelbar vor dem erstmaligen Dockerstart
und wird auch für vorhandene `created`-Container bei Dispatch-Recovery verwendet.
Sie prüft Profil/Rolle, Login-Generation, den aktuellen Imagevertrag und die
konkrete Image-ID sowie die reguläre Kontingentfreigabe mit Frische, Resets und
Reserve. Claude-Container werden mit der geprüften Image-ID angelegt, damit ein
zwischenzeitlich umgehängter Tag keine anderen Programmdateien auswählt.
Die explizite Monitoring-Konfiguration bleibt maßgeblich; Abschalten ist keine
empfohlene Fehlerbehebung. Laufende und beendete Container werden nicht gestartet.

Bei verweigerter Freigabe werden ungestartete Container, Workspace und temporäre
Credentials bereinigt; die vorhandene Workspace-Reservierung mit Request-Hash
bleibt für denselben Dispatch erhalten. Eine automatische Probe kann auch nach
einem Managerabbruch einen solchen ungültigen Pending-Container entfernen,
bevor sie die Profilbelegung prüft. Die nächste Dispatch-Verarbeitung bereitet
Checkout und Credentials neu vor. Abweichende Requests mit derselben Run-ID
bleiben gesperrt. Die bisherigen Retention-/Quarantänefristen gelten weiterhin;
Workspace-Kapazitätsgrenzen werden auch beim erneuten Anlegen eingehalten.

Profilspezifische Fehler führen zu `unknown` und einem Cooldown von höchstens
der konfigurierten Refreshfrist. Der Marker unter `.limit-errors` enthält nur
Zeitpunkt und nicht geheime Login-Generation, keine Providerfehlermeldung oder
Credentials. Er übersteht einen Managerneustart; bei einem lokalen Schreibfehler
bleibt ein In-Memory-Cooldown. Ein Loginwechsel entwertet den alten Fehlerstatus.
Manuelle Abfragen können Frische und Cooldown umgehen, aber keine Profil-,
Parallelitäts-, Authentifizierungs- oder Imageprüfungen. Ein Docker-Verbindungs-
ausfall bleibt ein globaler Fehler.

Innerhalb `CREATE_LOCK` werden abgeschlossene Probes und aktive Container frisch
abgefragt und anhand ihrer IDs zusammengeführt. Fälligkeit, Fehler-Cooldown,
Login-/Imagebindung und Resetgrenzen werden erneut geprüft. Damit löst ein
zweiter automatischer Aufruf nach dem schnellen Abschluss der ersten Probe
keine überflüssige Messung aus. Die bisherige Reihenfolge ältester Versuche
bleibt erhalten.

Die gemeinsame Validierung begrenzt numerische Werte vor Konvertierungen,
Zeitstempel auf den darstellbaren positiven Kalenderbereich und die Eingabe auf
16 Verschachtelungsebenen, 4096 besuchte Elemente, 512 Einträge je Container und
65536 Textzeichen einschließlich Schlüsseln. Die engeren Transport-/Metergrenzen
bleiben bestehen. Auch ignorierte Zusatzdaten dürfen diese Grenzen nicht
überschreiten; zyklische Strukturen und nicht endliche Zahlen werden verworfen.
Fehlergründe müssen Strings der festen Allowlist sein. Das SDK-Pflichtfeld
`severity` wird weiterhin verlangt; die vorhandenen synthetischen Fixtures
enthalten es bereits. Die ursprünglichen 24 externen Datensätze liegen weiterhin
nicht vor und werden deshalb nicht als erneut ausgeführt ausgewiesen.

Historischer Feature-Nachweis: `release-inventory/history/claude-limits-59e9279.json`.
Neue Nachweise stehen in `release-inventory/claude-limits-verification.json`.
Der damalige BLOCK-001-Status bleibt in diesem historischen CR-Nachweis erhalten.
Die nachfolgende erfolgreiche reale Pro-Abnahme ist separat dokumentiert.

## Initialisierung nach echtem Pro-Login

Die auf `7ed2080` gestartete reale Abnahme lieferte vor `/usage` zunächst
`unknown/provider_unavailable`, `model_calls=0`. Eine getrennte Diagnose ohne
Eingabe konnte dieselbe CLI initialisieren und beobachtete zuvor die lokale
Metadatenmeldung `system/ui_invalidate`, `event=ui.render`. Die synthetische
Regression reproduzierte die Ablehnung dieser zuvor nicht behandelten Meldung.

Die Korrektur akzeptiert ausschließlich die fünf Schlüssel `type`, `subtype`,
`event`, `session_id`, `uuid`, den exakten Eventnamen `ui.render`, dieselbe Session
und eine UUID der vorgesehenen Form. Sie übernimmt keine Nutzdaten und liefert
keinen Kontingentbeleg. Zusätzliche Felder, fremde Sessions/Events, ungültige UUIDs
und Meldungen nach dem Abschluss bleiben gesperrt. Versionshandshake, natives
Kommando, vollständige Fenster und sicherer Null-Ledger-Abschluss bleiben
unverändert erforderlich. Der echte SDK-Test mit simulierter CLI sendet die
beobachtete Startmeldung jetzt vor der Initialisierungsantwort.

Der vorherige CR-Nachweis steht unverändert und ausdrücklich historisch unter
`release-inventory/history/claude-limits-7ed2080.json`. Die neue reale Abnahme,
Imagebindung und verbleibenden Schritte werden in `CLAUDE-LIVE-ABNAHME.md`
dokumentiert. Ein funktionierender Start allein schließt BLOCK-001 nicht.

## Verhalten

Claude verwendet SDK `@anthropic-ai/claude-agent-sdk@0.3.332` und weiterhin
die unveränderte CLI `@anthropic-ai/claude-code@2.1.332`. Das SDK startet
explizit `/usr/local/bin/claude`. Der Adapter liest zuerst den offiziellen
Authstatus privat und erfordert `loggedIn=true`, `authMethod=claude.ai`.
Die Initialisierung erfolgt ohne User-Turn. Erst nach dem Versionsabgleich
und `supportedCommands()` mit nativem `usage`/`builtin=true` wird genau einmal
`/usage` freigegeben. Es gibt keine private OAuth-API, Cookie-Auswertung,
TUI-Fallback, Modellschätzung oder bezahlte Ausweichabfrage.

Die Antwort muss aus dem Hauptprozess und derselben neu erzeugten Session
stammen. Ein Report allein genügt nicht: Der Stream muss sauber mit
`result/success`, `is_error=false`, `local_command=usage`, `num_turns=0`,
leerem `modelUsage` und Null-Token-/Kostenledger enden. Bei Toolaktivität,
Widersprüchen, fehlendem Beleg oder nachfolgendem Fehler lautet das Ergebnis
`unknown`, mit `model_calls=null` bei möglicherweise erfolgter Eingabe.
`maxTurns=1` ist nur eine zusätzliche Begrenzung.

Der historische echte Offline-CLI-Lauf bestätigt den Initialisierungshandshake ohne
Prompt sowie die Null-Ledger-Struktur des lokalen Kommandos. Ohne Anmeldung
liefert er erwartungsgemäß keinen Abonnementbericht. Das beweist weder den
Live-Pro-/Max-Vertrag noch das Verhalten aller Providerpläne. Die CLI lädt
auch bei `safe-mode` vier eigene Built-ins (`agents-md`, `telemetry`,
`privacy`, `plugin-authoring`); nur deren genaue gepinnte Namen mit
`path=builtin` und passender Quelle werden akzeptiert. Andere Plugins,
MCP-Server, Tools und API-Key-Provider sind gesperrt. Verwaltete Regeln
werden nicht deaktiviert; ein Konflikt blockiert die Probe.

## Fenster und Freigabe

Das gemeinsame Python-Modul `manager/claude_usage.py` normalisiert die
Providerdaten und prüft das Containerergebnis im Manager erneut. Nur folgende
Metertypen werden verwendet:

| Providerkind | Fenster | Semantik |
|---|---|---|
| `session` | `five_hour` | 300 Minuten, ohne Scope |
| `weekly_all` | `seven_day` | 10080 Minuten, ohne Scope |
| `weekly_scoped` | `weekly_scoped` | Separate Modell-/Oberflächenzeile |

Prozentwerte müssen endliche Zahlen zwischen 0 und 100 sein; Booleans,
Strings, NaN und Infinity sind ungültig. Die Entscheidung nutzt ungerundete
Werte: Bei 5 % Reserve sperren 95 % Verbrauch, 94.999 % allein noch nicht.
Beide Standardfenster müssen genau einmal vorhanden sein. Alle tatsächlich
gemeldeten Scope-Zeilen zählen mit, auch `is_active=false`; ein erschöpftes
Scope-Fenster kann daher konservativ auch einen Auftrag für ein anderes
Modell sperren. Modellabhängiges Routing ist nicht Teil dieser Änderung.
Gruppen und Modell-/Oberflächenlabels bleiben begrenzte Anzeigeinformationen.
Unbekannte Limitarten und mehrdeutige/duplizierte Meter sperren.

Resetzeiten stammen ausschließlich aus timezone-aware ISO-8601-Daten des
Providers. Kein lokales Auffüllen nach Reset. `null` bei 0 % ist zulässig;
bei positivem Verbrauch ohne Reset bleibt die Messung unbekannt, sofern
kein explizit ausgeschöpftes Fenster vorliegt. Ein vergangener oder außerhalb
des plausiblen Fensterhorizonts liegender Reset erlaubt keinen Start.
Extra-Usage-Credits werden nicht auf Abonnementfenster addiert und kaufen
keine Freigabe. Bei bekanntem Ultra-/Team-/Enterprise-/usage-based-Plan
bleibt der Status ohne freigegebenen Planvertrag unbekannt; valide bekannte
Werte können diagnostisch angezeigt werden.

Claude blockiert **jeden** `unknown`-Zustand, auch bei globalem
`FACTORY_LIMIT_UNKNOWN_POLICY=allow`. Das ist eine bewusste Änderung gegenüber
der früheren generischen Ausnahme. Die bisherige Codex-/Gemini-Auswertung
bleibt erhalten. Stale `available`, fehlender Login, `checking` und
`exhausted` erlauben ebenfalls keinen Start. Registry und Manager behalten
ihre beiden Freigabegates; bereits laufende Aufträge werden nicht entzogen.

## Profilbindung, Scheduling und Anzeige

Ergebnisse sind an Provider, Profil, Login-Generation, Vertragsversion und
konkrete Image-ID gebunden. Neue offizielle Claude-Logins erzeugen einen
zufälligen Markerwert atomar mit Modus 0600. Vor Login/Logout wird der
Ready-Marker entwertet; fehlgeschlagene Anmeldungen bleiben nicht bereit.
Hostseitiges `flock` serialisiert gleichzeitige Loginänderungen. Ein zweiter
Busy-Check nach Entwertung sieht auch bereits erzeugte, noch nicht gestartete
Container. Der Manager prüft die Generation nach Seed-Kopie und nach Docker
Create vor dem Start. So kann eine neue Anmeldung keine alte Probe oder
Seed-Kopie freigeben. Ein wegen Belegung abgebrochener Loginwechsel erfordert
einen erneuten offiziellen Login, da der Marker bereits entwertet ist.

Bestehende leere Marker bleiben nutzbar: Descriptor-geprüfte Geräte-/Inode-
Identität und `st_mtime_ns` bilden eine nicht geheime Legacy-Generation.
Credentials werden dabei weder gehasht noch als Kontenidentität verwendet.
Es werden keine persistenten Profile automatisch überschrieben. Mehrere
Profile desselben Abos teilen dessen Kontingent; Prozentwerte werden niemals
addiert und verschiedene Profilnamen beweisen keine verschiedenen Konten.

Claude-Frische wird am verifizierten Abschlusszeitpunkt `checked_at`
gemessen, mit 2 Sekunden Uhrtoleranz an den Intervallgrenzen. Bei 299 Sekunden
ist ein Wert bei TTL 300 noch frisch, bei 300 nicht. Ein relevanter Reset
beendet die Frische früher. Neue fehlgeschlagene Versuche verdrängen alte
positive Werte. Auch Fehler haben einen begrenzten Cooldown; kein Tight Loop.

Workflow 10 prüft jede Minute fällige Profile, die Frische bleibt bei 300
Sekunden. Ältester Versuch zuerst, nie geprüfte Profile zuerst, stabile
Provider-/Profil-Reihenfolge bei Gleichstand. Ein aktiver Probe oder Worker
belegt sein Profil; das globale Parallelitätslimit bleibt intakt und wird
innerhalb des Managerlocks erneut geprüft. Ein Trigger startet nur freie
Slots. Bei 3 Slots wären theoretisch 15 Starts in 5 Minuten möglich, sofern
alle rechtzeitig enden; bei vielen/beschäftigten Profilen ist das keine
Garantie. Es gibt keine automatische Kontenrotation und keine neue Queue.

Der bestehende n8n-Code-Node zeigt zusätzlich `checked_at`, sämtliche
`windows` und das nächste bekannte zukünftige Resetdatum. Die bisherige
Codex-Eigenschaft `reset_at` bleibt kompatibel; bei Claude bezeichnet sie
das erste 5h-Fenster oder `null`. READ-/CONTROL-Credentials und Endpoints
bleiben erhalten. Neue Secrets oder Pflichtvariablen sind nicht erforderlich.

## Prozessschutz und Rollout

Node schreibt ein begrenztes privates JSON-Objekt; nur Python emittiert die
Factory-Ergebniszeile. Beide Pipes werden gleichzeitig und begrenzt gelesen,
Rohstderr wird verworfen. Grenzen: 256 KiB aggregiert, 64 KiB strukturierte
Antwort, 32 Meter, 32 KiB fertiges Ergebnis. Eine einzige Deadline umfasst
den Probe-Ablauf. Abort/Close und ein äußerer Python-Supervisor beenden die
Prozessgruppe mit TERM/KILL und warten den Prozess ab. Arbeitsverzeichnis,
Umgebung und Module sind festgelegt; keine Projekt-Mounts, GitHub-Tokens,
geerbten API-Key-Fallbacks, Nutzer-Hooks oder Profilrückschreibung.

Das neue Claude-Image trägt `factory.claude-usage-contract=1`. Alte Bilder
werden beim normalen Start neu gebaut; alte Probeergebnisse sind für Claude
nicht positiv verwendbar. Ein Neustart eines alten Containers übernimmt
keine neue Policy. Nach einem kontrollierten Imagewechsel müssen neue
Probes erzeugt werden. Die Änderung an `limits.py` ändert auch Codex-/Gemini-
Images und erfordert deren neue Inventare. Keine automatische Veröffentlichung,
kein Push und keine produktive Installation gehören zu dieser Umsetzung.

Für eine spätere autorisierte Live-Abnahme: eigenes Testprofil per
`./factory.sh auth-login claude <profil>` offiziell anmelden, Autorun und
Auto-Merge ausgeschaltet lassen, anschließend genau einen isolierten
Statuslauf freigeben und `limits-status` prüfen. Prozentwerte/Resets mit der
manuellen Anbieteranzeige vergleichen und Null-Inferenz belegen. Diese separate Freigabe und der reale Pro-Abgleich wurden inzwischen durchgeführt;
die konkreten Ergebnisse stehen im Live-Bericht. Der Monitor ist kein Ausgabencap
für bereits laufende Jobs.

Rollback: vorherige verifizierte Images und Workflow 10 wiederherstellen,
neue Probecaches verwerfen und Schutzpolitik beibehalten. Der alte Claude-
Pfad liefert meist `unknown`; niemals still auf `allow` umstellen oder
Monitoring als vermeintliche Reparatur abschalten.

Konkrete Build-, Test- und Inventarnachweise stehen nach ihrer Ausführung in
`release-inventory/claude-limits-verification.json`. Die bestehenden
Pentestnachweise werden als historische Nachweise erhalten; sie sind keine
neue Sicherheitsfreigabe dieses Features.
