"""Module sync.connection."""

import functools
import os

from teamtask.core.errors import SyncConnectionError


def is_sync_dir_accessible(path):
    """
    Vérifie que le dossier de sync est réellement accessible, pas seulement
    "vu" par le système de fichiers. os.path.isdir() seul peut renvoyer un
    faux positif sur un montage réseau resté monté mais devenu injoignable :
    on force un vrai accès I/O (listdir) pour détecter une déconnexion.
    """
    try:
        os.listdir(path)
        return True
    except Exception:
        return False


def require_sync_connection(method):
    """
    Décorateur pour les méthodes de la façade Api qui déclenchent une action
    d'écriture (création, modification, suppression d'un enregistrement...).

    Vérifie que SYNC_DATA est toujours accessible AVANT l'action. Si le dossier a disparu,
    l'action est interrompue immédiatement et une SyncConnectionError remonte au JS -> toast d'erreur.
    """
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if not is_sync_dir_accessible(self.settings.sync_dir):
            raise SyncConnectionError("err.syncConnectionLost", path=self.settings.sync_dir)
        return method(self, *args, **kwargs)
    return wrapper
