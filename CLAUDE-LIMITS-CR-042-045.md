# Implementierungsbericht: Claude Limit Monitor CR-042 bis CR-045

Ausgangscommit: `59e9279dcba226126fda466787ab67366f4beb3b` auf `main`.
Ursprüngliche Basis: `08d57104a12de869a95bdcf00aa9909f3211409d`.
Der finale Quellstand wird durch den Commit dieses Berichts und die SHA-256-
Liste in `release-inventory/claude-limits-verification.json` identifiziert.
Die finale Commit-ID wird zusätzlich im abschließenden Ergebnis genannt.

Alle vier Befunde waren bei Arbeitsbeginn noch vorhanden. SDK `0.3.332`,
Claude Code `2.1.332`, Usage Contract `1` und die bestehende Architektur
bleiben erhalten. Die nachfolgenden Prüfungen verwenden synthetische Daten
und isolierte Umgebungen. BLOCK-001 bleibt offen; dieser Bericht erteilt
keine Produktionsfreigabe und behauptet keine vollständige Schwachstellenfreiheit.

## Befunde und Korrekturen

| Befund | Ursache | Korrektur | Status |
|---|---|---|---|
| CR-042, P1 | Frühe Claim-Prüfung wurde nach Checkout nicht wiederholt; Recovery startete `created` direkt. | Gemeinsames abschließendes Gate für Neuanlage und Recovery, Generation am Container, Pinning auf Image-ID, erneut aktuelle Messung und Imagebindung; verweigerte Pending-Container und alte Seeds bereinigen, Dispatch-Reservierung erhalten. | Behoben, Regressionen erfolgreich |
| CR-043, P1 | Image-/Auth-/Engine-Fehler außerhalb der schmalen ApiError-Behandlung brachen den Profildurchlauf ab; manche Fehler hatten noch keinen Container als Cooldown-Nachweis. | Profilweise Fehlerbehandlung, validierte Image-Metadaten, persistenter zeitlich begrenzter Fehlerstatus mit datensparsamen Gründen, Cleanup nach Create-/Startfehlern; Docker-Verbindungsfehler bleiben global. | Behoben, Regressionen erfolgreich |
| CR-044, P2 | Äußerer Snapshot und die Prüfung aktiver Probes erkannten einen inzwischen abgeschlossenen erfolgreichen Versuch nicht. | Erneute Fälligkeitsprüfung unter CREATE_LOCK mit aktuellen abgeschlossenen Probes und aktiven Modell-/Statuscontainern, Generation/Image/Reset/Cooldown, deduplizierte Kapazitätszählung. | Behoben, Regressionen erfolgreich |
| CR-045, P2 | Unbegrenzte Ganzzahlen wurden an Float-/Zeitkonvertierungen übergeben; Fehlergründe wurden vor Typprüfung gehasht. | Typ-/Bereichsprüfungen vor Konvertierungen und Allowlist-Zugriff, iterative Größen-/Tiefenbegrenzung, defensive Workergrenze und erneute Managerprüfung. | Behoben, Regressionen erfolgreich |

### Start, Pending-Container und Recovery

`final_claude_start()` prüft unmittelbar vor dem erstmaligen Start Profil/Rolle,
Loginbereitschaft und Generation sowie den gültigen Imagevertrag. Bei aktivierter
Überwachung muss die reguläre Freigabe mit `available`, aktueller Messung,
passender Image-ID, nicht überschrittenen Resets und ausreichender Reserve
vorliegen. `start_model_container()` verwendet dieses Gate auch für
`resume_job()`; laufende und beendete Container bleiben idempotent.

`discard_pending()` und `clear_pending_workspace()` entfernen verweigerte,
ungestartete Container und deren temporäre Ressourcen. Die durable Reservation
mit Request-Hash bleibt erhalten, auch wenn ein Image beim Create verschwindet.
Ein geänderter Request mit derselben Run-ID wird weiterhin abgewiesen. Beim Retry
werden Repository und Credentials neu vorbereitet; die Workspace-Kapazität wird
erneut berücksichtigt. Die bisherigen Quarantäne-/Retentionfristen gelten weiter.

`retire_pending_claude()` kann während der Probeplanung einen nach Managerabbruch
zurückgebliebenen, inzwischen ungültigen `created`-Modellcontainer bereinigen.
Dadurch blockiert er seine eigene neue Kontingentmessung nicht bis zu einem
Dispatch-Retry oder dem Ablauf seiner Retention. Gültige Pending-Container,
laufende Worker und aktive Statuscontainer belegen ihr Profil weiterhin.

### Profilfehler, Fälligkeit und Datenvalidierung

`claude_worker_image()` prüft den Imagevertrag und die Form der Metadaten.
`probe_failure()` speichert nur Zeitpunkt und nicht geheime Generation unter
`.limit-errors`; der Cooldown läuft nach der Refreshfrist aus und übersteht
einen Managerneustart. Bei lokalem Schreibfehler bleibt ein Speicher-Cooldown.
Ein Generationwechsel oder eine erfolgreiche manuelle Probe hebt den alten
Fehlerstatus auf. Fehler eines Profils stoppen keine weiteren Profile.
Docker-Fehlerkörper werden nicht mehr in Exceptions übernommen; HTTP-Antworten
und die geänderten Diagnosepfade geben keine solchen Rohtexte aus.

`probe_due()` ist sowohl vor dem Versuch als auch innerhalb `CREATE_LOCK`
maßgeblich. `quota_containers()` vereinigt die unterschiedlichen Dockerfilter
für aktive Modellcontainer und abgeschlossene Probes nach Container-ID.
Eine manuelle Einzelabfrage darf Frische/Cooldown umgehen, aber keine Auth-,
Profil-, Image-, Parallelitäts- oder Kapazitätsgrenze.

`number()`, `timestamp()`, `bounded()` und `parameters()` sichern die gemeinsame
Normalisierung und Manager-Revalidierung ab: keine Booleans als Zahlen, keine
NaN/Infinity, keine riesigen Integers oder falsch geformten Pflichtfelder.
Grenzen: 16 Ebenen, 4096 besuchte Elemente, 512 Einträge je Container und 65536
Textzeichen einschließlich Schlüsseln; die bisherigen engeren Transport-/
Metergrenzen bleiben erhalten. Ungültige Eingaben ergeben ein strukturiertes
`unknown`. Das Pflichtfeld `severity` wird weiterhin verlangt.

## Regressionen und tatsächlich ausgeführte Verifikation

Die neuen Regressionen stehen in `tests/test_claude_review.py`; bestehende Tests
wurden erhalten. Die Manager-Fake-Images weisen nun den tatsächlichen Vertrag
und eine Image-ID auf; der Bildvergleich erwartet das neue Image-ID-Pinning.

Abgedeckt sind insbesondere Ablauf und Reset während Checkout, Imagewechsel,
Loginwechsel während Vorbereitung und vor Recovery, gültige und ungültige
Pending-Recovery, Freigabe des Profils ohne Dispatch-Retry, Fortsetzung nach
neuer Messung, unveränderte Request-Identität, keine Doppelstarts laufender oder
abgeschlossener Jobs und regulärer Start mit gültiger Messung. Imageverlust
während Create erhält ebenfalls die Reservation.

Weitere Fälle: fehlendes Image, falscher Vertrag, ungültige Metadaten,
Auth-Vorbereitungsfehler, Create-/Startfehler mit Ressourcenbereinigung,
Fortsetzung bei anderen Claude-/Codex-/Gemini-Profilen, globaler Docker-Ausfall,
Cooldowndauer/Neustart/Generationwechsel, schneller Probeabschluss zwischen
zwei konkurrierenden automatischen Aufrufen, frische automatische und manuelle
Abfrage. Vorhandene Mehrprofiltests prüfen faire Verarbeitung und die globale
Parallelitätsgrenze weiter.

Die drei ursprünglichen Validierungsabstürze werden an der Vertragsgrenze und
bei Manager-Log-Revalidierung geprüft; zusätzlich Worker-Supervision, extreme
positive/negative Zahlen, NaN/Infinity, Bool/String/Listen/Dicts, fehlende
Pflichtfelder, ungültige Scopes, übergroße, tiefe und zyklische Strukturen.
Die gültigen Standard-/Scope-Fixtures behalten ihr bisheriges Ergebnis.

| Prüfung | Tatsächliches Ergebnis |
|---|---|
| Python-Suite einschließlich Manager, Worker, Mehrprofil-/Parallelitäts-, Recovery-, n8n-Workflow- und Pentestregressionen | 214 bestanden, 130 Subtests bestanden; 8 DB-Fälle zunächst ohne DSN übersprungen |
| Isolierter PostgreSQL-Lauf | 9 bestanden, einschließlich der zuvor übersprungenen 8 DB-Fälle |
| Node-SDK-Tests | 9 bestanden |
| Shell-Suiten | Alle 5 bestanden |
| Echter SDK mit synthetischer CLI | Bestanden; 0 Modellanfragen, 0 Modellaufrufe, PII entfernt |
| Echte CLI, ohne Anmeldung, Netzwerk aus | Lokales usage mit Null-Ledger; kein usage_report, kein realer Kontingentnachweis |
| Manager mit synthetischem Marker, Netzwerk aus | auth_invalid/unknown, Modellauftrag HTTP 429 trotz globalem allow; Generationwechsel/Logout entwerten Cache |
| Worker-Smokes | Codex 0.172.0, Claude 2.1.332 und Gemini 0.71.1 bestanden |
| Codex-Credential-Canary | Echter Client und Tools, alle fünf Leserollen bestanden |
| n8n-Sicherheitsregressionen | Patchprüfung, Zod-Grenzen/Transforms und GraphicsMagick SVG/PNG/identify bestanden |
| Image-Reproduzierbarkeit/Quellbindung | 7/7 unabhängige IDs und RootFS-Layer identisch; Hashes aller geänderten Runtime-Dateien passen |
| Release-Audit/Sicherheitsverifikation | 21 Rohberichte, alle IDs, A/B-Builds und Compose-Runtime verifiziert; 0 unbehandelte priorisierte Matches |

Die vollständigen Befehle und Maschinenwerte sind im JSON-Nachweis erfasst.
Build-/Scannerhinweise: Compilerwarnungen, Syft-Cacheverzeichnis ohne Schreibrecht
und Go-Fallback auf Modulgranularität wurden ausgegeben; die Scans waren erfolgreich.
Ein Triage-Aufruf verwendete anfangs dieselbe Datei als Ein- und Ausgabe; die
unveränderte geprüfte Assessmentdatei wurde wiederhergestellt und anschließend
separat gegen sämtliche aktuellen Advisory-/Versionsgruppen verifiziert.

Anfangs fehlgeschlagene Läufe wurden ausgewertet: vorhandene Fake-Images hatten
keinen Claude-Vertrag/keine ID; ein neuer Test setzte eine feste Fehlerreihenfolge
entgegen der fairen Profilpriorisierung voraus. Die Fixtures wurden an die
realen Verträge angepasst und die Testannahmen korrigiert. Keine bestehenden
Tests wurden gelöscht, deaktiviert oder zur Umgehung von Fehlern abgeschwächt.
Die abschließenden Ergebnisse stehen oben und im maschinenlesbaren Nachweis.

## Images, Sicherheits- und Release-Nachweise

| Komponente / lokaler Tag | Finale Image-ID (linux/amd64) |
|---|---|
| `factory-audit-codex:locked` | `sha256:a90bdfa8b931416e52375b920a5f854c81d4225caf8e1ff12a8e7d6894bbebce` |
| `factory-audit-claude:locked` | `sha256:3e48c87177ffa584a230c01484b7de2cf8623dffaac693b6b2cc9bf1e5bd0419` |
| `factory-audit-gemini:locked` | `sha256:2013ce9b279262c1f1f013314dbc1340fef886d8cbfbf4ffa4e7ae4396dcb619` |
| `factory-audit-registry:locked` | `sha256:bc5a020bc935f4648e75ec910bcbb32bad1f4e73320516e8ba225839e307e73c` |
| `factory-audit-manager:locked` | `sha256:324ac965860e71475cd5fe9311ed90e5dc0599a7ce0d59c084c578806c65eba0` |
| `factory-audit-n8n:locked` | `sha256:70abeea342c045b7441dbcb3cecf131842d607845a42315205b0677d190197b9` |
| `factory-audit-postgres:locked` | `sha256:04dc87672e64970acce242f6963b6fcaef3fcf7f5ba5a8f004dd22c213c58f41` |

Scanner-Datenbankstand: 2026-12-01T06:28:10Z, Grype 0.122.1 / Syft 1.57.1.
Die ungefilterten Rohberichte enthalten 73 Critical- und 755 High-Matches;
74 priorisierte Matches in zehn Advisory-/Versionsgruppen sind mit den
vorhandenen Quellfixes bzw. verworfener CVE bei erhaltener Härtung belegt.
Es gibt keine unbehandelten priorisierten Matches und keine Risiko-Ausnahmen.
88 Pakete besitzen keine SPDX-Lizenzaussage; die zugeordneten Notice-Nachweise
und drei bereits bekannte versionsspezifische n8n-Lücken bleiben sichtbar.

Alle sieben Komponenten wurden mit den vorhandenen Pins und dem festen
SOURCE_DATE_EPOCH aus Arbeitsbaum und unabhängig kopierten Quelldateien gebaut.
Der Manager erhielt nach abschließender Bereinigung der Fehlerausgabe einen
zusätzlichen unabhängigen A/B-Build. Maßgeblich sind ausschließlich die finalen
IDs mit übereinstimmenden RootFS-Layern. Die Änderung an `worker/limits.py`
betrifft alle drei Provider-Images; die gemeinsame Normalisierung betrifft
zusätzlich Manager und Claude-Image.

`images.tsv`, `reproducibility.tsv`, die sieben Identity-Dateien sowie jeweils
SPDX-, Notice- und Grype-Bericht werden den tatsächlichen Image-IDs zugeordnet.
`remediation-evidence.json` belegt die weiterhin vorhandenen Sicherheitsfixes
mit den neuen Worker-Identitäten; `audit.json` und `security-verification.json`
werden aus den tatsächlichen Rohberichten erzeugt und verifiziert.

Die ursprüngliche Featureprüfung ist als
`release-inventory/history/claude-limits-59e9279.json` ausdrücklich historisch
markiert. Der bestehende historische Pentestbericht wird nicht in eine neue
Feature-/Live-Abnahme umgedeutet. Der aktuelle Nachweis steht in
`release-inventory/claude-limits-verification.json`.

## Geänderte Dateien

Die vollständige Liste einschließlich aller nach Image-ID benannten
Release-Artefakte steht in
`release-inventory/claude-limits-changed-files.txt` (Status A/M/D gegenüber dem
Ausgangscommit). Quellcode: `manager/server.py`, `manager/claude_usage.py`,
`worker/limits.py`. Tests: `tests/test_claude_review.py`, `tests/test_manager.py`.
Dokumentation: `README.md`, `CHANGELOG.md`, `UPDATE-claude-limits.md` und dieser
Bericht. Hinzu kommen der historische Snapshot und die aktuellen Release-
Inventare/Nachweise mit ihren exakt benannten Artefakten.

## Einschränkungen und Produktionsreife

BLOCK-001 ist unverändert offen: kein gesondert autorisiertes echtes Pro-/Max-
Testprofil, keine reale Kontingentantwort, kein Vergleich mit der offiziellen
Kontingentanzeige und keine reale OAuth-Erneuerung. Die echte, nicht angemeldete
CLI und der echte SDK-Transport mit simulierter CLI sind getrennte Offline-
Nachweise; beide ersetzen diese Abnahme nicht. Die 24 ursprünglichen externen
Testdatensätze lagen nicht vor; die vorhandenen und ergänzten eigenen Fixtures
enthalten `severity`. Es wird kein erneuter 24/24-Lauf behauptet.

Ausgeführt wurde linux/amd64; ARM64 wurde nicht ausgeführt. Die bisherigen drei
versionsspezifischen n8n-Attributionslücken bleiben offengelegt. Scanner-Rohfunde
werden nicht entfernt; quelltextbelegte Fehlzuordnungen sind von tatsächlich
unbehandelten priorisierten Befunden getrennt auszuweisen. Es gibt keine Garantie
künftiger Providerkapazität und keine Behauptung vollständiger Schwachstellenfreiheit.

Keine reale Provideranmeldung, produktive Bereitstellung, Veröffentlichung,
Accountrotation, GitHub-Änderung, Zusammenführung oder Push wurde vorgenommen.
Die technischen CR-Korrekturen sind offline überprüft; die produktive Freigabe
bleibt von der erfolgreichen separaten Live-Abnahme abhängig.
