# Architecture

> The user interface is generated from the schema: forms, lists, filters
> and the configuration screen know no field name, only types and roles.

```
main.py                    launcher (pywebview window, --demo)
teamtask/
  api.py                   facade exposed to JavaScript — delegation only, no logic
  demo.py                  fictional sample data
  core/    config.py       AppConfig: single place reading TEAMTASK_* variables
           paths.py        data folder (next to the executable), bundled resources
           i18n.py         translations loaded from locales/*.json
           errors.py       exceptions carrying a message code + parameters (translated on display)
           settings.py     local settings of a workstation (sync folder, language, workstation id)
           workspace.py    assembles local cache + shared schema + counters + sync; rebinds on folder change
           admin.py        @require_admin (TEAMTASK_ADMIN or administrators listed in the shared schema)
  schema/  model.py        fields, option sets, entities, shared settings, structural validation
           types/          field types (one file per type, auto-registered) + allowed conversions
           records.py      records in SQLite + JSON values, trash, remote changes, snapshots
           query.py        filters / search / sort compiled to parameterised SQL
           display_id.py   identifier templates and counter scopes
           editor.py       lossless schema evolution (impact preview)
           store.py        shared schema file: revisions, optimistic lock, history
           defaults.py     generic starter schema (config/default_schema.json)
  services/ records.py     what the UI does on data, driven by the schema (ui_schema, CRUD, trash, guards)
            admin.py       schema administration as a list of whitelisted operations (preview / apply / history)
                           and configuration templates
            templates.py   export / merge / replace of a configuration (JSON templates, no data)
            importer.py    generic CSV import (mapping, per-type conversion, dry-run report)
            views.py       saved views (filters + search, per workstation)
  modules/ roles.py        modules know ROLES, never field names
           planning.py     scheduler data + workload source        absences.py   absences + planning guard
           workload.py     weekly workload per person
  sync/    events.py       event files (single or batched), quarantine, compaction, consistency check
           counters.py     scoped shared counters (atomic claim files)
           connection.py   shared-folder reachability check before any write
gui/
  index.html style.css vendor/(DayPilot)
  js/ ui-kit.js            dependency-free web components, toasts, confirm dialog
      i18n.js              TT namespace: translations, date formatting
      core.js              backend bridge (api) and shared state
      schema-ui.js         helpers over the UI schema (fields by role, labels, filters)
      forms.js             one control per field TYPE; generic create/edit window
      views/               tasks, saved views, planning, workload, leave (absences), activity, trash
      admin.js             configuration: fields, lists, modules, identifiers, people, templates, history, administrators
      import.js            CSV import window
      settings.js app.js events.js
locales/                   en.json, fr.json (one file per language)
config/                    default_schema.json (generic starter schema), templates/ (built-in templates)
scripts/                   check_release.py (publication checks)
tests/                     pytest suite (+ tests/engine) ; tests/js : end-to-end tests (jsdom + real backend)
```

See [schema-engine.md](schema-engine.md), [sync-protocol.md](sync-protocol.md) and [configuration.md](configuration.md).

## Data flow

The **shared folder is the source of truth**; each workstation keeps a local SQLite cache that can be rebuilt
from it. A write = local SQLite write + one small JSON event file in the shared folder. Other workstations
poll the folder and apply the files in time order. When there are many files, one workstation compacts them into
`v2/snapshot.json` under a lock. The operations of one action (an import, for example) travel in a single file. Details: [sync-protocol.md](sync-protocol.md).

## Two different versions

| Version | Where | Meaning |
|---|---|---|
| Application | `teamtask/__init__.py` (`__version__`) | semver of the program |
| Data format | `teamtask/schema/model.py` (`SCHEMA_FORMAT`) | format of the shared data; a workstation older than the shared format refuses to write |

## Conventions

- No SQL is ever built from data: column names are checked against whitelists (`domain/tasks.py`).
- Data read from the shared folder is untrusted (unknown fields are ignored and logged).
- User-visible texts are never hard-coded: backend `err.*` codes and frontend `TT.t(...)` keys.
- The frontend is plain JavaScript loaded with classic `<script>` tags (no build step), files sharing the global scope.
  Everything shown comes from the UI schema (`get_ui_schema`) and the translations; values coming from the backend are
  always escaped.
