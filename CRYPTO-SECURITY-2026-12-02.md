# Sicherheitsnachbesserung der Kryptowerkzeuge

Stand 02.12.2026. Fortsetzung nach Commit
`4fb11797c7bdff3adfb59b4354e67cc16b4733dd` und dem
[Code-Review-Abschlussbericht](CODE-REVIEW-2026-12-01-FIXES.md).
Die sieben dort korrigierten Befunde und CR-052 bleiben behoben.

## Ergebnis

Die bisher offenen kritischen beziehungsweise mit Herstellerfix behebbaren hohen
Image-Treffer wurden korrigiert. Der unveränderte Prüfer `release-security.py`
besteht für den neuen Manager und die unveränderte Registry mit aktuellen Scans.
Es wurden keine Ausnahmen oder Accepted-Risk-Freigaben ergänzt.

| Image | Kritische Roh-Treffer | Hohe Roh-Treffer | Hohe Treffer mit Herstellerfix |
|---|---:|---:|---:|
| Neuer Manager | 0 | 4 | 0 |
| Unveränderte Registry | 0 | 82 | 0 |

Die verbliebenen hohen Roh-Treffer sind **nicht behoben oder als ungefährlich
bestätigt**. Der Manager betrifft SQLite mit fehlendem/unknown Fixstatus; die
Registry enthält 82 Paket-/Advisory-Zuordnungen mit Herstellerstatus wont-fix.
Jeder Treffer bleibt einzeln mit Paket, Version und Fixstatus in den neuen
Inventaren sichtbar. Die vorläufige Sperre wegen unbewerteter Roh-Treffer wird
hiermit präzisiert, ohne die vorhandene Releasepolitik zu ändern: Diese sperrt
jeden kritischen sowie jeden hohen Treffer mit verfügbarem Herstellerfix.
Ein bestandenes Paket-Gate ist keine allgemeine Sicherheits- oder Produktivfreigabe.

## Ursache und Korrektur

Die offiziellen SOPS-/age-Binärdateien enthielten ältere Go-Laufzeiten und
verwundbare Bibliotheksversionen. Der Manager baut jetzt dieselben Upstream-
Quellversionen als `sops 3.13.3+factory.1` und `age/age-keygen 1.3.2+factory.1`.
Die Programmquellen wurden nicht geändert; Versionskennzeichnung erfolgt beim
Linken. Abhängigkeiten wurden über vollständige go.mod/go.sum-Locks korrigiert:

- Go **1.27.4** statt 1.26.5/1.27.0;
- golang.org/x/crypto **v0.58.0**, x/net **v0.62.0**, x/text **v0.43.0**;
- google.golang.org/grpc **v1.83.2**, go-jose/v4 **v4.1.6**;
- signierte Alpine-Pakete OpenSSL **3.5.10-r0** und BusyBox **1.37.0-r32**.

Die heutige Scan-Datenbank weist zusätzliche, am 02.12. verfügbare Alpine-Fixes
aus. Diese wurden ebenfalls eingebaut. Ein erster Kontrollscan zeigte noch den
notwendigen weiteren gRPC-Patch auf 1.83.2; der endgültige Scan enthält diese
behebbaren Treffer nicht mehr.

Go-Archive für beide Build-Architekturen sowie SOPS-/age-Quellarchive sind per
SHA-256 gebunden. Go prüft die gepinnten Module einschließlich Prüfsummendatenbank;
`go mod verify` ist Teil des Builds. Statische Binaries werden mit deaktiviertem
CGO, trimpath, ohne VCS-Pfad und ohne zufällige Build-ID erzeugt. Der Compiler
und Modulcache bleiben im Build-Stage. Das Runtimeimage enthält Modul-Locks,
Quell-/Toolchain-Bindung, Go-Lizenz und Lizenzdateien der tatsächlich verlinkten
Module. Es werden keine neuen KMS-, OAuth- oder sonstigen Zugangspfade aktiviert.

Herstellerquellen und Abrufnachweise:
[Go-Downloads](https://go.dev/dl/?mode=json),
[gRPC-Advisory](https://github.com/advisories/GHSA-2v4p-qf9q-27wj),
[Alpine-Sicherheitsdaten](https://secdb.alpinelinux.org/v3.24/main.json).
Die genauen archivierten Auszüge stehen in
[upstream-evidence.json](release-inventory/crypto-security-20261202/upstream-evidence.json).

## Tatsächlich ausgeführte Verifikation

- **248 Python-Tests und 176 Untertests bestanden.** Acht Datenbankfälle ohne DSN
  übersprungen; sie wurden beim vorherigen Commit separat gegen dieselbe
  unveränderte Registry-/PostgreSQL-Implementierung erfolgreich geprüft.
- Vier neue Tests sichern Prüfsummen, Downloadgrenzen, Archive gegen Pfad-/Symlink-
  Ausbruch und korrekte Lizenzzuordnung ab. Ein zusätzlicher echter SOPS-Test
  prüft alte Envelopes mit neuen Werkzeugen und neue Envelopes mit altem SOPS.
- Upstream-Kryptotests: SOPS AES, age-Keysource, JSON-/YAML-Stores und Version;
  age sowie armor. Alle sieben ausgewählten Go-Pakete erfolgreich, ausschließlich
  isolierte Testdaten und keine echten Providercredentials.
- Zweiter unabhängiger amd64-Neubau ohne Cache liefert dieselbe Image-ID.
- Alle drei Kryptobinaries zusätzlich für **arm64** quergebaut; AArch64-ELF,
  Go-Version, Bibliotheksstände und SHA-256 geprüft. Keine Ausführung auf arm64
  und kein vollständiger arm64-Runtimeimage-Build behauptet.
- Tatsächlich laufender Labormanager: Hashes der Binaries, server.py und aller
  Build-Locks entsprechen den gebauten und getesteten Quellen/Artefakten.
  Go-Compiler ist im Runtimeimage nicht vorhanden.
- Erneute echte Docker-Recovery nach SIGKILL: created/running/exited-Checkout-
  Helfer entfernt, Workspaces und Login-Seeds bereinigt, Reservierungen erhalten.
- Vor dem Imagewechsel mit altem SOPS verschlüsselter synthetischer Eintrag wurde
  nach Wechsel und Crash mit unverändertem persistentem age-Schlüssel entschlüsselt.
- Codex-, Claude- und Gemini-Worker-Smokes mit neuem Manager erfolgreich.
- Neue SPDX-SBOM, ausgelieferte Lizenz-/Notice-Dateien und vollständige Grype-
  Berichte erfasst. Datenbankstand **02.12.2026**; Gate ohne neue Ausnahmen bestanden.

SDK-/n8n-/Shell- und PostgreSQL-Prüfungen des vorausgehenden Commits bleiben
historische Nachweise für unveränderte Dateien/Images. Sie wurden hier nicht als
neu ausgeführt ausgegeben. Kein echter Modellstart, keine produktive Bereitstellung,
kein Push, keine Veröffentlichung und kein Merge.

## Quellstand und Images

Der finale Quellstand ist der Commit mit diesem Bericht und dem
[Verifikationsmanifest](release-inventory/crypto-security-20261202/verification.json).
Quellen und Belege sind dort zusätzlich über SHA-256 gebunden.
Die [Änderungsliste](release-inventory/crypto-security-20261202/changed-files.txt)
enthält sämtliche geänderten Dateien einschließlich Nachweisen.

Neues Managerimage `factory-systemabnahme-manager:review-security`, linux/amd64:
`sha256:6b88a88d26eed8b564b9c22435016d22dba62235f3080332be080eeabd25cc62`.

Registry unverändert `factory-systemabnahme-registry:review-fixes`:
`sha256:7d2e36ab3eb4d7606851aa8afd462120869760229834d7dec212257ff0cf309f`.
Alle Provider-, n8n- und PostgreSQL-Images sind unverändert. Nur der Manager im
getrennten Labor wurde neu erstellt; seine dauerhaften Schlüssel und Profile
wurden erhalten. Automatische Auftragsausführung und Merge bleiben ausgeschaltet.

Die historischen Inventare und fehlgeschlagenen Zwischenbeobachtungen werden
nicht nachträglich überschrieben. Das neue Inventar ist ein Entwicklungsnachweis,
kein Ersatz für die freigegebenen historischen Release-Manifeste.

## Verbleibende Blocker

Der Benutzer hat erneut bestätigt: Fine-grained Test-Token und Codex/default
sind **noch nicht eingerichtet**. Der Manager bestätigt das fehlende Codex-Login.
Eine reale End-to-End-Abnahme kann deshalb nicht durchgeführt werden. Persönliche
Anmeldung und verdeckte Tokeneingabe erfordern den Benutzer; Zugangsdaten werden
nicht aus anderen Systemen übernommen oder erfunden.

Im eigenen Terminal:

```bash
python3 /home/gerald/factory-systemabnahme/repository-token-einrichten.py
bash /home/gerald/factory-systemabnahme/lab.sh auth-login codex default
```

Der vorbereitete Tokenhelfer verwendet das neue Managerimage und speichert nur
SOPS-Ciphertext im ausdrücklich vorgesehenen privaten Registry-Eintrag. Tokens
und Anmeldecodes gehören nicht in den Chat. Danach kann die autorisierte Abnahme
mit höchstens drei Codex-Modellstarts, je maximal 15 Minuten, sequentiell und ohne
automatische Wiederholungen fortgesetzt werden. Bisherige echte Modellstarts: **0**.

Eine unabhängige erneute Gesamtprüfung, vollständiger Host-Neustart und kompletter
Stack-Restore sind ebenfalls nicht durch diese Nachbesserung nachgewiesen.
Die Anwendung wird weiterhin nicht als vollständig produktionsbereit bezeichnet.
