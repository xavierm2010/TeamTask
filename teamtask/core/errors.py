"""
Exceptions de l'application.

Toutes portent un CODE de message et des paramètres ; le texte affiché est traduit
(core.i18n) au moment où l'exception est convertie en chaîne. Elles traversent
pywebview jusqu'au JS sous forme de promesse rejetée avec `.message` : les
try/catch autour de chaque action côté interface les affichent via showToast().
"""

from teamtask.core.i18n import t


class TeamTaskError(Exception):
    def __init__(self, code, **params):
        super().__init__(code)
        self.code = code
        self.params = params

    def __str__(self):
        return t(self.code, **self.params)


class DatabaseWriteError(TeamTaskError):
    """
    Levée par Database.execute(..., strict=True) quand une écriture SQL échoue sur
    une action de l'utilisateur courant (sans cela l'échec était avalé et l'UI
    affichait un succès alors que rien n'avait été enregistré).
    """


class BusinessRuleError(TeamTaskError):
    """Une action demandée viole une règle métier (ex. planifier une activité sur une absence)."""


class SyncConnectionError(TeamTaskError):
    """Le dossier de synchronisation n'est plus accessible au moment d'une action d'écriture."""


class SyncWriteError(TeamTaskError):
    """
    L'écriture du fichier de synchronisation a échoué alors que l'écriture locale a
    réussi : la donnée existe localement mais reste invisible des autres postes.
    """


class SchemaError(TeamTaskError):
    """Définition de schéma invalide ou opération de configuration interdite."""


class SchemaConflictError(SchemaError):
    """La configuration partagée a été modifiée par quelqu'un d'autre depuis son chargement."""


class SchemaTooNewError(SchemaError):
    """Le format des données partagées est plus récent que ce que cette application sait lire."""


class ValidationError(TeamTaskError):
    """
    Valeurs d'un enregistrement refusées. `errors` = liste de {field, code, params} (un
    élément par champ fautif) ; le texte affiché les rassemble, traduits.
    """

    def __init__(self, errors):
        super().__init__("err.validation", detail="")
        self.errors = errors

    def __str__(self):
        return "\n".join(t(e["code"], **e["params"]) for e in self.errors)


class FilterError(TeamTaskError):
    """Filtre, recherche ou tri demandé sur un champ inconnu ou non pris en charge."""
