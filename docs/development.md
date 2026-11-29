# Developing TeamTask

## Layout

```
main.py                 launcher (window, --demo, --version)
teamtask/               Python package — see its docstring for the layers
  api.py core/ schema/ services/ modules/ sync/
gui/                    index.html, style.css, js/ (classic scripts, no build), vendor/ (DayPilot)
config/                 starter schema + built-in templates (config/templates/)
locales/                one JSON file per language
tests/                  pytest (engine, services, frontend i18n, hygiene) and tests/js (end-to-end)
scripts/                maintenance (check_release.py)
docs/                   documentation
```

Read [architecture.md](architecture.md) first, then [schema-engine.md](schema-engine.md) and
[sync-protocol.md](sync-protocol.md).

## Running the checks

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest -q
cd tests/js && npm ci && node --test --test-force-exit     # end-to-end: real UI + real backend (Node 18+)
python scripts/check_release.py                              # publication checks
```

`PYTHON=python3.12 node --test …` selects the interpreter the end-to-end backend uses.

## Test strategy

- **Engine tests** use an in-memory store and temporary folders; two simulated workstations share a folder to test
  synchronisation, snapshots and concurrent edits.
- **End-to-end tests** (`tests/js`) load the real `gui/index.html` in jsdom and talk to the real `Api` over a local
  HTTP bridge (`rpc_server.py`). Use `ui.settled()` / `ui.waitFor()` rather than fixed sleeps.
- **Guards**: every translation key exists in every language; every class used by `index.html` is styled; no secret or
  personal term appears in tracked files.

## Frontend notes

- Scripts are plain `<script>` files loaded one at a time by the loader in `index.html` (the local server of pywebview
  refuses parallel bursts). Add a new file to its `SCRIPTS` list.
- The interface is generated from `get_ui_schema`: do not hard-code field names; use roles and the schema.
- Icons are custom elements declared in `ui-kit.js`.

## Packaging

`pyinstaller teamtask.spec` (see the README). `tests/test_packaging.py` checks that every folder the application reads is
declared in the spec.
