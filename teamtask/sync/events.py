"""
Synchronisation sans serveur, protocole v2.

Dossier partagé :  <synchro>/v2/events/*.json   un fichier par changement
                   <synchro>/v2/snapshot.json   instantané de compaction
                   <synchro>/v2/quarantine/     fichiers refusés (jamais supprimés)
                   <synchro>/v2/claims/         compteurs partagés (voir sync/counters.py)
                   <synchro>/config/schema.json le schéma partagé (voir schema/store.py)

- Les fichiers sont nommés `<horodatage UTC>_<poste>_<n>.json` : ils sont appliqués DANS L'ORDRE DU TEMPS
  (et non plus par préfixe de nom). Écriture atomique (fichier temporaire + remplacement).
- Les données du dossier sont NON fiables : un fichier illisible ou refusé par la validation part en
  quarantaine ; il ne bloque jamais les suivants.
- Compaction : quand il y a trop de fichiers, un poste (sous verrou) écrit un instantané de TOUT son
  état puis supprime les fichiers couverts. Les autres postes fusionnent l'instantané (idempotent) :
  ils rattrapent ainsi les changements dont les fichiers ont disparu.
"""

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from teamtask.core.errors import SyncWriteError, TeamTaskError
from teamtask.schema.records import RecordStore
from teamtask.sync.connection import is_sync_dir_accessible

MAX_FILES_BEFORE_COMPACTION = 200
PARTIAL_FILE_GRACE_SECONDS = 10        # un fichier illisible très récent est peut-être en cours de copie
COMPACTION_LOCK_STALE_SECONDS = 300


class SyncEngine:
    def __init__(self, sync_dir, records: RecordStore, schema_provider, origin="local",
                 max_files_threshold=MAX_FILES_BEFORE_COMPACTION):
        self.sync_dir = str(sync_dir)
        self.records = records
        self.schema_provider = schema_provider          # callable(force=False) -> Schema
        self.origin = origin
        self.max_files_threshold = max_files_threshold
        self.quarantined = 0
        self._processed = records.processed_names()
        self._counter = 0
        self._last_ts = None
        self._snapshot_signature = None

    # ---------- chemins ----------
    @property
    def base(self):
        return Path(self.sync_dir) / "v2"

    @property
    def events_dir(self):
        return self.base / "events"

    @property
    def snapshot_path(self):
        return self.base / "snapshot.json"

    @property
    def quarantine_dir(self):
        return self.base / "quarantine"

    def reset(self):
        """Vide le cache local (nouveau dossier de synchronisation) : tout sera rejoué depuis le dossier."""
        self.records.clear()
        self._forget_progress()

    def rebuild(self):
        """
        Supprime le fichier de la base locale, la recrée vide, puis rejoue tout le dossier
        (instantané + fichiers). Retourne le rapport de verify_consistency().
        """
        self.records.recreate()
        self._forget_progress()
        self.schema_provider(force=True)                 # recharge la configuration partagée
        self.pull()
        return self.verify_consistency()

    def _forget_progress(self):
        self._processed = set()
        self._snapshot_signature = None

    # ---------- publication (écrite par RecordStore après chaque changement local) ----------
    def _next_timestamp(self):
        """Horodatage strictement croissant sur ce poste (même si l'horloge recule ou se répète)."""
        now = datetime.now(timezone.utc)
        if self._last_ts is not None and now <= self._last_ts:
            now = self._last_ts + timedelta(microseconds=1)
        self._last_ts = now
        return now

    def publish_batch(self, events):
        """Publie tous les changements d'une opération dans UN seul fichier."""
        self.publish({"op": "batch", "events": list(events)})

    def publish(self, event):
        if not is_sync_dir_accessible(self.sync_dir):
            raise SyncWriteError("err.syncWriteFailed", detail="synchronisation folder unreachable")
        now = self._next_timestamp()
        self._counter += 1
        name = f"{now.strftime('%Y%m%dT%H%M%S%f')}Z_{self.origin}_{self._counter:04d}.json"
        try:
            schema = self.schema_provider()
            payload = {"v": 2, "ts": now.isoformat(), "origin": self.origin, "schema_rev": schema.revision, **event}
            self.events_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.events_dir / f".{name}.tmp"
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.events_dir / name)
        except TeamTaskError:
            raise
        except OSError as e:
            raise SyncWriteError("err.syncWriteFailed", detail=str(e)) from e
        self.records.mark_processed([name])
        self._processed.add(name)

    # ---------- lecture ----------
    def _list_events(self):
        try:
            return sorted(n for n in os.listdir(self.events_dir) if n.endswith(".json") and not n.startswith("."))
        except OSError:
            return []

    def pull(self):
        """Applique les changements des autres postes. Retourne True si quelque chose a changé."""
        if not is_sync_dir_accessible(self.sync_dir):
            return False
        changed = self._merge_snapshot_if_new()
        for name in self._list_events():
            if name in self._processed:
                continue
            outcome = self._apply_file(name)
            if outcome is None:
                continue                                  # fichier peut-être en cours de copie : on réessaie
            changed = changed or outcome
        if len(self._list_events()) > self.max_files_threshold:
            self._try_compaction()
        return changed

    def _apply_file(self, name):
        path = self.events_dir / name
        try:
            event = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(event, dict):
                raise ValueError("not an object")
        except FileNotFoundError:
            return False
        except (OSError, ValueError) as e:
            try:
                young = time.time() - path.stat().st_mtime < PARTIAL_FILE_GRACE_SECONDS
            except OSError:
                young = False
            if young:
                return None
            self._quarantine(name, f"unreadable ({e})")
            return True
        try:
            self.records.apply_remote(self.schema_provider(), event)
        except Exception:
            try:                                          # le schéma a peut-être évolué depuis : recharger puis réessayer
                self.records.apply_remote(self.schema_provider(force=True), event)
            except Exception as e:
                self._quarantine(name, f"{type(e).__name__}: {e}")
                return True
        self._mark(name)
        return True

    def _mark(self, name):
        self.records.mark_processed([name])
        self._processed.add(name)

    def _quarantine(self, name, reason):
        print(f"[Sync] Fichier mis en quarantaine : {name} ({reason})")
        self.quarantined += 1
        try:
            self.quarantine_dir.mkdir(parents=True, exist_ok=True)
            os.replace(self.events_dir / name, self.quarantine_dir / name)
            (self.quarantine_dir / (name + ".reason.txt")).write_text(reason, encoding="utf-8")
        except OSError:
            pass
        self._mark(name)

    # ---------- instantané ----------
    def _read_snapshot(self):
        try:
            return json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _merge_snapshot_if_new(self):
        try:
            stat = self.snapshot_path.stat()
        except OSError:
            return False
        signature = (stat.st_mtime_ns, stat.st_size)
        if signature == self._snapshot_signature:
            return False
        snapshot = self._read_snapshot()
        if snapshot is None:
            return False                                  # en cours d'écriture / illisible : réessai au prochain tour
        self._snapshot_signature = signature
        if snapshot.get("generation", 0) <= self.records.meta_get("snapshot_generation", 0):
            return False
        self.records.merge_state(self.schema_provider(), snapshot)
        covered = [n for n in snapshot.get("covers", []) if n not in self._processed]
        self.records.mark_processed(covered)
        self._processed.update(covered)
        self.records.meta_set("snapshot_generation", snapshot["generation"])
        return True

    def _try_compaction(self):
        lock = self.base / "compaction.lock"
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > COMPACTION_LOCK_STALE_SECONDS:
                    lock.unlink()
            except OSError:
                pass
            return
        except OSError:
            return
        try:
            names = self._list_events()
            if any(n not in self._processed for n in names):
                return                                    # on n'écrit jamais un instantané d'un état incomplet
            previous = (self._read_snapshot() or {}).get("generation", 0)
            generation = max(previous, self.records.meta_get("snapshot_generation", 0)) + 1
            state = self.records.export_state()
            snapshot = {"v": 2, "generation": generation, "created_at": datetime.now(timezone.utc).isoformat(),
                        "schema_rev": self.schema_provider().revision, "covers": names, **state}
            tmp = self.base / "snapshot.json.tmp"
            tmp.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.snapshot_path)
            self.records.meta_set("snapshot_generation", generation)
            self._snapshot_signature = None
            for name in names:
                try:
                    os.remove(self.events_dir / name)
                except OSError:
                    pass
            self.records.unmark_processed(names)
            self._processed.difference_update(names)
        except OSError as e:
            print(f"[Sync] Compaction impossible : {e}")
        finally:
            try:
                lock.unlink()
            except OSError:
                pass

    # ---------- cohérence base locale <-> dossier ----------
    def verify_consistency(self):
        """Reconstruit l'état du dossier (instantané + fichiers) dans une base temporaire et le compare."""
        if not is_sync_dir_accessible(self.sync_dir):
            return {"ok": True, "unreachable": True, "missing_in_db": {}, "missing_in_folder": {}}
        schema = self.schema_provider()
        scratch = RecordStore(":memory:")
        try:
            covered = set()
            snapshot = self._read_snapshot()
            if snapshot:
                scratch.merge_state(schema, snapshot)
                covered = set(snapshot.get("covers", []))
            for name in self._list_events():
                if name in covered:
                    continue
                try:
                    event = json.loads((self.events_dir / name).read_text(encoding="utf-8"))
                    scratch.apply_remote(schema, event)
                except Exception:
                    continue                              # quarantaine : ignoré aussi par les postes
            folder, local = scratch.all_ids(), self.records.all_ids()
        finally:
            scratch.close()
        missing_in_db, missing_in_folder = {}, {}
        for entity in set(folder) | set(local):
            only_folder = sorted(folder.get(entity, set()) - local.get(entity, set()))
            only_local = sorted(local.get(entity, set()) - folder.get(entity, set()))
            if only_folder:
                missing_in_db[entity] = only_folder
            if only_local:
                missing_in_folder[entity] = only_local
        return {"ok": not missing_in_db and not missing_in_folder,
                "missing_in_db": missing_in_db, "missing_in_folder": missing_in_folder}
