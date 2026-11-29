"""Modèle du schéma : champs, listes d'options, entités, et leur validation structurelle."""

import copy
import re
from dataclasses import dataclass, field as dc_field
from typing import Optional

from teamtask.core.errors import SchemaError

SCHEMA_FORMAT = 2                      # version du format de données partagé (voir SchemaStore)
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,39}$")
RESERVED_KEYS = frozenset({"id", "entity", "parent_id", "seq", "display_id",
                           "created_at", "updated_at", "deleted_at", "data"})
# Rôles : liens sémantiques entre un champ et un module (planning, charge...). Un champ actif
# par rôle et par entité au maximum.
ROLES = frozenset({"title", "status", "resource", "start", "end", "load", "active", "category", "label"})
SEMANTICS = (None, "initial", "final")
DEFAULT_VISIBILITY = {"list": True, "create": True, "detail": True}
REQUIRED_ENTITIES = ("task", "person")          # le moteur en dépend (titre, champ « personne »)


def localize(value, language="en"):
    """Texte libellé : chaîne simple, ou {"en": ..., "fr": ...} (repli : en, puis première valeur)."""
    if isinstance(value, dict):
        for code in (language, language.split("-")[0], "en"):
            if value.get(code):
                return value[code]
        return next(iter(value.values()), "") if value else ""
    return value or ""


def _check_label(value, what):
    ok = (isinstance(value, str) and value.strip()) or (
        isinstance(value, dict) and value and all(isinstance(k, str) and isinstance(v, str) and v.strip()
                                                  for k, v in value.items()))
    if not ok:
        raise SchemaError("err.schema.invalid", detail=f"{what}: label required")


@dataclass
class Option:
    id: str
    label: object
    active: bool = True
    semantic: Optional[str] = None
    attrs: dict = dc_field(default_factory=dict)


@dataclass
class OptionSet:
    id: str
    label: object
    options: list = dc_field(default_factory=list)

    def get(self, option_id):
        return next((o for o in self.options if o.id == option_id), None)

    def active_ids(self):
        return [o.id for o in self.options if o.active]

    def with_semantic(self, semantic):
        return [o for o in self.options if o.semantic == semantic and o.active]


@dataclass
class FieldDef:
    key: str
    label: object
    type: str
    required: bool = False
    default: object = None
    optionset: Optional[str] = None
    params: dict = dc_field(default_factory=dict)
    visibility: dict = dc_field(default_factory=lambda: dict(DEFAULT_VISIBILITY))
    editable: bool = True
    filterable: bool = True
    searchable: bool = False
    sortable: bool = True
    role: Optional[str] = None
    archived: bool = False
    order: int = 0


@dataclass
class IdConfig:
    template: Optional[str] = None          # ex. "TASK-{seq:5}" ; None = pas d'identifiant affiché
    scope: str = "global"                   # global | year | field:<clé>
    recalculate_on_change: bool = False


@dataclass
class EntitySchema:
    key: str
    label: object
    fields: list = dc_field(default_factory=list)
    id: IdConfig = dc_field(default_factory=IdConfig)

    def field(self, key, include_archived=False):
        for f in self.fields:
            if f.key == key and (include_archived or not f.archived):
                return f
        return None

    def active_fields(self):
        return sorted((f for f in self.fields if not f.archived), key=lambda f: f.order)

    def by_role(self, role):
        return next((f for f in self.fields if f.role == role and not f.archived), None)


@dataclass
class Schema:
    format: int = SCHEMA_FORMAT
    revision: int = 1
    updated_at: str = ""
    optionsets: dict = dc_field(default_factory=dict)
    entities: dict = dc_field(default_factory=dict)
    settings: dict = dc_field(default_factory=dict)      # réglages partagés : administrateurs, paramètres de modules

    # ---- accès ----
    def entity(self, key):
        try:
            return self.entities[key]
        except KeyError:
            raise SchemaError("err.schema.unknownEntity", entity=key)

    def optionset(self, set_id):
        return self.optionsets.get(set_id)

    def fields_using_optionset(self, set_id):
        return [(e.key, f) for e in self.entities.values() for f in e.fields if f.optionset == set_id]

    # ---- (dé)sérialisation ----
    def to_dict(self):
        return {
            "format": self.format, "revision": self.revision, "updated_at": self.updated_at,
            "settings": self.settings,
            "optionsets": [
                {"id": s.id, "label": s.label, "options": [
                    {"id": o.id, "label": o.label, "active": o.active, "semantic": o.semantic, "attrs": o.attrs}
                    for o in s.options]} for s in self.optionsets.values()],
            "entities": {
                e.key: {"label": e.label,
                        "id": {"template": e.id.template, "scope": e.id.scope,
                               "recalculate_on_change": e.id.recalculate_on_change},
                        "fields": [
                            {"key": f.key, "label": f.label, "type": f.type, "required": f.required,
                             "default": f.default, "optionset": f.optionset, "params": f.params,
                             "visibility": f.visibility, "editable": f.editable, "filterable": f.filterable,
                             "searchable": f.searchable, "sortable": f.sortable, "role": f.role,
                             "archived": f.archived, "order": f.order} for f in e.fields]}
                for e in self.entities.values()},
        }

    @classmethod
    def from_dict(cls, data, validate=True):
        try:
            schema = cls(
                format=int(data.get("format", SCHEMA_FORMAT)), revision=int(data.get("revision", 1)),
                updated_at=data.get("updated_at", ""), settings=dict(data.get("settings") or {}),
                optionsets={s["id"]: OptionSet(s["id"], s["label"], [
                    Option(o["id"], o["label"], o.get("active", True), o.get("semantic"), dict(o.get("attrs") or {}))
                    for o in s.get("options", [])]) for s in data.get("optionsets", [])},
                entities={})
            for key, e in (data.get("entities") or {}).items():
                idc = e.get("id") or {}
                schema.entities[key] = EntitySchema(
                    key, e.get("label", key),
                    [FieldDef(
                        key=f["key"], label=f["label"], type=f["type"], required=f.get("required", False),
                        default=f.get("default"), optionset=f.get("optionset"), params=dict(f.get("params") or {}),
                        visibility={**DEFAULT_VISIBILITY, **(f.get("visibility") or {})},
                        editable=f.get("editable", True), filterable=f.get("filterable", True),
                        searchable=f.get("searchable", False), sortable=f.get("sortable", True),
                        role=f.get("role"), archived=f.get("archived", False), order=int(f.get("order", 0)))
                     for f in e.get("fields", [])],
                    IdConfig(idc.get("template"), idc.get("scope", "global"), bool(idc.get("recalculate_on_change"))))
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise SchemaError("err.schema.invalid", detail=f"malformed structure ({type(e).__name__}: {e})")
        if validate:
            schema.validate()
        return schema

    def copy(self):
        return Schema.from_dict(copy.deepcopy(self.to_dict()), validate=False)

    # ---- validation structurelle ----
    def validate(self):
        from teamtask.schema import display_id
        from teamtask.schema.types import get_type, known_types

        def bad(detail):
            raise SchemaError("err.schema.invalid", detail=detail)

        if self.revision < 1:
            bad("revision must be >= 1")
        from teamtask.modules.settings import validate_modules
        validate_modules(self.settings.get("modules"))
        admins = self.settings.get("admins", [])
        if not isinstance(admins, list) or any(not isinstance(a, str) or not a.strip() for a in admins):
            bad("settings.admins must be a list of user names")
        for s in self.optionsets.values():
            if not ID_RE.match(s.id):
                bad(f"list id {s.id!r}")
            _check_label(s.label, f"list {s.id}")
            seen = set()
            for o in s.options:
                if not ID_RE.match(o.id) or o.id in seen:
                    bad(f"option id {o.id!r} in list {s.id} (invalid or duplicated)")
                seen.add(o.id)
                _check_label(o.label, f"option {s.id}.{o.id}")
                if o.semantic not in SEMANTICS:
                    bad(f"option {s.id}.{o.id}: unknown semantic {o.semantic!r}")
            if len(s.with_semantic("initial")) > 1:
                bad(f"list {s.id}: more than one initial option")
        for key in REQUIRED_ENTITIES:
            if key not in self.entities:
                bad(f"entity {key!r} is required")
        for e in self.entities.values():
            if not KEY_RE.match(e.key):
                raise SchemaError("err.schema.keyInvalid", key=e.key)
            keys, roles = set(), {}
            for f in e.fields:
                if not KEY_RE.match(f.key) or f.key in RESERVED_KEYS:
                    raise SchemaError("err.schema.keyInvalid", key=f.key)
                if f.key in keys:
                    bad(f"{e.key}.{f.key}: duplicated key")
                keys.add(f.key)
                _check_label(f.label, f"{e.key}.{f.key}")
                if f.type not in known_types():
                    bad(f"{e.key}.{f.key}: unknown type {f.type!r}")
                ftype = get_type(f.type)
                ftype.check_definition(f, self)
                if f.role is not None:
                    if f.role not in ROLES:
                        bad(f"{e.key}.{f.key}: unknown role {f.role!r}")
                    if not f.archived:
                        if f.role in roles:
                            raise SchemaError("err.schema.roleTaken", role=f.role, field=roles[f.role])
                        roles[f.role] = f.key
            if e.key in REQUIRED_ENTITIES:
                title = e.by_role("title")
                if title is None or title.type != "short_text" or not title.required:
                    bad(f"entity {e.key}: an active required short_text field with role 'title' is needed")
            try:
                display_id.validate_config(e)
            except SchemaError:
                raise
        # les valeurs par défaut sont vérifiées après coup (elles dépendent des listes)
        from teamtask.schema.validation import check_default
        for e in self.entities.values():
            for f in e.fields:
                if f.default is not None:
                    check_default(self, e, f)
        return self
