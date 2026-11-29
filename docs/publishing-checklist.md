# Release checklist (maintainers)

## 1. Automatic checks

```bash
ruff check .
python -m pytest -q                                   # includes the secret / personal-term guard
(cd tests/js && npm ci && node --test --test-force-exit)
python scripts/check_release.py --release              # required files, license, forbidden files, placeholders
```

Put your own forbidden words (names, organisation, site, code names…) into `.hygiene-denylist.txt` — **a local file,
never committed** — before running the tests: they then fail on any trace.

## 2. Manual review (the scripts cannot judge these)

- [ ] Read the files to publish once more: code, tests, docs, `gui/`, `locales/`, `config/`, `CHANGELOG.md`.
- [ ] Screenshots or images (if any) show only fictional data (`python main.py --demo`).
- [ ] Internal identifiers kept for historical reasons (`dpConge`, `view-conges`, `conge-icon`…): keep or rename.
- [ ] `icon.ico` and any asset: you own the rights.
- [ ] `NOTICE` and `LICENSE`: the copyright line is the one you want; the modified DayPilot Lite header states the change.
- [ ] Third-party licences: pywebview (BSD-3-Clause) and DayPilot Lite (Apache-2.0) are compatible with Apache-2.0.

## 3. Prepare the release

- [ ] Replace `OWNER/REPOSITORY` (`.github/ISSUE_TEMPLATE/config.yml`) by the real repository.
- [ ] Set the version in `teamtask/__init__.py` (remove `.dev0`) and give the `CHANGELOG.md` section its version and date.
- [ ] Build the executable with `pyinstaller teamtask.spec` and try it on a clean machine: first start, shared folder,
      two workstations, language switch, CSV import, template import.

## 4. Publish

```bash
python scripts/check_release.py --release --export ../teamtask-public     # a clean copy of the files to publish
cd ../teamtask-public
git init -b main && git add -A && git commit -m "Initial commit"
git remote add origin <repository> && git push -u origin main
```

On the hosting platform:

- [ ] Enable **private vulnerability reporting** and **secret scanning / push protection**.
- [ ] Protect `main` (pull request + passing CI required).
- [ ] Check that the CI workflow is green on the first push (lint, Python tests on Linux and Windows, end-to-end,
      secret scan, release check).
- [ ] Create the release (tag `vX.Y.Z`) and attach the executable with its SHA-256 sum.

## 5. After publication

- Triage issues with the templates; ask reporters to remove private data from attachments.
