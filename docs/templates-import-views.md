# Templates, CSV import and saved views

## Configuration templates

A **template** is the *structure* of a workspace — lists and their options, fields, identifier patterns, module
settings — in one JSON file. It never contains records, people or the administrator list.

*Configuration → Templates*:

- **Export** writes the current structure to a file (native "Save as" dialog).
- **Import** takes a JSON file or one of the built-in templates (`config/templates/`: `simple-todo`, `bug-tracker`).
  An import always starts with a preview ("N additions, M already present").
  - **Merge** adds what is missing (lists, options, fields) and never changes or removes anything that exists. A new
    option of an existing list loses its *initial/final* meaning when the list already has one. Running the same
    merge twice does nothing the second time. Entities are not created by a merge.
  - **Replace** swaps the whole configuration, and is only offered while there is **no data at all** (the trash
    included), so nothing can be lost. The current administrator list is kept.

Every template is validated as a full configuration (types, roles, identifier patterns…) before anything is written.

**Keeping a private configuration.** Export your own configuration and keep the file *outside* the repository — it may
hold names of lists and fields that are specific to your organisation. Never commit it. `.gitignore` already ignores
`data/` and `*.private.json`.

Writing a built-in template: export one, edit the JSON (labels are `{ "en": …, "fr": … }`), drop it in
`config/templates/`. Invalid files are skipped with a message in the console.

## CSV import

*Settings → Import a CSV file…* (available to everyone; it creates records the same way the forms do).

1. Pick the entity and the file. UTF-8 (with or without BOM) and Windows-1252 (French Excel) are detected; the separator
   (`, ; Tab |`) is detected and can be changed.
2. Columns whose header matches a field key or label (any language, accents and case ignored) are mapped automatically.
   Adjust the others.
3. **Check** produces a report (valid / invalid lines with the reason) and writes nothing.
4. **Import** creates the records in one operation: by default **nothing is imported if a line is invalid**; tick
   *Skip invalid lines* to import the others. One operation = **one** synchronisation file.

Conversions: lists and people are matched by *name* (or option id), several values in one cell are separated by `|`;
dates accept ISO and `dd/mm/yyyy` (or `mm/dd/yyyy` if chosen); decimals accept a comma; checkboxes accept
yes/no/oui/non/x/1/0. Limits: 20 000 lines and 10 MB per file. Cell contents are stored as text and escaped on display
(a cell starting with `=` is just text).

## Saved views

In the task list, **★** saves the current filters and search under a name; the selector next to it applies a view
(*All tasks* returns to the default filters). A view can be updated, saved as a new one or deleted. Views are
**per workstation** (stored in the local settings, never synchronised); filters on fields deleted since are ignored.
Choosing columns and a sort order is not part of this version: the card layout follows the *list* visibility of fields
(Configuration → Fields).
