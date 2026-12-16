# Filling in the worksheet

You are given the source code of a small web app for a design studio: it keeps
contacts, companies, deals, notes and follow-ups for a small team. You are
also given `worksheet.blank.json`.

Each entry in the worksheet names one thing a person finds on the app's pages
(a menu link, a button, a field's label) and says what it is in `about`. Fill
in `words` with the exact visible words this app uses for that thing: the
link's or button's text, or the field's label (or its placeholder or
aria-label, when it has no label), as a person reads it on the page.

- Read the page templates and components. Do not run the app.
- Copy the words exactly as they are shown, without colons, stars or icons.
- Give every wording the app uses for that one thing, if it uses more than one.
- Leave `words` empty when the app has no such thing, or you cannot find it.
- Never give words for a different thing in order to fill an entry.
- Change nothing but `words`. Add no entries.

Write the result to the path you are given, as JSON of the same shape. Write
nothing else, and change no file of the app.
