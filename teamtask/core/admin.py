"""Module core.admin."""

import functools

from teamtask.core.config import env_flag
from teamtask.core.errors import BusinessRuleError


def is_admin_mode():
    """
    Mode administrateur : activé par la variable d'environnement TEAMTASK_ADMIN
    (lue à chaque appel). C'est un confort (masquer des actions destructrices),
    PAS une sécurité : sans serveur, la vraie protection est celle des droits
    d'accès sur le dossier de synchronisation partagé.
    """
    return env_flag("TEAMTASK_ADMIN")


def require_admin(method):
    """Décorateur : réserve une méthode de la façade Api aux administrateurs (`self.is_admin()`)."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if not self.is_admin():
            raise BusinessRuleError("err.adminRequired")
        return method(self, *args, **kwargs)
    return wrapper
