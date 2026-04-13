# COTW Ultimate Save Editor

## Start

1. In [start_cotw_save_editor.bat](../start_cotw_save_editor.bat) doppelklicken.
2. Beim ersten Start werden die Node-Abhängigkeiten installiert.
3. Danach startet ein lokaler Server und öffnet den Browser automatisch.

## Funktionen

- Save-Ordner automatisch finden oder manuell auswählen
- Alle Save-Dateien im Ordner laden
- Einzelne Save-Dateien als JSON bearbeiten
- Schnellaktion für `Cash = 999.999.999`
- Schnellaktion für `Waffen/Ausrüstung = 0`
- Direktes Speichern zurück in die Originaldatei
- Automatische Backups mit Zeitstempel in `_cotw_editor_backups`

## Voraussetzungen

- Python muss verfügbar sein (`py` oder `python`)
- Node.js + npm müssen verfügbar sein

## Hinweise

- Der Editor arbeitet lokal auf deinem Rechner.
- Vor jedem Speichern wird automatisch ein Backup erzeugt.
- Nicht lesbare Dateien werden in der Dateiliste markiert.
