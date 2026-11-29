"""Module Planning : tâches en lignes, activités en créneaux (rôles `start` / `end` / `category` / `label`)."""

from teamtask.modules.roles import ACTIVITY, PERSON, TASK, as_list, field_with_role, role_keys
from teamtask.modules.settings import enabled as module_enabled
from teamtask.schema.model import localize


class PlanningModule:
    def __init__(self, workspace):
        self.ws = workspace

    def enabled(self, schema=None):
        return module_enabled(schema or self.ws.schema(), "planning")

    def _option(self, schema, field, option_id):
        return schema.optionset(field.optionset).get(option_id) if field and field.optionset and option_id else None

    def scheduler_data(self, filters=None, search=None, sort=None, language="en"):
        schema = self.ws.schema()
        if not self.enabled(schema):
            return {"resources": [], "events": []}
        tasks = self.ws.records.list(schema, TASK, filters=filters, search=search,
                                     sort=sort or [("created_at", "asc")], language=language)
        title_key = field_with_role(schema, TASK, "title").key
        visible = {t["id"] for t in tasks}
        resources = [{"id": t["id"], "name": " - ".join(x for x in (t["display_id"], t["data"].get(title_key)) if x)}
                     for t in tasks]
        keys = role_keys(schema, ACTIVITY, "start", "end", "category", "label", "load")
        category = field_with_role(schema, ACTIVITY, "category")
        events = []
        for a in self.ws.records.list(schema, ACTIVITY, sort=[(keys["start"], "asc")]):
            if a["parent_id"] not in visible:
                continue
            option = self._option(schema, category, a["data"].get(keys["category"]) if keys["category"] else None)
            kind = localize(option.label, language) if option else ""
            extra = a["data"].get(keys["label"], "") if keys["label"] else ""
            events.append({"id": a["id"], "resource": a["parent_id"], "text": f"{kind} - {extra}" if kind and extra else (kind or extra),
                           "start": a["data"].get(keys["start"]), "end": a["data"].get(keys["end"]),
                           "color": (option.attrs.get("color") if option else "") or "",
                           "category": a["data"].get(keys["category"]) if keys["category"] else None})
        return {"resources": resources, "events": events}


class WorkloadSource:
    """Alimente le calcul de charge à partir des rôles du schéma (aucun nom de champ ici)."""

    def __init__(self, workspace):
        self.ws = workspace

    def _names(self, schema):
        title = field_with_role(schema, PERSON, "title")
        return {p["id"]: p["data"].get(title.key, "") for p in self.ws.records.list(schema, PERSON, include_deleted=True)}

    def charge_by_type(self):
        """{identifiant d'option de catégorie: charge standard en %} (attribut `load` des options)."""
        schema = self.ws.schema()
        category = field_with_role(schema, ACTIVITY, "category")
        if not category or not category.optionset:
            return {}
        return {o.id: int(o.attrs.get("load", 0) or 0) for o in schema.optionset(category.optionset).options}

    def active_people(self):
        schema = self.ws.schema()
        active = field_with_role(schema, PERSON, "active")
        title = field_with_role(schema, PERSON, "title")
        return [p["data"].get(title.key, "") for p in self.ws.records.list(schema, PERSON)
                if active is None or p["data"].get(active.key, True)]

    def activities(self):
        """Une entrée par (activité, personne responsable) ; sans responsable : person = None."""
        schema = self.ws.schema()
        keys = role_keys(schema, ACTIVITY, "start", "end", "load", "category")
        if not keys["start"]:
            return []
        resource = field_with_role(schema, TASK, "resource")
        names = self._names(schema)
        assignees = {t["id"]: as_list(t["data"].get(resource.key)) if resource else []
                     for t in self.ws.records.list(schema, TASK)}
        result = []
        for a in self.ws.records.list(schema, ACTIVITY):
            base = {"category": a["data"].get(keys["category"]) if keys["category"] else None, "start": a["data"].get(keys["start"]),
                    "end": a["data"].get(keys["end"]), "load": a["data"].get(keys["load"]) if keys["load"] else None}
            people = assignees.get(a["parent_id"]) or [None]
            for pid in people:
                result.append({**base, "person": names.get(pid) if pid else None})
        return result
