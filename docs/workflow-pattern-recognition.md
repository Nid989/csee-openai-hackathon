# Workflow Pattern Recognition (Referenz-Spezifikation)

> **Das JSON unten ist nur ein Beispiel (@nikibecky, 2026-12-12).** Es gibt keine Datenbank und keinen
> vorgegebenen Workflow: Das Pet erkennt selbst, was sich wiederholt. Zur Umsetzung siehe
> [unten](#umsetzung-im-repo).

## Kontext & Ziel (Hackathon-Demo)
Wir bauen eine Demo-Anwendung, in der ein Mitarbeiter in einer Web-App arbeitet (Excel-Tabelle + LinkedIn-/Search-Mock), während im Hintergrund sichtbar ein Screen-Recording läuft. Für eine deterministische, zuverlässige Demo wird die Pattern-Recognition nicht über echtes Video-Parsing gelöst, sondern über strukturierte UI-Events, die gegen *Workflow-Definitionen aus der Datenbank* abgeglichen werden.

## 1. Datenbank-Schema & Seeding (Workflow kommt aus der DB)
Erstelle ein passendes Datenbank-Schema/Model (z. B. Tabelle/Collection `workflows`) sowie ein Seed-Skript bzw. eine Migration, damit der Demo-Workflow beim Start deterministisch in der DB liegt und dynamisch geladen wird (nicht im Frontend-Code hardcoded).

Ein Workflow-Eintrag in der DB soll mindestens enthalten:
- `id`, `name`, `description`, `is_active`
- `baseline_pattern` (JSON): erwartete Event-Sequenz für Durchlauf 1
- `trigger_prefix` (JSON): Event-Präfix, das ab Durchlauf 2 die Erkennung auslöst
- `execution_config` (JSON): Regeln für Filter (`Status == "not contacted"`), genutzte Spalten (`Name`, `Notes`, `Status`, `Last Contact`) und Message-Template/LLM-Prompt

*Seed-Daten für den Demo-Workflow („LinkedIn Outreach from Sheet“):*
```json
{
  "name": "LinkedIn Outreach from Sheet",
  "is_active": true,
  "baseline_pattern": [
    { "action": "COPY_CELL", "column": "Name", "row_filter": "Status == not contacted" },
    { "action": "SWITCH_VIEW", "target": "search_page" },
    { "action": "SEARCH_SUBMIT", "uses_clipboard": true },
    { "action": "CLICK_PROFILE" },
    { "action": "SEND_CONNECTION_AND_MESSAGE", "uses_column": "Notes" },
    { "action": "SWITCH_VIEW", "target": "excel_sheet" },
    { "action": "UPDATE_CELL", "column": "Status", "value": "contacted" },
    { "action": "UPDATE_CELL", "column": "Last Contact", "value": "$CURRENT_TIMESTAMP" }
  ],
  "trigger_prefix": [
    { "action": "COPY_CELL", "column": "Name", "row_filter": "Status == not contacted" },
    { "action": "SWITCH_VIEW", "target": "search_page" },
    { "action": "SEARCH_SUBMIT", "uses_clipboard": true }
  ],
  "execution_config": {
    "target_filter": { "column": "Status", "equals": "not contacted" },
    "name_column": "Name",
    "notes_column": "Notes",
    "status_update": "contacted",
    "timestamp_column": "Last Contact",
    "message_fallback_template": "Hey {{firstName}}, wir kennen uns von {{notes}} – wollte mal fragen, wie es dir geht und ob wir uns hier connecten können."
  }
}
```

*(Hier endet der gelieferte Text.)*

---

## Umsetzung im Repo
Nicht Teil der gelieferten Spezifikation, sondern wie sie hier umgesetzt ist (T0033).

- **Runde:** alles, was für eine Person getan wird. Sie beginnt mit dem Kopieren aus einer anderen Excel-Zeile oder einer neu getippten Suche.
- **Lernen:** Eine Runde, die etwas bewirkt hat (senden, einladen, Erinnerung, Status), merkt sich `brain/routines.py` mit genau diesen Schritten. Nur Nachsehen zählt nicht. Kein LLM.
- **Erkennen:** Beginnt die nächste Runde für jemand anderen mit denselben Schritten (mindestens 2), bietet das Pet an zu helfen. Passen mehrere gelernte Abläufe, wartet es auf den Schritt, der sie unterscheidet. Geht es danach anders weiter, verschwindet die Karte.
- **Für wen:** Personen mit demselben Channel und demselben Status, den die erste Person vor ihrer Runde hatte.
- **Automatisierbar?** Übernehmen kann das Pet bisher neue Personen mit genau einer Kontaktaufnahme (T0030). Bei anderen Abläufen sagt die Karte, dass es die Schritte kennt, sie aber noch nicht ausführen kann.
- **Bedeutung der Knöpfe:** Welche Seite und welcher Knopf was tut, steht in `read_step` und `CLICKS` (`brain/forecast_live.py`). Die Reihenfolge steht nirgends.
- **Excel ergänzen:** Was nach einem Kontakt fehlt (Status, Last contact, ein Nachfass-Termin hinter den Notes), bietet das Pet erst an, wenn die nächste Person dran ist oder 60 s nichts passiert (`PET_EXCEL_IDLE_S`). Eine offene Frage folgt dem, was inzwischen eingetragen wird. Selbst Getipptes bleibt, geschrieben wird erst nach dem OK. Diese drei Felder sind fest.
- **Gedächtnis:** nur für die Sitzung, ein Reset der Seite oder ein Neustart des Brains vergisst es.
