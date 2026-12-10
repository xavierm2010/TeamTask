# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/).

## 1.1.0 - 10/12/2026

### Features
- The synchronisation mismatch toast offers a button to reset the local database
  and rebuild it from the synchronisation folder.

## 1.0.0 — 29/11/2026

First public release.

### Features
- **Task and activity management without a server**: workstations share a plain folder (network share, synchronised
  drive); each keeps a rebuildable local SQLite cache. Changes travel as small JSON files applied in time order, with
  snapshots, quarantine of unreadable files and shared counters for identifiers.
- **Fully configurable data model** (*Configuration*): custom fields (short and long text, integer, decimal, date,
  date-time, checkbox, select, multi-select, person) with required / default / visibility / order, configurable
  dropdown lists with stable option ids (rename, deactivate, merge), displayed identifiers from a template
  (`TASK-{seq:5}`, `{year}`, `{field:key}`, counters per scope) distinct from the stable technical id, a revision history
  with restore, and an impact preview before every change that touches data.
- **Filters generated from the configuration**; trash with restore and administrator-only permanent deletion.
- **Optional modules driven by field roles**: planning (scheduler), absences, weekly workload; each can be switched off
  and renamed.
- **Configuration templates**: export the structure (never data or administrators), import a file or a built-in template
  (`simple-todo`, `bug-tracker`), merge without overwriting or replace on an empty workspace.
- **Generic CSV import** with column mapping, delimiter and encoding detection, per-type conversion, a dry-run report
  and all-or-nothing import (a whole import is one synchronisation file).
- **Saved views** (filters and search) per workstation.
- **Languages**: English and French; a new language is one JSON file in `locales/`.
- **Portable**: data is created next to the executable; `TEAMTASK_*` environment variables for folders, language and
  administrator recovery. Administration is open to everyone until administrators are listed.
- Packaging with PyInstaller (`teamtask.spec`), demo mode (`--demo`) with fictional data.

### Quality
- Python and end-to-end test suites (real interface against the real backend), lint, secret and personal-term guards,
  continuous integration on Linux and Windows.
- Documentation: installation, configuration, templates / CSV import / views, architecture, schema engine,
  synchronisation protocol, translations, development, release checklist.
- Open-source project files: Apache-2.0 licence, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, issue and pull
  request templates.

### Known limits
- Saved views keep filters and search only; column choice and sort order are not configurable yet.
- There is no access control beyond the permissions of the shared folder (see `SECURITY.md`).
