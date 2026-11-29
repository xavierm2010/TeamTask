"""
Modèles de configuration : la structure d'un espace de travail (listes, champs, identifiants, modules)
sans AUCUNE donnée ni liste d'administrateurs, exportable en JSON et réimportable ailleurs.

- `export_template` : photographie portable du schéma courant ;
- `builtin_templates` : modèles livrés avec l'application (dossier config/templates/) ;
- `plan` : transforme un modèle en OPÉRATIONS d'administration (mode « fusion » : on ajoute ce qui manque,
  on ne modifie ni ne supprime jamais rien d'existant) ;
- mode « remplacement » : uniquement tant qu'aucun enregistrement n'existe (rien à perdre).
"""

import copy
import json

from teamtask.core.errors import SchemaError
from teamtask.core.paths import resource_path
from teamtask.schema.model import SCHEMA_FORMAT, Schema

TEMPLATE_KIND = "teamtask-template"
TEMPLATE_VERSION = 1
MAX_TEMPLATE_BYTES = 1_000_000


def export_template(schema, name="", description=""):
    data = schema.to_dict()
    settings = {k: copy.deepcopy(v) for k, v in schema.settings.items() if k != "admins"}   # jamais de noms d'utilisateurs
    return {"kind": TEMPLATE_KIND, "version": TEMPLATE_VERSION, "name": name, "description": description,
            "config": {"optionsets": data["optionsets"], "entities": data["entities"], "settings": settings}}


def _as_schema(template, base):
    """Valide un modèle en entier en le transformant en schéma (mêmes règles que n'importe quelle configuration)."""
    if not isinstance(template, dict) or template.get("kind") != TEMPLATE_KIND:
        raise SchemaError("err.template.invalid", detail="not a TeamTask template")
    if template.get("version") != TEMPLATE_VERSION:
        raise SchemaError("err.template.invalid", detail=f"unsupported template version {template.get('version')!r}")
    config = template.get("config")
    if not isinstance(config, dict):
        raise SchemaError("err.template.invalid", detail="missing config")
    settings = {k: v for k, v in (config.get("settings") or {}).items() if k != "admins"}
    admins = base.settings.get("admins") if base is not None else None
    if admins:
        settings["admins"] = list(admins)
    data = {"format": SCHEMA_FORMAT, "revision": base.revision if base is not None else 1, "updated_at": "",
            "settings": settings, "optionsets": config.get("optionsets") or [], "entities": config.get("entities") or {}}
    return Schema.from_dict(copy.deepcopy(data))


def parse_template(text_or_dict):
    if isinstance(text_or_dict, (str, bytes)):
        if len(text_or_dict) > MAX_TEMPLATE_BYTES:
            raise SchemaError("err.template.invalid", detail="file too large")
        try:
            return json.loads(text_or_dict)
        except ValueError as e:
            raise SchemaError("err.template.invalid", detail=f"not valid JSON ({e})")
    return text_or_dict


def builtin_templates():
    folder = resource_path("config/templates")
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            template = json.loads(path.read_text(encoding="utf-8"))
            _as_schema(template, None)
        except (OSError, ValueError, SchemaError) as e:
            print(f"[Templates] {path.name} ignoré : {e}")
            continue
        found.append({"id": path.stem, "name": template.get("name", path.stem),
                      "description": template.get("description", ""), "template": template})
    return found


def plan(schema, template):
    """Opérations d'administration d'une FUSION + éléments ignorés (déjà présents ou non importables)."""
    wanted = _as_schema(template, schema)
    operations, skipped = [], []
    for set_id, source in wanted.optionsets.items():
        existing = schema.optionsets.get(set_id)
        if existing is None:
            operations.append({"op": "add_optionset", "set_id": set_id, "label": source.label, "options": [
                {"id": o.id, "label": o.label, "active": o.active, "semantic": o.semantic, "attrs": o.attrs}
                for o in source.options]})
            continue
        for option in source.options:
            if existing.get(option.id) is None:
                # une liste n'a qu'une option « initiale » et une « finale » : celles de l'existant priment
                semantic = option.semantic if option.semantic is None or not existing.with_semantic(option.semantic) else None
                operations.append({"op": "add_option", "set_id": set_id, "label": option.label, "id": option.id,
                                   "active": option.active, "semantic": semantic, "attrs": option.attrs})
    for key, source in wanted.entities.items():
        current = schema.entities.get(key)
        if current is None:
            skipped.append({"kind": "entity", "key": key})          # on ne crée pas d'entité par fusion
            continue
        for field in source.fields:
            if field.archived:
                continue
            if current.field(field.key, include_archived=True) is not None:
                skipped.append({"kind": "field", "entity": key, "key": field.key})
                continue
            if field.role and current.by_role(field.role) is not None:
                skipped.append({"kind": "field", "entity": key, "key": field.key, "reason": "role"})
                continue
            definition = {k: copy.deepcopy(v) for k, v in {
                "key": field.key, "label": field.label, "type": field.type, "required": field.required,
                "default": field.default, "optionset": field.optionset, "params": field.params,
                "visibility": field.visibility, "editable": field.editable, "filterable": field.filterable,
                "searchable": field.searchable, "sortable": field.sortable, "role": field.role}.items()}
            operations.append({"op": "add_field", "entity": key, "definition": definition})
    return {"operations": operations, "skipped": skipped}


def replacement_schema(schema, template):
    """Schéma issu du modèle (les administrateurs actuels sont conservés)."""
    return _as_schema(template, schema)
