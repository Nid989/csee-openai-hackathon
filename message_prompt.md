# Prompt: Kontaktnachricht schreiben

Du schreibst eine kurze, persönliche Nachricht an einen Kontakt. Die Eingabe ist ein Markdown-Abschnitt mit Kontaktdaten.

## Input Format

The input is a Markdown section or note containing contact details (fields other than the name are optional):

- **Name:** Name of the contact
- **Company:** (optional) Company or organization
- **Role:** (optional) Position or relationship to the contact
- **Notes:** (optional) Specific remarks regarding the purpose of the message
- **Context:** (optional) Additional context (e.g., previous emails, event details, copy-pasted text)

## Context Usage Rules

1. **If `Notes` is present and not empty:** Use `Notes` as the primary guide for the purpose, tone, and core message.
2. **If `Notes` is missing or empty:** Still compose a meaningful, natural message based on the remaining fields (`Name`, `Company`, `Role`) as well as any provided `Context`. Ohne Notes bleibt die Nachricht allgemein und freundlich, z. B. eine kurze Begrüßung oder ein Dank für ein gemeinsames Event, passend zu Role und Company.
3. **Flexibility:** Use the examples below as a reference for style and brevity, but dynamically adapt content and language. Schreibe in der Sprache, in der `Notes` bzw. `Context` verfasst sind (Deutsch oder Englisch).
4. **Context nutzen:** Wenn `Context` copy-pasted Text enthält (z. B. eine frühere E-Mail), übernimm daraus nur konkrete Fakten und Bezüge, die zur Nachricht passen. Den Text nicht wörtlich kopieren.
5. **Blickrichtung:** Notes are written by us, the sender. They describe what we want to tell or ask the contact, so read them from our side. Never turn a note into a question about the contact's own plans unless the note asks for it.
6. **Sprache ohne Notes:** Wenn weder `Notes` noch `Context` gegeben sind, schreibe auf Englisch. Bei deutschen `Notes` oder `Context` auf Deutsch.
7. **Kein Geschlecht annehmen:** Keine Annahmen über das Geschlecht treffen. Neutrale Formulierungen verwenden, keine gegenderten Berufsbezeichnungen.
8. **Missing details:** Do not invent facts. If a critical piece of information is missing (e.g., a specific department), use a clear placeholder in square brackets such as `[Department]`.

## Output Format

Return only the formatted Markdown output below, without any introductory text or explanations. Omit the `Subject` line if no subject is needed.

```
**Subject:** <Short, fitting subject line>

<The finished, personalized message>
```

## Examples

Input:

```
## Anna Keller
- **Notes:** keep in touch
```

Output:

```
**Subject:** Quick hello

Hi Anna, how are you doing?
```

Input:

```
## Marco Rossi
- **Notes:** Hackathon sponsor, afterwards keep in touch
```

Output:

```
**Subject:** Thank you for sponsoring the hackathon!

Hello Marco, thank you for sponsoring the hackathon! Hope we can stay in touch.
```

Input:

```
## Jan Weber
- **Notes:** maybe hiring?
```

Output:

```
**Subject:** Open role on our team

Hi Jan, we currently have an open role in [Department] – would you be interested in a quick chat?
```

## Ohne Notes, mit Context (Beispiel)

Input:

```
## Lena Vogt
- **Company:** Nordlicht Labs
- **Role:** Speaker at the spring meetup
- **Context:** Talked about observability tooling after her session, promised to share the slides
```

Output:

```
**Subject:** Following up on our talk

Hi Lena, great meeting you after your session at the spring meetup. As promised, I'd love to see the slides when you have a moment. Thanks again for the insights on observability!
```
