"""
Lien entre les modules et le schéma : les modules (planning, absences, charge) ne connaissent AUCUN nom de
champ, seulement des RÔLES (voir schema.model.ROLES). Les entités intégrées sont :

  task      ce qui est planifié (rôle `title` ; rôle `resource` = la ou les personnes responsables)
  activity  un créneau planifié sur une tâche (rôles `start`, `end`, `load`, `category`, `label`)
  absence   une indisponibilité d'une personne (rôles `resource`, `start`, `end`)
  person    l'annuaire (rôles `title` = nom, `active`)

Un module est actif quand le schéma fournit les rôles dont il a besoin : retirer le champ qui porte un rôle
requis (ou ne pas le définir) désactive proprement la fonctionnalité correspondante.
"""

TASK, ACTIVITY, ABSENCE, PERSON = "task", "activity", "absence", "person"


def field_with_role(schema, entity, role):
    """Le champ ACTIF de `entity` qui porte `role`, ou None (entité absente comprise)."""
    entity_schema = schema.entities.get(entity)
    return entity_schema.by_role(role) if entity_schema else None


def role_keys(schema, entity, *roles):
    """{rôle: clé du champ} ; None pour un rôle non défini."""
    return {role: (lambda f: f.key if f else None)(field_with_role(schema, entity, role)) for role in roles}


def as_list(value):
    """Valeur de champ personne (simple ou multiple) -> liste d'identifiants."""
    if value is None or value == "":
        return []
    return list(value) if isinstance(value, list) else [value]
