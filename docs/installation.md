# Installing and starting TeamTask

## For users — the executable

1. Put `TeamTask.exe` in a folder **you can write to** (for example `Documents\TeamTask`). TeamTask is *portable*: its
   data (`teamtask.db`, `settings.json`) is created next to the executable. If that folder is read-only (for example
   *Program Files*), it falls back to your user data folder.
2. Start it. The first time, open **Settings** (gear icon) and choose the **shared folder** — the same folder for every
   member of the team (a network share or a synchronised drive). Without a choice, a local folder is used: you work alone.
3. Windows may show a SmartScreen warning for an executable that is not signed: choose *More info → Run anyway* if you
   built it yourself or got it from a source you trust.

Everyone in the team must use the **same shared folder** and the same version of TeamTask. A workstation whose version
is older than the shared data refuses to write and tells you to update.

### First start of a new team

Open **Settings → Open the configuration** and either build your fields and lists, or import a template
(*Templates* tab: `simple-todo`, `bug-tracker` or your own). See [configuration.md](configuration.md) and
[templates-import-views.md](templates-import-views.md). Until someone lists administrators, everyone can configure.

## From source

```bash
pip install -r requirements.txt
python main.py            # normal start
python main.py --demo     # fictional data in a throw-away folder
```

Python 3.10+ and a web view supported by [pywebview](https://pywebview.flowrl.com/) (Edge WebView2 on Windows, WebKit/GTK
or Qt on Linux, WebKit on macOS).

## Building the executable

See *Packaging* in the [README](../README.md). Build with `pyinstaller teamtask.spec` so every bundled folder is included.

## Backups and moving

- The **shared folder holds the truth**: copy it to back it up (`v2/`, `config/`). Local caches can be rebuilt from it.
- To move to another shared folder, change it in **Settings**; the local cache is replayed from the new folder.
- Deleted items go to the trash first; only an administrator can delete permanently.
