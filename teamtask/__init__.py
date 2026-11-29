"""
TeamTask — gestion de tâches et d'activités, sans serveur.

Architecture (du bas vers le haut) :

  core/      config, chemins, erreurs, i18n, paramètres locaux, espace de travail
  schema/    moteur de schéma : champs dynamiques, listes, validation, filtres, identifiants, stockage
  services/  ce que fait l'interface (enregistrements, administration du schéma), piloté par le schéma
  modules/   planning, absences, charge : ils ne connaissent que des RÔLES de champs
  sync/      synchronisation par fichiers partagés (protocole v2), compteurs partagés
  api.py     façade exposée au JavaScript — ne contient AUCUNE logique, seulement de la délégation

Deux notions de version distinctes (ne pas les confondre) :
  __version__              version de l'application (semver)
  SCHEMA_FORMAT            version du format des données partagées (schema/model.py) : un poste plus ancien
                           que ce format refuse d'écrire
"""

__version__ = "1.0.0"
