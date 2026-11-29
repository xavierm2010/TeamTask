"""Résolution des chemins — aucun chemin ne dépend du dossier courant."""

import os
import sys
from pathlib import Path

APP_NAME = "TeamTask"


def project_root() -> Path:
    """Racine des ressources embarquées (gui/, locales/) : dossier de PyInstaller ou du dépôt."""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def resource_path(relative_path) -> Path:
    return project_root() / relative_path


def app_dir() -> Path:
    """
    Dossier « portable » des données : celui de l'exécutable une fois TeamTask empaqueté
    (PyInstaller), sinon le sous-dossier `data/` du dépôt (ignoré par Git).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return project_root() / "data"


def is_writable_dir(path) -> bool:
    """Vrai si on peut écrire dans `path` (ou le créer). N'a aucun effet de bord."""
    path = Path(path)
    probe = path
    while not probe.exists():
        if probe.parent == probe:
            return False
        probe = probe.parent
    return probe.is_dir() and os.access(probe, os.W_OK | os.X_OK)


def default_data_dir() -> Path:
    """
    Dossier de données par défaut : à côté de l'exécutable (mode portable).
    Si ce dossier n'est pas accessible en écriture (ex. installation dans Program Files),
    repli sur le dossier de données de l'utilisateur.
    """
    portable = app_dir()
    return portable if is_writable_dir(portable) else default_user_data_dir()


# Fichiers que l'application lit au démarrage : à embarquer dans l'exécutable (voir teamtask.spec).
REQUIRED_RESOURCES = ("gui/index.html", "locales/en.json", "config/default_schema.json")


def missing_resources():
    return [r for r in REQUIRED_RESOURCES if not resource_path(r).is_file()]


def default_user_data_dir() -> Path:
    """Dossier de données par utilisateur du système (repli)."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_NAME.lower()
