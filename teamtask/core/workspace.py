"""
Espace de travail d'un poste : assemble le cache local (RecordStore), le schéma partagé,
les compteurs partagés et la synchronisation, et les rebranche quand le dossier de synchro change.
"""

import os
from pathlib import Path

from teamtask.core.config import AppConfig
from teamtask.core.errors import SchemaTooNewError
from teamtask.core.settings import SettingsStore
from teamtask.schema.defaults import default_schema
from teamtask.schema.records import RecordStore
from teamtask.schema.store import SchemaStore
from teamtask.sync.counters import ClaimCounters
from teamtask.sync.connection import is_sync_dir_accessible
from teamtask.sync.events import SyncEngine


class Workspace:
    def __init__(self, config: AppConfig, settings: SettingsStore):
        self.config = config
        self.settings = settings
        self.records = RecordStore(str(config.db_path))
        self._schema = None
        self._schema_signature = None
        self.schema_store = None
        self.sync = SyncEngine(settings.sync_dir, self.records, self.schema, origin=settings.origin_id())
        self.records.listener = self.sync.publish
        self.records.batch_listener = self.sync.publish_batch
        self._bind(settings.sync_dir)

    # ---------- liaison avec le dossier partagé ----------
    def _bind(self, sync_dir):
        try:
            os.makedirs(sync_dir, exist_ok=True)
        except OSError:
            pass                                          # dossier injoignable : les écritures seront bloquées proprement
        self.schema_store = SchemaStore(sync_dir)
        self.records.counters = ClaimCounters(Path(sync_dir) / "v2" / "claims")
        self.sync.sync_dir = str(sync_dir)
        self._schema = None
        self._schema_signature = None

    def switch_sync_dir(self, new_dir):
        """Nouveau dossier = nouveau jeu de données : le cache local est vidé et rejoué depuis ce dossier."""
        if os.path.normcase(os.path.abspath(new_dir)) != os.path.normcase(os.path.abspath(self.sync.sync_dir)):
            self.sync.reset()
            self._bind(new_dir)

    # ---------- schéma partagé (rechargé s'il a changé sur le disque) ----------
    def _signature(self):
        try:
            stat = self.schema_store.path.stat()
            return (stat.st_mtime_ns, stat.st_size)
        except OSError:
            return None

    def schema(self, force=False):
        if not is_sync_dir_accessible(self.sync.sync_dir):
            # Dossier injoignable (lecteur réseau absent...) : on ne crée RIEN, on garde ce qu'on a (lecture seule).
            return self._schema if self._schema is not None else default_schema()
        signature = self._signature()
        if not force and self._schema is not None and signature == self._schema_signature:
            return self._schema
        try:
            self._schema = self.schema_store.load_or_initialize(default_schema)
            self._schema_signature = self._signature()
        except SchemaTooNewError:
            raise                                         # l'application doit être mise à jour : jamais masqué
        except OSError:
            if self._schema is None:
                return default_schema()                   # dossier injoignable au démarrage : lecture seule, rien n'est mémorisé
        return self._schema
