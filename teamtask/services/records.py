"""
Service d'enregistrements : tout ce que l'interface fait sur les données, piloté par le schéma.

L'interface reçoit le schéma (`ui_schema`) et construit elle-même formulaires, listes et filtres ; ce service
ne contient aucun nom de champ. Les garde-fous des modules (ex. absences) s'exécutent avant l'écriture.
"""

from teamtask.core import i18n
from teamtask.core.errors import BusinessRuleError
from teamtask.modules.roles import field_with_role
from teamtask.modules.settings import DEFAULTS, available as module_available, module_settings
from teamtask.schema.model import ROLES, localize
from teamtask.schema.records import NO_CHANGE
from teamtask.schema.types import get_type, known_types
from teamtask.schema.validation import MISSING


class RecordService:
    def __init__(self, workspace):
        self.ws = workspace
        self.guards = []                    # callables(op, schema, entity, data, parent_id, record)

    # ---------- schéma pour l'interface ----------
    @staticmethod
    def _label(value, language):
        return localize(value, language)

    def ui_schema(self):
        language = i18n.get_language()
        schema = self.ws.schema()
        person_title = field_with_role(schema, "person", "title")
        active = field_with_role(schema, "person", "active")
        entities = {}
        for key, entity in schema.entities.items():
            fields = []
            for f in sorted(entity.fields, key=lambda f: f.order):
                ftype = get_type(f.type)
                fields.append({
                    "key": f.key, "label": self._label(f.label, language), "label_raw": f.label, "type": f.type,
                    "required": f.required, "default": f.default, "optionset": f.optionset, "params": f.params,
                    "visibility": f.visibility, "editable": f.editable, "filterable": f.filterable,
                    "searchable": f.searchable, "sortable": f.sortable, "role": f.role, "archived": f.archived,
                    "order": f.order, "is_list": ftype.is_list(f), "filter_widget": ftype.filter_widget,
                    "filter_ops": list(ftype.filter_ops)})
            entities[key] = {"label": self._label(entity.label, language), "label_raw": entity.label, "fields": fields,
                             "id": {"template": entity.id.template, "scope": entity.id.scope,
                                    "recalculate_on_change": entity.id.recalculate_on_change},
                             "has_display_id": entity.id.template is not None}
        optionsets = {sid: {"id": sid, "label": self._label(s.label, language), "label_raw": s.label,
                            "options": [{"id": o.id, "label": self._label(o.label, language), "label_raw": o.label,
                                         "active": o.active, "semantic": o.semantic, "attrs": o.attrs} for o in s.options]}
                      for sid, s in schema.optionsets.items()}
        people = [{"id": p["id"], "name": p["data"].get(person_title.key, ""),
                   "active": bool(p["data"].get(active.key, True)) if active else True}
                  for p in self.ws.records.list(schema, "person", sort=[(person_title.key, "asc")])]
        modules = {}
        for name in DEFAULTS:
            cfg = module_settings(schema, name)
            modules[name] = {"available": module_available(schema, name), "enabled": bool(cfg["enabled"]),
                             "title_raw": cfg["title"], "title": localize(cfg["title"], language) if cfg["title"] else None,
                             "params": {k: v for k, v in cfg.items() if k not in ("enabled", "title")}}
        return {"revision": schema.revision, "format": schema.format, "language": language, "roles": sorted(ROLES),
                "settings": schema.settings, "modules": modules, "entities": entities, "optionsets": optionsets, "people": people,
                "types": [{"name": n, "kind": get_type(n).kind, "filter_widget": get_type(n).filter_widget,
                           "needs_optionset": get_type(n).needs_optionset, "params": list(get_type(n).params_allowed)}
                          for n in known_types()]}

    # ---------- lecture ----------
    def list(self, entity, query=None):
        query = query or {}
        return self.ws.records.list(
            self.ws.schema(), entity, filters=query.get("filters"), search=query.get("search"),
            sort=[tuple(s) for s in query["sort"]] if query.get("sort") else None, parent_id=query.get("parent_id"),
            only_deleted=bool(query.get("deleted")), language=i18n.get_language())

    def get(self, record_id):
        record = self.ws.records.get(record_id)
        if record is None:
            raise BusinessRuleError("err.record.notFound", id=record_id)
        return record

    # ---------- écriture ----------
    def _guard(self, op, entity, data, parent_id, record):
        schema = self.ws.schema()
        for guard in self.guards:
            guard(op, schema, entity, data, parent_id, record)

    def create(self, entity, values, parent_id=None):
        self._guard("create", entity, values or {}, parent_id, None)
        return self.ws.records.create(self.ws.schema(), entity, values or {}, parent_id=parent_id,
                                      language=i18n.get_language())

    def update(self, record_id, changes, parent_id=MISSING):
        record = self.get(record_id)
        new_parent = None if parent_id is MISSING else parent_id
        self._guard("update", record["entity"], changes or {}, new_parent, record)
        return self.ws.records.update(self.ws.schema(), record_id, changes or {}, language=i18n.get_language(),
                                      parent_id=NO_CHANGE if parent_id is MISSING else parent_id)

    def delete(self, record_id):
        """Corbeille : l'enregistrement et ses enfants sont masqués, restaurables."""
        self.ws.records.soft_delete(record_id)
        return True

    def restore(self, record_id):
        self.ws.records.restore(record_id)
        return True

    def purge(self, record_id):
        self.ws.records.purge(record_id)
        return True

    # ---------- corbeille ----------
    def summary(self, schema, record):
        """Texte court identifiant un enregistrement (corbeille, messages) : id affiché + titre, ou personne/catégorie/dates."""
        language = i18n.get_language()
        entity = schema.entities.get(record["entity"])
        parts = [record["display_id"]] if record["display_id"] else []
        if entity:
            for role in ("title", "resource", "category", "start", "end"):
                field = entity.by_role(role)
                value = record["data"].get(field.key) if field else None
                if value in (None, "", []):
                    continue
                if field.type in ("select", "multiselect", "person"):
                    ctx = self.ws.records.context(schema, language)
                    value = get_type(field.type).display_text(value, field, ctx)
                parts.append(str(value))
                if role == "title":
                    break
        return " · ".join(parts) or record["id"][:8]

    def trash(self):
        schema = self.ws.schema()
        return [{"id": r["id"], "entity": r["entity"], "entity_label": localize(schema.entities[r["entity"]].label, i18n.get_language())
                 if r["entity"] in schema.entities else r["entity"],
                 "summary": self.summary(schema, r), "deleted_at": r["deleted_at"]} for r in self.ws.records.list_trash()]
