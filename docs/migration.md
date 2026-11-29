# Moving data into TeamTask

## From another tool or a spreadsheet

Use **Settings → Import a CSV file…** (details in [templates-import-views.md](templates-import-views.md)):

1. Prepare one CSV per kind of record (tasks, people, activities…). **Import people first**, then the records that
   refer to them by name.
2. Create the lists and fields you need beforehand (*Configuration*), or import a template.
3. Use **Check** to read the report, fix the file, then import.

If a value does not exist yet in a list, the check report names it: add the option in the configuration and retry.

## Sharing a configuration between teams

*Configuration → Templates → Export* writes the structure only (no data, no administrators). Another team imports it
with **Merge** (adds what is missing) or **Replace** (only when its workspace is empty).

## Format versions

The shared data carries a format number (`SCHEMA_FORMAT`). A newer format cannot be read by an older application, which
refuses to write rather than damage the data. Upgrade every workstation together.
