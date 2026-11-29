"""Module Absences : indisponibilités des personnes et blocage de la planification sur ces périodes."""

from teamtask.core import i18n
from teamtask.core.errors import BusinessRuleError
from teamtask.modules.roles import ABSENCE, ACTIVITY, PERSON, TASK, as_list, field_with_role, role_keys
from teamtask.modules.settings import enabled as module_enabled


class AbsenceModule:
    def __init__(self, workspace):
        self.ws = workspace

    # ---------- disponibilité du module ----------
    def enabled(self, schema=None):
        return module_enabled(schema or self.ws.schema(), "absences")

    # ---------- lecture ----------
    def absences(self, person_id=None):
        """[{id, person, name, start, end}] triés par début. `person_id` limite à une personne."""
        schema = self.ws.schema()
        if not self.enabled(schema):
            return []
        keys = role_keys(schema, ABSENCE, "resource", "start", "end")
        filters = {keys["resource"]: {"in": [person_id]}} if person_id else None
        rows = self.ws.records.list(schema, ABSENCE, filters=filters, sort=[(keys["start"], "asc")])
        names = self._names(schema)
        result = []
        for row in rows:
            for pid in as_list(row["data"].get(keys["resource"])):
                result.append({"id": row["id"], "person": pid, "name": names.get(pid, ""),
                               "start": row["data"].get(keys["start"]), "end": row["data"].get(keys["end"])})
        return result

    def _names(self, schema):
        title = field_with_role(schema, PERSON, "title")
        return {p["id"]: p["data"].get(title.key, "") for p in
                self.ws.records.list(schema, PERSON, include_deleted=True)}

    def scheduler_data(self):
        """Planning des absences : une ligne par personne active (ou ayant une absence)."""
        schema = self.ws.schema()
        if not self.enabled(schema):
            return {"resources": [], "events": []}
        absences = self.absences()
        active_field = field_with_role(schema, PERSON, "active")
        active_key = active_field.key if active_field else None
        names = self._names(schema)
        people = {}
        for p in self.ws.records.list(schema, PERSON, sort=[("created_at", "asc")]):
            if active_key is None or p["data"].get(active_key, True):
                people[p["id"]] = names.get(p["id"], "")
        for a in absences:
            people.setdefault(a["person"], a["name"])
        text = i18n.t("workload.legend.leave")
        return {"resources": [{"id": pid, "name": name} for pid, name in sorted(people.items(), key=lambda kv: kv[1].casefold())],
                "events": [{"id": f"{a['id']}", "resource": a["person"], "text": text, "start": a["start"], "end": a["end"]}
                           for a in absences]}

    def find_conflict(self, person_ids, start, end, exclude_id=None):
        """Première absence qui chevauche STRICTEMENT [start, end[ pour l'une de ces personnes, ou None."""
        if not person_ids or not start or not end or not self.enabled():
            return None
        for absence in self.absences():
            if (absence["person"] in person_ids and absence["id"] != exclude_id
                    and absence["start"] < end and absence["end"] > start):
                return absence
        return None

    # ---------- garde-fou appelé par le service d'enregistrements ----------
    def guard(self, op, schema, entity, data, parent_id, record):
        """Refuse de planifier une activité sur l'absence de la personne responsable de sa tâche."""
        if entity != ACTIVITY or not self.enabled(schema):
            return
        keys = role_keys(schema, ACTIVITY, "start", "end")
        if not keys["start"] or not keys["end"]:
            return
        current = (record or {}).get("data", {})
        touches = any(k in data for k in (keys["start"], keys["end"])) or parent_id is not None
        if op == "update" and not touches:
            return
        start = data.get(keys["start"], current.get(keys["start"]))
        end = data.get(keys["end"], current.get(keys["end"]))
        parent = parent_id if parent_id is not None else (record or {}).get("parent_id")
        task = self.ws.records.get(parent) if parent else None
        resource = field_with_role(schema, TASK, "resource")
        if not task or not resource:
            return
        persons = as_list(task["data"].get(resource.key))
        conflict = self.find_conflict(persons, start, end)
        if conflict:
            raise BusinessRuleError("err.personOnLeave", person=conflict["name"])
