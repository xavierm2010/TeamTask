"""
Adaptateur de TEST : exprime des scénarios métier (filtres, congés, charge, synchronisation…) avec des clés et des
valeurs par libellé, au-dessus de l'API PUBLIQUE (create_record, update_record, list_records, get_planning_data…).

Il n'est pas livré : il permet d'écrire ces scénarios simplement tout en les faisant passer par le vrai chemin de
production (services, garde-fous, modules).
"""

from teamtask.core import i18n
from teamtask.core.errors import BusinessRuleError
from teamtask.schema.model import localize

FILTER_NO_TECHNICIEN = "__NONE__"
FILTER_STATUS_ACTIVE_ONLY = "__ACTIVE_ONLY__"
LISTS = {"Groupe": ("group", "group"), "Type": ("category", "category"), "Status": ("status", "status"),
         "Priorite": ("priority", "priority")}
TASK_FIELD = {"Desc": "title", "Groupe": "group", "Type": "category", "Status": "status", "Priorite": "priority",
              "Technicien": "assignee", "Avis": "review", "Ref_Externe": "external_ref", "Demandeur": "requester",
              "Info": "description", "Deadline": "due_date"}
ACTIVITY_FIELD = {"Type": "activity_type", "Ref": "reference", "Start_Date": "start_date", "End_Date": "end_date",
                  "Charge": "load"}
FINAL_NAMES = {"terminé", "termine", "done", "closed", "finished", "complete", "completed"}


def coerce_charge(value):
    """Charge saisie comme dans le formulaire : '' -> None, '35' -> 35 ; le reste est refusé."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = float(value)
        if number < 0 or number != int(number):
            raise ValueError(value)
        return int(number)
    except (TypeError, ValueError, OverflowError):
        raise BusinessRuleError("err.field.invalid", field="Charge", detail="integer expected")


def label_of(value):
    return localize(value, i18n.get_language())


class ScenarioFacade:
    """Façade de scénarios (libellés, clés courtes) ; tout le reste est délégué à la vraie Api."""

    def __init__(self, api):
        self._api = api

    def __getattr__(self, name):
        return getattr(self._api, name)

    @property
    def repo(self):
        return self

    @property
    def schema(self):
        return self._api.workspace.schema()

    # ---------- libellés <-> identifiants ----------
    def _label(self, optionset_id, option_id):
        option = self.schema.optionset(optionset_id).get(option_id) if option_id else None
        return label_of(option.label) if option else None

    def _option_id(self, optionset_id, label):
        if label in (None, ""):
            return None
        wanted = str(label).strip().casefold()
        for option in self.schema.optionset(optionset_id).options:
            names = [label_of(option.label)] + (list(option.label.values()) if isinstance(option.label, dict) else [])
            if any(n.casefold() == wanted for n in names):
                return option.id
        return None

    def _people(self):
        return self._api.list_records("person", {"sort": [["name", "asc"]]}) + \
            [r for r in self._api.list_records("person", {"deleted": True})]

    def _person_names(self):
        return {p["id"]: p["data"].get("name", "") for p in self._people()}

    def _person_id(self, name):
        return next((p["id"] for p in self._people() if p["data"].get("name") == name), None) if name else None

    # ---------- tâches ----------
    def _task(self, r, names):
        d = r["data"]
        return {"id": r["id"], "NumId": r["seq"], "DisplayId": r["display_id"], "Groupe": self._label("group", d.get("group")),
                "Type": self._label("category", d.get("category")), "Status": self._label("status", d.get("status")),
                "Priorite": self._label("priority", d.get("priority")), "Avis": d.get("review"),
                "Ref_Externe": d.get("external_ref"), "Desc": d.get("title"), "Demandeur": d.get("requester"),
                "Info": d.get("description"), "Deadline": d.get("due_date"),
                "Technicien": names.get(d["assignee"]) if d.get("assignee") else None}

    def _filters(self, filters):
        engine, names = {}, {v: k for k, v in self._person_names().items()}
        for legacy in ("Groupe", "Type", "Status", "Priorite", "Technicien"):
            values = (filters or {}).get(legacy)
            if not values:
                continue
            values = list(values) if isinstance(values, (list, tuple)) else [values]
            ids, empty = [], False
            for v in values:
                if legacy == "Technicien":
                    if v == FILTER_NO_TECHNICIEN:
                        empty = True
                    elif v in names:
                        ids.append(names[v])
                elif legacy == "Status" and v == FILTER_STATUS_ACTIVE_ONLY:
                    ids += [o.id for o in self.schema.optionset("status").options if o.semantic != "final"]
                    empty = True
                elif (oid := self._option_id(LISTS[legacy][1], v)):
                    ids.append(oid)
            if not ids and not empty:
                return None
            engine["assignee" if legacy == "Technicien" else LISTS[legacy][0]] = {"in": list(dict.fromkeys(ids)) + ([None] if empty else [])}
        return engine

    def get_tasks(self, filters=None):
        engine = self._filters(filters)
        if engine is None:
            return []
        names = self._person_names()
        return [self._task(r, names) for r in self._api.list_records("task", {"filters": engine, "sort": [["due_date", "asc"]]})]

    def add_task(self, Groupe, Desc, Deadline):
        values = {"title": Desc}
        if Groupe:
            oid = self._option_id("group", Groupe)
            if oid is None:
                raise BusinessRuleError("err.field.unknownOption", field="group")
            values["group"] = oid
        if Deadline:
            values["due_date"] = Deadline
        r = self._api.create_record("task", values)
        return {"id": r["id"], "NumId": r["seq"], "DisplayId": r["display_id"]}

    def _task_value(self, key, value):
        if key in LISTS:
            if value == "":
                return None
            oid = self._option_id(LISTS[key][1], value)
            if oid is None:
                raise BusinessRuleError("err.field.unknownOption", field=key)
            return oid
        if key == "Technicien":
            if value == "":
                return None
            pid = self._person_id(value)
            if pid is None:
                raise BusinessRuleError("err.field.unknownPerson", field=key)
            return pid
        return value

    def save_task_edit(self, tache):
        changes = {}
        for key, value in tache.items():
            if key in ("id", "NumId", "DisplayId", "action") or value is None:
                continue
            if key not in TASK_FIELD:
                raise BusinessRuleError("err.schema.unknownField", field=key)
            changes[TASK_FIELD[key]] = self._task_value(key, value)
        if not changes:
            return False
        self._api.update_record(tache["id"], changes)
        return True

    def delete_task(self, task_id):
        return self._api.delete_record(task_id)

    # ---------- activités ----------
    def _activity(self, r):
        d = r["data"]
        return {"id": r["id"], "Tache_id": r["parent_id"], "Type": self._label("activity_type", d.get("activity_type")),
                "Ref": d.get("reference"), "Start_Date": d.get("start_date"), "End_Date": d.get("end_date"), "Charge": d.get("load")}

    def get_activities(self):
        return [self._activity(r) for r in self._api.list_records("activity")]

    def get_scheduler_data(self, filters=None):
        engine = self._filters(filters)
        if engine is None:
            return {"resources": [], "events": []}
        return self._api.get_planning_data({"filters": engine, "sort": [["due_date", "asc"]]})

    def add_activity(self, a):
        values = {}
        for key, value in a.items():
            if key in ("id", "Tache_id"):
                continue
            if key not in ACTIVITY_FIELD:
                raise BusinessRuleError("err.schema.unknownField", field=key)
            if key == "Type":
                values["activity_type"] = self._option_id("activity_type", value)
            elif key == "Charge":
                charge = coerce_charge(value)
                if charge is not None:
                    values["load"] = charge
            elif key in ("Start_Date", "End_Date"):
                values[ACTIVITY_FIELD[key]] = str(value).split("T")[0]
            else:
                values[ACTIVITY_FIELD[key]] = value
        self._api.create_record("activity", values, a["Tache_id"])
        return True

    def update_activity(self, act_id, tache_id, start, end, type_act=None, ref=None, charge=None):
        changes = {"start_date": start.split("T")[0], "end_date": end.split("T")[0]}
        if type_act is not None:
            changes.update(activity_type=self._option_id("activity_type", type_act), reference=ref or None, load=coerce_charge(charge))
        self._api.update_record(act_id, changes, {"parent_id": tache_id})
        return True

    def delete_activity(self, act_id):
        return self._api.delete_record(act_id)

    # ---------- congés ----------
    def get_conges(self, technicien=None):
        pid = self._person_id(technicien) if technicien else None
        if technicien and not pid:
            return []
        return [{"id": a["id"], "Technicien": a["name"], "Start_Date": a["start"], "End_Date": a["end"]}
                for a in self._api.get_absences() if pid is None or a["person"] == pid]

    def get_conge_scheduler_data(self):
        data = self._api.get_absence_scheduler_data()
        names = {r["id"]: r["name"] for r in data["resources"]}
        return {"resources": [{"id": r["name"], "name": r["name"]} for r in data["resources"]],
                "events": [{**e, "resource": names[e["resource"]]} for e in data["events"]]}

    def _leave(self, name, start, end):
        pid = self._person_id(name)
        if pid is None:
            raise BusinessRuleError("err.field.required", field="person")
        return {"person": pid, "start_date": start.split("T")[0], "end_date": end.split("T")[0]}

    def add_conge(self, name, start, end):
        return {"id": self._api.create_record("absence", self._leave(name, start, end))["id"]}

    def update_conge(self, conge_id, name, start, end):
        self._api.update_record(conge_id, self._leave(name, start, end))
        return True

    def delete_conge(self, conge_id):
        return self._api.delete_record(conge_id)

    # ---------- listes et paramètres (ancien format) ----------
    def get_global_settings(self):
        out = {}
        for legacy, (_, osid) in LISTS.items():
            out[legacy] = [label_of(o.label) for o in self.schema.optionset(osid).options if o.active]
        out["Technicien"] = [[p["name"], "1" if p["active"] else "0"] for p in self._api.get_ui_schema()["people"]]
        out["ActiviteType"] = [[label_of(o.label), int(o.attrs.get("load", 0) or 0), o.attrs.get("color", "")]
                               for o in self.schema.optionset("activity_type").options if o.active]
        return out

    def get_status_semantics(self):
        optionset = self.schema.optionset("status")
        i, f = optionset.with_semantic("initial"), optionset.with_semantic("final")
        return {"initial": label_of(i[0].label) if i else None, "final": label_of(f[0].label) if f else None}

    def save_global_settings(self, payload):
        self._api.check_for_updates()
        ops = []
        for legacy, (field, osid) in LISTS.items():
            if legacy in payload:
                ops += self._list_ops(osid, payload[legacy])
        if "ActiviteType" in payload:
            ops += self._list_ops("activity_type", [r[0] for r in payload["ActiviteType"]], attrs={
                str(r[0]).strip().casefold(): {"load": int(r[1]), "color": r[2]} for r in payload["ActiviteType"]})
        if ops:
            self._finish_status(ops, payload)
            self._api.workspace.schema(force=True)
        if "Technicien" in payload:
            self._sync_people(payload["Technicien"])
        return True

    # --- les opérations passent par l'ÉDITEUR du schéma (comme l'écran d'administration) ---
    def _list_ops(self, osid, labels, attrs=None):
        from teamtask.schema.editor import SchemaEditor
        if not hasattr(self, "_editor") or self._editor is None:
            self._editor = SchemaEditor(self._api.workspace.schema(force=True), self._api.records)
        ed = self._editor
        seen, wanted = set(), []
        for label in labels:
            text = str(label).strip()
            if not text or text.casefold() in seen:
                continue
            seen.add(text.casefold())
            option = next((o for o in ed.schema.optionset(osid).options if label_of(o.label).casefold() == text.casefold()), None)
            if option is None:
                wanted.append(ed.add_option(osid, text, attrs=(attrs or {}).get(text.casefold())))
            else:
                if not option.active:
                    ed.set_option_active(osid, option.id, True)
                if attrs and text.casefold() in attrs:
                    ed.set_option_attrs(osid, option.id, attrs[text.casefold()])
                wanted.append(option.id)
        for option in list(ed.schema.optionset(osid).options):
            if option.active and option.id not in wanted:
                ed.set_option_active(osid, option.id, False)
        ed.reorder_options(osid, wanted + [o.id for o in ed.schema.optionset(osid).options if o.id not in wanted])
        return [osid]

    def _finish_status(self, ops, payload):
        ed, self._editor = self._editor, None
        if "Status" in payload:
            opts = [o for o in ed.schema.optionset("status").options if o.active]
            if opts and not ed.schema.optionset("status").with_semantic("initial"):
                ed.set_option_semantic("status", opts[0].id, "initial")
            if opts and not ed.schema.optionset("status").with_semantic("final"):
                final = next((o for o in opts if label_of(o.label).casefold() in FINAL_NAMES), None)
                if final:
                    ed.set_option_semantic("status", final.id, "final")
            initial = ed.schema.optionset("status").with_semantic("initial")
            ed.update_field("task", "status", default=initial[0].id if initial else None)
        if ed.schema.to_dict() != ed.base_schema_dict():
            self._api.workspace.schema_store.commit(ed)

    def _sync_people(self, rows):
        existing = {p["data"].get("name"): p for p in self._api.list_records("person")}
        listed = set()
        for row in rows:
            name = str(row[0]).strip()
            if not name:
                continue
            listed.add(name)
            active = str(row[1] if len(row) > 1 else "1") in ("1", "True", "true")
            if name in existing:
                self._api.update_record(existing[name]["id"], {"active": active})
            else:
                self._api.create_record("person", {"name": name, "active": active})
        for name, person in existing.items():
            if name not in listed and person["data"].get("active", True):
                self._api.update_record(person["id"], {"active": False})
