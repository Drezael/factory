# Claude-Pro-Live-Abnahme und Initialisierungskorrektur

Ausgangsstand: `7ed2080be02a6fb000a8f5defc1c171632247fea`.
CLI 2.1.332, Agent SDK 0.3.332, Usage Contract 1 bleiben unverändert.
Die bestehende produktive Factory wurde nicht verändert. Getestet wird im
separaten Compose-Projekt `factory-claude-abnahme` mit eigenen Linux-Daten- und
Loginverzeichnissen. Automatische Aufträge, Auto-Merge und automatischer
Workflow-Import sind ausgeschaltet. Der Nutzer hat das eigene Pro-Testprofil
über die bestehende offizielle Factory-Anmeldung selbst angemeldet. Zugangsdaten,
Kontenkennungen und OAuth-Codes werden nicht in diesem Bericht gespeichert.

## Beobachtung und Korrektur

Die erste kontrollierte Abfrage auf dem Ausgangsstand endete vor dem Absenden
von `/usage` mit `unknown/provider_unavailable`, `model_calls=0`; es gab keine
Prozent-/Resetwerte und keine Managerfreigabe. Eine Initialisierungsdiagnose
sendete keine Eingabe und beobachtete zuvor `system/ui_invalidate` mit
`event=ui.render`. Session und UUID entsprachen dem erwarteten lokalen Ereignis.
Die CLI konnte dabei erfolgreich initialisiert werden.

Die ergänzte Regression schlug auf dem alten Adapter fehl. Die Korrektur
akzeptiert ausschließlich den exakt beobachteten Nachrichtentyp, Eventnamen,
UUID-Aufbau, dieselbe Session und die fünf vorgesehenen Schlüssel. Die Nachricht
wird verworfen und weder als Usage-Bericht noch als Startfreigabe gewertet.
Ein zusätzlicher Test bestätigt die Sperre bei fremder Session, fehlender oder
ungültiger UUID, anderen Eventnamen/Untertypen und zusätzlichen Tool-/Usage-
Feldern. Ohne echten Usage-Bericht entsteht weiterhin keine positive Freigabe.
Die bereits vorhandenen Tool-, Hook-, MCP-, Versions-, Meter- und
Null-Ledger-Prüfungen bleiben erhalten.

Eine Diagnose mit korrigiertem Adapter und echtem SDK hat die Initialisierung
bestätigt, während die Kommandofreigabe absichtlich geschlossen blieb:
`unsupported_cli_contract`, `model_calls=0`, natives usage erkannt, keine Eingabe.
Das ist ein Initialisierungsnachweis, keine erfolgreiche Kontingentabfrage.

## Tatsächlich ausgeführte Prüfungen

- Neue Regression zuerst fehlgeschlagen: 9 Node-Tests bestanden, 1 fehlgeschlagen.
- Nach Korrektur: 10 Node-Tests bestanden.
- Python-Suite: 214 Tests und 130 Subtests bestanden, 8 Datenbankfälle ohne DSN
  übersprungen. Diese unveränderten Datenbankfälle wurden bei der CR-Abnahme
  auf 7ed2080 separat geprüft; hier wird kein neuer PostgreSQL-Lauf behauptet.
- Claude-Worker-Smoke mit dem neuen Image: bestanden (lokale Versionsprüfung, keine Modellinferenz).
- Echt-SDK-Protokolltest mit simulierter CLI: bestanden mit dem unveränderten echten SDK 0.3.332, neuer synthetischer Startmeldung und 0 Modellanfragen. Ein erster Fixture-Lauf scheiterte am SDK-Argumentformat `--session-id=<uuid>`; der Parser akzeptiert nun dieses Format und die getrennte Schreibweise.
- Unabhängige Claude-Image-Builds: beide finalen Image-IDs und RootFS-Layer identisch: `sha256:68a7de6edafec88eed9e22061e7a9364d2526c652ff16aaee515e3098cfcebf3`; der Runtime-Hash des Adapters stimmt mit dem Quellcode überein.
- Release-Inventar, Lizenznachweise und Sicherheitsverifikation: neu erzeugte Claude-SPDX-/Notice-/Grype-Berichte, alle sieben Image-Identitäten/A-B-Nachweise und die reale isolierte Compose-Runtime verifiziert; keine unbehandelten priorisierten Scannerbefunde.
- Erneute kontrollierte Kontingentabfrage: erfolgreich; siehe Ergebnis und Nutzerabgleich unten.

## Nachweise und Grenzen

Die historischen Prüfungen auf 59e9279 und 7ed2080 bleiben getrennt erhalten.
Aktuelle Image-IDs, Quellhashes und Abnahmedaten stehen unter
`release-inventory/claude-limits-verification.json`. Die lokalen detaillierten
Protokolle liegen im separaten Abnahmeverzeichnis; Providerrohtexte, Credentials
und Konteninformationen werden nicht ins Repository übernommen.

## Reales Ergebnis und bestätigter Anzeigevergleich

Messzeitpunkt: 01.12.2026, 19:27:19 MEZ. Das neue Image lieferte einen gültigen
strukturierten Bericht, Contract 1, CLI 2.1.332, SDK 0.3.332, `model_calls=0`.

| Kontingent | Verbraucht | Verfügbar | Reset, Europe/Berlin |
|---|---:|---:|---|
| 5 Stunden | 0 % | 100 % | Vom Provider nicht gemeldet (`null`) |
| Allgemeines Wochenlimit | 97 % | 3 % | 03.12.2026, 22:00 MEZ |

Der Nutzer hat den Abgleich mit der offiziellen Anzeige ausdrücklich bestätigt:
Werte stimmen überein, keine zusätzlichen Modelllimits sichtbar. Es werden daher
keine weiteren Modellfenster erfunden; deren Verarbeitung ist synthetisch geprüft.

Bei 5 % Mindestreserve ergibt sich korrekt `exhausted/reserve_threshold`,
`available=false`, `fresh=true`. Ein anschließend bei bestätigter Sperre
angefragter Modellauftrag wurde mit HTTP 429 abgewiesen; keine Modellcontainer
wurden angelegt. Es wurde keine Modellinferenz ausgeführt.

Read-only-Root, ausschließlich temporärer Read-only-Loginseed und fehlende
GitHub-/API-Key-Tokens im Statuscontainer wurden geprüft. Login-Generation sowie
Inode/Größe/Änderungszeit der persistenten Credential-Datei blieben unverändert;
Credential-Inhalte oder Hashes werden hierfür nicht aufgezeichnet. Das erfolgreiche
native Auth-Checking und die reale Kontingentantwort bestätigen die Anmeldung.
Eine erzwungene OAuth-Erneuerung wurde nicht durchgeführt; eine Erneuerung oder
Rückschreibung persistenter Zugangsdaten wird nicht behauptet.

**BLOCK-001 ist für dieses ausdrücklich autorisierte Claude-Pro-Testprofil auf
linux/amd64 geschlossen.** Max-Abonnements, andere Konten/Organisationen, ARM64
und abweichende zukünftige CLI-/SDK-Versionen werden dadurch nicht als real
getestet ausgewiesen. Der Featurestand ist in dieser Konfiguration abgenommen;
daraus folgt keine Behauptung vollständiger Schwachstellenfreiheit.

Maschinenlesbarer realer Nachweis:
`release-inventory/claude-pro-live-acceptance.json`. Das Vorgängerprotokoll der
gescheiterten ersten Abfrage bleibt im isolierten Abnahmeverzeichnis erhalten.
Ein gültiger Messwert reserviert keine zukünftige Kapazität. Keine produktive
Bereitstellung, Veröffentlichung, Zusammenführung oder Push wurde vorgenommen.
