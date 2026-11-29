"""Validation des valeurs d'un enregistrement contre le schéma."""

from datetime import datetime

from teamtask.core.errors import SchemaError, ValidationError
from teamtask.schema.model import localize
from teamtask.schema.types import FieldValueError, get_type

MISSING = object()


class Context:
    """Ce dont les types ont besoin pour valider / afficher : le schéma, la langue, l'annuaire."""

    def __init__(self, schema, people=None, language="en"):
        self.schema = schema
        self.language = language
        self._people = people

    def label(self, value):
        return localize(value, self.language)

    def person_exists(self, person_id):
        return isinstance(person_id, str) and self._people is not None and self._people.get(person_id) is not None

    def person_name(self, person_id):
        record = self._people.get(person_id) if self._people is not None and isinstance(person_id, str) else None
        if not record:
            return None
        title = self.schema.entity("person").by_role("title")
        return record["data"].get(title.key)

    def people_matching(self, needle):
        return self._people.search(needle) if self._people is not None else []


def _error(ctx, field, code, **params):
    return {"field": field.key if hasattr(field, "key") else field, "code": code,
            "params": {"field": ctx.label(field.label) if hasattr(field, "label") else field, **params}}


def validate_values(ctx, entity_schema, values, mode="create", now=None):
    """Valide un enregistrement complet (création) : défauts appliqués, obligatoires exigés."""
    now = now or datetime.now()
    errors, out = [], {}
    known = {f.key for f in entity_schema.active_fields()}
    for key in values:
        if key not in known:
            errors.append({"field": key, "code": "err.schema.unknownField", "params": {"field": key}})
    for field in entity_schema.active_fields():
        ftype = get_type(field.type)
        raw = values.get(field.key, MISSING)
        if raw is MISSING:
            default = ftype.default_value(field, now)
            raw = MISSING if default is None else default
        if raw is MISSING or ftype.is_empty(raw):
            if field.required:
                errors.append(_error(ctx, field, "err.field.required"))
            continue
        try:
            value = ftype.validate(raw, field, ctx)
        except FieldValueError as e:
            errors.append(_error(ctx, field, e.code, **e.params))
            continue
        if ftype.is_empty(value):
            if field.required:
                errors.append(_error(ctx, field, "err.field.required"))
            continue
        out[field.key] = value
    if errors:
        raise ValidationError(errors)
    return out


def validate_changes(ctx, entity_schema, current, changes, enforce_editable=True):
    """
    Valide une modification partielle. Retourne {clé: nouvelle valeur ou None (effacée)} limité
    aux valeurs qui changent réellement. Les champs non touchés ne sont JAMAIS revalidés : un
    champ rendu obligatoire (ou une option désactivée) après coup ne bloque pas l'édition d'une
    tâche existante.
    """
    errors, out = [], {}
    for key, raw in changes.items():
        field = entity_schema.field(key)
        if field is None:
            errors.append({"field": key, "code": "err.schema.unknownField", "params": {"field": key}})
            continue
        ftype = get_type(field.type)
        old = current.get(key)
        if raw == old and raw is not None:
            continue                                   # inchangé (formulaires qui renvoient tout)
        if ftype.is_empty(raw):
            if old is None:
                continue
            if enforce_editable and not field.editable:
                errors.append(_error(ctx, field, "err.field.notEditable"))
            elif field.required:
                errors.append(_error(ctx, field, "err.field.required"))
            else:
                out[key] = None
            continue
        try:
            value = ftype.validate(raw, field, ctx)
        except FieldValueError as e:
            errors.append(_error(ctx, field, e.code, **e.params))
            continue
        if ftype.is_empty(value):
            if field.required:
                errors.append(_error(ctx, field, "err.field.required"))
            elif old is not None:
                out[key] = None
            continue
        if value == old:
            continue
        if enforce_editable and not field.editable:
            errors.append(_error(ctx, field, "err.field.notEditable"))
            continue
        out[key] = value
    if errors:
        raise ValidationError(errors)
    return out


def check_default(schema, entity_schema, field):
    """Vérifie, à la définition du schéma, que la valeur par défaut d'un champ est acceptable."""
    ftype = get_type(field.type)
    if field.type in ("date", "datetime") and field.default in ("@today", "@now"):
        return
    if field.type == "person":
        raise SchemaError("err.schema.invalid", detail=f"{field.key}: a person field cannot have a default")
    ctx = Context(schema)
    try:
        ftype.validate(field.default, field, ctx)
    except FieldValueError as e:
        raise SchemaError("err.schema.invalid", detail=f"{field.key}: invalid default ({e.code})")
