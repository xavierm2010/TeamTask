"""Paramètres LOCAUX d'un poste (dossier de synchronisation choisi, langue, identifiant du poste).

Les paramètres PARTAGÉS (listes, champs...) vivent dans le schéma partagé : voir schema/store.py.
"""

import json
import os
import uuid

from teamtask.core.config import AppConfig
from teamtask.core.i18n import t


class SettingsStore:
    def __init__(self, config: AppConfig):
        self.config = config
        self.config_file = str(config.settings_file)
        self.sync_dir = str(config.default_sync_dir)
        self._local_settings_cache = {}
        self._load_local_settings()

    def _load_local_settings(self):
        os.makedirs(os.path.dirname(self.config_file), exist_ok=True)
        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self._local_settings_cache = data
                self.sync_dir = data.get("sync_dir", self.sync_dir)
        except Exception:
            pass                                    # première utilisation ou fichier illisible : valeurs par défaut
        # La variable d'environnement TEAMTASK_SYNC_DIR l'emporte sur le réglage enregistré.
        if self.config.sync_dir_override:
            self.sync_dir = self.config.sync_dir_override

    def get_local_setting(self, key, default=None):
        return self._local_settings_cache.get(key, default)

    def set_local_setting(self, key, value):
        """Persiste un réglage local (par poste) sans toucher au dossier de synchronisation."""
        merged = {**self._local_settings_cache, key: value}
        self._atomic_write_json(self.config_file, merged)
        self._local_settings_cache = merged

    def origin_id(self):
        """Identifiant de ce poste (fichiers de synchro, diagnostics) : créé une fois puis conservé."""
        value = self.get_local_setting("origin_id")
        if not value:
            value = uuid.uuid4().hex[:8]
            try:
                self.set_local_setting("origin_id", value)
            except OSError:
                pass
        return value

    def get_settings(self):
        """Paramètres locaux exposés au frontend."""
        return {**{k: v for k, v in self._local_settings_cache.items() if k != "origin_id"}, "sync_dir": self.sync_dir}

    def save_settings(self, new_config):
        """Valide et sauvegarde le dossier de synchronisation + le reste des réglages locaux."""
        new_sync_dir = new_config.get("sync_dir", self.sync_dir)
        path_changed = os.path.normcase(os.path.abspath(new_sync_dir)) != os.path.normcase(os.path.abspath(self.sync_dir))
        try:
            os.makedirs(new_sync_dir, exist_ok=True)
        except Exception as e:
            print(f"[Settings] Dossier de synchronisation inaccessible : {e}")
            return {"success": False, "error": t("err.syncFolderUnreachable", detail=str(e))}
        merged_local = {**self._local_settings_cache, **new_config}
        try:
            self._atomic_write_json(self.config_file, merged_local)
            self.sync_dir = new_sync_dir
            self._local_settings_cache = merged_local
            return {"success": True, "path_changed": path_changed}
        except Exception as e:
            print(f"[Settings] Erreur sauvegarde settings locaux : {e}")
            return {"success": False, "error": t("err.settingsSaveFailed", detail=str(e))}

    @staticmethod
    def _atomic_write_json(path, data, **json_kwargs):
        """Écrit `data` en JSON de façon atomique (fichier temporaire puis remplacement)."""
        tmp_path = path + ".tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, **json_kwargs)
            os.replace(tmp_path, path)
        except Exception:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
