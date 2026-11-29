# Contributing to TeamTask

Thank you for your interest! TeamTask is a small, generic, server-less task manager. Contributions of any size are
welcome: bug reports, translations, documentation, code.

## Ground rules

- **Be kind** — see the [Code of Conduct](CODE_OF_CONDUCT.md).
- **Configuration before code.** If a need can be met by fields, lists, identifier patterns, templates or module
  settings, prefer that: TeamTask must stay free of any business vocabulary.
- **No personal or organisational data, ever**: no names, e-mail addresses, company or site names, absolute paths,
  passwords, tokens — in code, tests, documentation, screenshots or issue reports. A test (`tests/test_repo_hygiene.py`)
  and the CI secret scan enforce this. You can add your own forbidden words to `.hygiene-denylist.txt` (one per line, a
  local file ignored by Git) so the test also catches them.
- **Don't remove a feature without discussing it** in an issue first (what it is used for, who it would affect).

## Getting started

```bash
git clone <your fork>
cd TeamTask
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python main.py --demo                           # sample data in a throw-away folder
```

See [docs/development.md](docs/development.md) for the layout of the code, the test suites and packaging.

## Before you open a pull request

1. `ruff check .` — no warnings.
2. `python -m pytest -q` — all green.
3. If you touched `gui/`: `cd tests/js && npm ci && node --test --test-force-exit` (Node 18+). These tests run the
   real interface against the real Python backend.
4. New behaviour comes with a test. A bug fix comes with a test that fails without the fix.
5. User-visible text lives in `locales/en.json` and `locales/fr.json` (same keys — a test checks it). Errors use codes
   (`err.*`) translated on display. See [docs/translations.md](docs/translations.md).
6. Update `CHANGELOG.md` (the *Unreleased* section) and the documentation under `docs/`.

Keep pull requests focused: one topic each. Small, targeted edits are easier to review than rewrites.

## Code conventions

- Python 3.10+, standard library first; a new dependency needs a strong reason.
- The `Api` class (`teamtask/api.py`) only delegates; logic belongs in `services/`, `schema/`, `modules/` or `sync/`.
- Modules (planning, absences, workload) know **roles** of fields, never field names.
- Data changes go through the record store so they are validated, synchronised and undoable (trash).
- Frontend: plain JavaScript, no build step. Everything shown is escaped (`escapeHtml` / `textContent`).
  Never build HTML from user data without escaping.
- Add a field type by adding a file in `teamtask/schema/types/` (see [docs/schema-engine.md](docs/schema-engine.md)).
- Add a language by adding one JSON file in `locales/`.

## Reporting bugs and ideas

Use the issue templates. For a **security problem**, do not open a public issue: see [SECURITY.md](SECURITY.md).

## License

By contributing you agree that your contribution is licensed under the [Apache License 2.0](LICENSE).
