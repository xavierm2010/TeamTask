# TeamTask

Desktop task and activity management for small teams — **no server required**.
Several users share a plain folder (network share, synced drive…); each instance
keeps a local SQLite cache and exchanges small JSON action files through that folder.

> Fully generic and configurable: custom fields, dropdown lists, task identifiers, templates, CSV import,
> English/French interface (more languages = one JSON file). Français : [README.fr.md](README.fr.md).

## Requirements

- Python 3.10+
- A desktop web view supported by [pywebview](https://pywebview.flowrl.com/)

## Run

```bash
pip install -r requirements.txt
python main.py            # normal start
python main.py --demo     # fictional sample data in a throw-away folder
```

On first launch, open the settings (gear icon) and choose the shared synchronisation folder.
Without a choice, a local folder inside your user data directory is used (single-user mode).

## Languages

English and French are included; choose in **Settings → Language**. Adding a language is a single JSON
file: see [docs/translations.md](docs/translations.md).

## Environment variables

| Variable | Effect |
|---|---|
| `TEAMTASK_DATA_DIR` | Data folder (local cache, local settings, default sync folder). Default: **next to the executable** (portable mode); when running from source: `data/` in the repository. Falls back to the user's data folder (`%APPDATA%\TeamTask`, `~/Library/Application Support/TeamTask`, `~/.local/share/teamtask`) if that folder is read-only. |
| `TEAMTASK_SYNC_DIR` | Shared synchronisation folder. Takes precedence over the folder saved in the settings. |
| `TEAMTASK_LANG` | Interface language (`en`, `fr`…). Takes precedence over the saved language. |
| `TEAMTASK_ADMIN=1` | Always grants administrator rights (recovery). Normally not needed: until administrators are listed in the configuration, everyone can configure (see the administrator guide). **Convenience only, not a security feature**: without a server, the real protection is the permission set of the shared folder. |
| `TEAMTASK_DEBUG=1` | Enables the web view developer tools. |

## Packaging (PyInstaller)

```bash
pip install pyinstaller
pyinstaller --onefile --noconsole --name TeamTask --icon icon.ico --add-data "gui;gui" --add-data "config;config" --add-data "locales;locales" --add-data "teamtask;teamtask" main.py
```

The result is `dist/TeamTask.exe` (single file, with the TeamTask icon `icon.ico`). The `;` separator in `--add-data` is
the Windows one; on Linux and macOS use `:` (`"gui:gui"`).

What must be bundled: `gui/`, `locales/`, `config/` (the starter schema) and the `teamtask` package (field types are
loaded dynamically). **Do not leave one of them out**: the application then reports "A file bundled with the
application is missing". To see technical messages, replace `--noconsole` by `--console`.

Equivalent, with the build described in a file: `pyinstaller teamtask.spec` (same content, plus
`collect_submodules("teamtask")` instead of `--add-data "teamtask;teamtask"`).
Data files (`teamtask.db`, `settings.json`, `SYNC_DATA/`) are created next to the executable.

## Troubleshooting

- **"A file bundled with the application is missing"** (executable): build it with `pyinstaller teamtask.spec`.
- **Errors at start-up**: run with `TEAMTASK_DEBUG=1` (developer tools of the window) and, for the executable,
  build with `console=True` in `teamtask.spec`. The interface loads its scripts one at a time (the local server of
  pywebview refuses parallel bursts); if a file stays unavailable the window says which one.
- Please include the output of `pip show pywebview` when reporting a start-up problem.

## Documentation

- [Installing and starting TeamTask](docs/installation.md) · [Moving data in](docs/migration.md)
- [Configuring TeamTask (administrator guide)](docs/configuration.md) — fields, lists, identifiers, history
- [Templates, CSV import, saved views](docs/templates-import-views.md)
- [Developing](docs/development.md) · [Publishing checklist](docs/publishing-checklist.md)
- [Architecture](docs/architecture.md) · [Schema engine](docs/schema-engine.md) · [Synchronisation protocol](docs/sync-protocol.md) · [Translations](docs/translations.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), the [Code of Conduct](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md).

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
