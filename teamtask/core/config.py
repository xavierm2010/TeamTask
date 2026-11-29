"""
Configuration centralisée de l'application : seul endroit qui lit l'environnement
pour les chemins et les options de démarrage.

Priorité (le dernier gagne) : défauts du code < paramètres locaux de l'utilisateur
(settings.json) < variables d'environnement TEAMTASK_*.

Variables d'environnement :
  TEAMTASK_DATA_DIR   dossier de données (cache SQLite, settings.json, SYNC_DATA par défaut).
                      Par défaut : le dossier de l'exécutable (mode portable) ; repli sur le
                      dossier de données de l'utilisateur s'il n'est pas accessible en écriture.
  TEAMTASK_SYNC_DIR   dossier de synchronisation partagé (prioritaire sur le réglage enregistré)
  TEAMTASK_LANG       langue de l'interface (ex. "en", "fr")
  TEAMTASK_ADMIN      "1" pour activer les actions d'administration
  TEAMTASK_DEBUG      "1" pour activer les outils de débogage de la fenêtre
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from teamtask.core.paths import default_data_dir

TRUTHY = ("1", "true", "yes", "on")


def env_flag(name, environ=None) -> bool:
    environ = os.environ if environ is None else environ
    return environ.get(name, "").strip().lower() in TRUTHY


@dataclass(frozen=True)
class AppConfig:
    data_dir: Path
    sync_dir_override: Optional[str] = None
    language: Optional[str] = None
    debug: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "teamtask.db"

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    @property
    def default_sync_dir(self) -> Path:
        return self.data_dir / "SYNC_DATA"

    def ensure_dirs(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, environ=None) -> "AppConfig":
        environ = os.environ if environ is None else environ
        data_dir = environ.get("TEAMTASK_DATA_DIR", "").strip()
        return cls(
            data_dir=Path(data_dir).expanduser() if data_dir else default_data_dir(),
            sync_dir_override=environ.get("TEAMTASK_SYNC_DIR", "").strip() or None,
            language=environ.get("TEAMTASK_LANG", "").strip() or None,
            debug=env_flag("TEAMTASK_DEBUG", environ),
        )

    @classmethod
    def for_data_dir(cls, data_dir, **kwargs) -> "AppConfig":
        """Config explicite, indépendante de l'environnement (tests, embarquement)."""
        return cls(data_dir=Path(data_dir), **kwargs)
