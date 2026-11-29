"""
Schéma PARTAGÉ : <dossier de synchro>/config/schema.json (+ historique des révisions).

- Verrou optimiste : une sauvegarde est refusée si la révision a changé depuis le chargement
  (deux administrateurs ne s'écrasent plus mutuellement).
- Chaque révision précédente est conservée dans config/history/ : retour arrière possible.
- Un poste dont l'application est plus ancienne que le format partagé est refusé (lecture seule).
- Écriture atomique (fichier temporaire + remplacement) sous un verrou fichier avec détection de
  verrou périmé.
"""

import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from teamtask.core.errors import SchemaConflictError, SchemaError, SchemaTooNewError
from teamtask.schema.model import SCHEMA_FORMAT, Schema


class SchemaStore:
    def __init__(self, root, lock_timeout=10.0, lock_stale_after=60.0):
        self.dir = Path(root) / "config"
        self.history_dir = self.dir / "history"
        self.path = self.dir / "schema.json"
        self.lock_path = self.dir / "schema.lock"
        self.lock_timeout, self.lock_stale_after = lock_timeout, lock_stale_after

    # ---------- verrou ----------
    @contextmanager
    def _locked(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.lock_timeout
        while True:
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                break
            except FileExistsError:
                try:
                    if time.time() - self.lock_path.stat().st_mtime > self.lock_stale_after:
                        self.lock_path.unlink()
                        continue
                except FileNotFoundError:
                    continue
                if time.monotonic() > deadline:
                    raise SchemaConflictError("err.schema.locked")
                time.sleep(0.05)
        try:
            yield
        finally:
            try:
                self.lock_path.unlink()
            except FileNotFoundError:
                pass

    # ---------- lecture ----------
    def exists(self):
        return self.path.is_file()

    def _read(self, path):
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise SchemaError("err.schema.invalid", detail=f"{Path(path).name} unreadable ({e})")
        found = raw.get("format", 0) if isinstance(raw, dict) else 0
        if isinstance(found, int) and found > SCHEMA_FORMAT:
            raise SchemaTooNewError("err.schema.tooNew", found=found, supported=SCHEMA_FORMAT)
        return Schema.from_dict(raw)

    def load(self):
        return self._read(self.path)

    def load_or_initialize(self, factory):
        """Charge le schéma partagé ; s'il n'existe pas, crée la révision 1 depuis `factory()`."""
        if self.exists():
            return self.load()
        with self._locked():
            if self.exists():                          # un autre poste l'a créé entre-temps
                return self.load()
            schema = factory()
            schema.revision = 1
            schema.updated_at = self._now()
            self._atomic_write(schema)
            return schema

    # ---------- écriture ----------
    @staticmethod
    def _now():
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    def _atomic_write(self, schema):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f"schema.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(schema.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def _archive_current(self, current):
        self.history_dir.mkdir(parents=True, exist_ok=True)
        target = self.history_dir / f"schema_rev_{current.revision:06d}.json"
        if not target.exists():
            target.write_text(json.dumps(current.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")

    def commit(self, editor):
        """Applique un SchemaEditor : contrôle de révision, migrations de données (une transaction),
        archivage de l'ancienne révision, écriture atomique. Retourne le nouveau schéma."""
        with self._locked():
            current = self.load()
            if current.revision != editor.base_revision:
                raise SchemaConflictError("err.schema.conflict", current=current.revision, expected=editor.base_revision)
            new = editor.schema.copy()
            new.revision = current.revision + 1
            new.updated_at = self._now()
            new.validate()
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            if editor.records is not None and editor._data_ops:
                with editor.records.transaction():          # tout ou rien, schéma compris
                    editor.run_data_ops(editor.records, new, self.history_dir, stamp)
                    self._archive_current(current)
                    self._atomic_write(new)
            else:
                self._archive_current(current)
                self._atomic_write(new)
            return new

    # ---------- historique ----------
    def history(self):
        found = []
        for p in sorted(self.history_dir.glob("schema_rev_*.json")) if self.history_dir.is_dir() else []:
            m = re.match(r"schema_rev_(\d+)\.json$", p.name)
            if m:
                found.append((int(m.group(1)), p))
        return found

    def restore(self, revision, expected_revision):
        """Retour arrière : la révision `revision` redevient le schéma courant (nouvelle révision).
        Les données ne sont pas modifiées (des champs purgés depuis ne reviennent pas)."""
        with self._locked():
            current = self.load()
            if current.revision != expected_revision:
                raise SchemaConflictError("err.schema.conflict", current=current.revision, expected=expected_revision)
            source = dict(self.history()).get(revision)
            if source is None:
                raise SchemaError("err.schema.invalid", detail=f"revision {revision} not found")
            restored = self._read(source)
            restored.revision = current.revision + 1
            restored.updated_at = self._now()
            self._archive_current(current)
            self._atomic_write(restored)
            return restored
