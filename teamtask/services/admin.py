"""
Administration du schéma pour l'interface : une liste d'OPÉRATIONS (JSON) est appliquée à une copie du
schéma. `preview` renvoie l'impact (« N enregistrements concernés ») sans rien écrire ; `apply` valide
tout ou rien (révision vérifiée, migrations de données et schéma dans la même transaction).
"""

import json

from teamtask.core.errors import SchemaError
from teamtask.schema.editor import SchemaEditor
from teamtask.services import templates

# Opérations autorisées -> noms d'arguments acceptés (liste blanche : aucun appel dynamique non contrôlé).
OPERATIONS = {
    "add_optionset": ("set_id", "label", "options"), "rename_optionset": ("set_id", "label"),
    "remove_optionset": ("set_id",), "add_option": ("set_id", "label", "id", "active", "semantic", "attrs"),
    "rename_option": ("set_id", "option_id", "label"), "set_option_attrs": ("set_id", "option_id", "attrs"),
    "set_option_semantic": ("set_id", "option_id", "semantic"), "set_option_active": ("set_id", "option_id", "active"),
    "reorder_options": ("set_id", "ordered_ids"), "remove_option": ("set_id", "option_id"),
    "merge_options": ("set_id", "from_id", "into_id"),
    "add_field": ("entity", "definition"), "update_field": ("entity", "field_key", "changes"),
    "change_type": ("entity", "key", "new_type", "params"), "change_optionset": ("entity", "key", "optionset_id"),
    "archive_field": ("entity", "key"),
    "restore_field": ("entity", "key"), "purge_field": ("entity", "key"), "reorder_fields": ("entity", "ordered_keys"),
    "set_id_config": ("entity", "template", "scope", "recalculate_on_change"), "set_settings": ("settings",),
}


class AdminService:
    def __init__(self, workspace):
        self.ws = workspace

    def _editor(self, base_revision, operations):
        schema = self.ws.schema(force=True)
        editor = SchemaEditor(schema, self.ws.records)
        if base_revision is not None and base_revision != schema.revision:
            from teamtask.core.errors import SchemaConflictError
            raise SchemaConflictError("err.schema.conflict", current=schema.revision, expected=base_revision)
        for operation in operations or []:
            self._run(editor, operation)
        return editor

    @staticmethod
    def _run(editor, operation):
        if not isinstance(operation, dict) or operation.get("op") not in OPERATIONS:
            raise SchemaError("err.schema.invalid", detail=f"unknown operation {operation.get('op') if isinstance(operation, dict) else operation!r}")
        name = operation["op"]
        args = {k: v for k, v in operation.items() if k != "op"}
        unknown = set(args) - set(OPERATIONS[name])
        if unknown:
            raise SchemaError("err.schema.invalid", detail=f"{name}: unexpected argument(s) {sorted(unknown)}")
        try:
            if name == "update_field":
                editor.update_field(args["entity"], args["field_key"], **(args.get("changes") or {}))
            elif name == "set_id_config":
                kwargs = {k: v for k, v in args.items() if k != "entity"}
                editor.set_id_config(args["entity"], **kwargs)
            else:
                getattr(editor, name)(**args)
        except TypeError as e:                      # argument manquant ou de mauvais type
            raise SchemaError("err.schema.invalid", detail=f"{name}: {e}")

    def preview(self, base_revision, operations):
        """Aperçu SANS écriture : l'impact de chaque opération (échoue si une opération est invalide)."""
        editor = self._editor(base_revision, operations)
        return {"impact": editor.impact, "revision": editor.base_revision}

    def apply(self, base_revision, operations):
        editor = self._editor(base_revision, operations)
        new = self.ws.schema_store.commit(editor)
        self.ws.schema(force=True)
        return {"impact": editor.impact, "revision": new.revision}

    def history(self):
        store = self.ws.schema_store
        entries = []
        for revision, path in store.history():
            try:
                updated = json.loads(path.read_text(encoding="utf-8")).get("updated_at", "")
            except (OSError, ValueError):
                updated = ""
            entries.append({"revision": revision, "updated_at": updated})
        current = self.ws.schema(force=True)
        entries.append({"revision": current.revision, "updated_at": current.updated_at, "current": True})
        return sorted(entries, key=lambda e: -e["revision"])

    def restore(self, revision, expected_revision):
        new = self.ws.schema_store.restore(revision, expected_revision)
        self.ws.schema(force=True)
        return {"revision": new.revision}

    def regenerate_display_ids(self, entity):
        return self.ws.records.regenerate_display_ids(self.ws.schema(force=True), entity)

    # ---------- modèles de configuration ----------
    def template_export(self, name="", description=""):
        return templates.export_template(self.ws.schema(force=True), name, description)

    def template_builtin(self):
        return [{"id": t["id"], "name": t["name"], "description": t["description"]} for t in templates.builtin_templates()]

    def template_load_builtin(self, template_id):
        for entry in templates.builtin_templates():
            if entry["id"] == template_id:
                return entry["template"]
        raise SchemaError("err.template.unknown", template=str(template_id))

    def template_plan(self, template):
        """Aperçu d'une fusion : opérations, éléments ignorés, et possibilité de remplacer (espace vide)."""
        template = templates.parse_template(template)
        schema = self.ws.schema(force=True)
        result = templates.plan(schema, template)
        preview = self.preview(schema.revision, result["operations"]) if result["operations"] else {"impact": [], "revision": schema.revision}
        return {**result, "revision": schema.revision, "impact": preview["impact"],
                "can_replace": self.ws.records.count_all() == 0, "name": template.get("name", "")}

    def template_apply(self, template, mode, base_revision):
        template = templates.parse_template(template)
        schema = self.ws.schema(force=True)
        if mode == "merge":
            result = templates.plan(schema, template)
            applied = self.apply(base_revision, result["operations"]) if result["operations"] else {"impact": [], "revision": schema.revision}
            return {**applied, "mode": mode, "added": len(result["operations"]), "skipped": result["skipped"]}
        if mode != "replace":
            raise SchemaError("err.schema.invalid", detail=f"unknown mode {mode!r}")
        if self.ws.records.count_all():
            raise SchemaError("err.template.replaceNotEmpty")
        if base_revision is not None and base_revision != schema.revision:
            from teamtask.core.errors import SchemaConflictError
            raise SchemaConflictError("err.schema.conflict", current=schema.revision, expected=base_revision)
        editor = SchemaEditor(schema, self.ws.records)
        editor.schema = templates.replacement_schema(schema, template)
        new = self.ws.schema_store.commit(editor)
        self.ws.schema(force=True)
        return {"impact": [], "revision": new.revision, "mode": mode, "added": 0, "skipped": []}
