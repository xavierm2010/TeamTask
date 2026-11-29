"""Services génériques (API publique pilotée par le schéma) : enregistrements, modules par rôles, administration."""
import getpass

import pytest

from teamtask.api import Api
from teamtask.core.config import AppConfig
from teamtask.core.errors import BusinessRuleError, SchemaConflictError, SchemaError, ValidationError


@pytest.fixture
def app(tmp_path):
    api = Api(AppConfig.for_data_dir(tmp_path / "data", language="en"))
    api.people = {n: api.create_record("person", {"name": n})["id"] for n in ("Alice", "Bob")}
    return api


@pytest.fixture
def admin(app, monkeypatch):
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    return app


def ops(api, *operations):
    return api.schema_apply(api.get_ui_schema()["revision"], list(operations))


def restrict_admins(api, monkeypatch, names=("someone-else",)):
    """Définit une liste d'administrateurs qui n'inclut pas l'utilisateur courant, puis retire TEAMTASK_ADMIN."""
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    ops(api, {"op": "set_settings", "settings": {"admins": list(names)}})
    monkeypatch.delenv("TEAMTASK_ADMIN")


# ---------- schéma pour l'interface ----------
def test_ui_schema_describes_everything_the_interface_needs(app):
    ui = app.get_ui_schema()
    assert {"task", "activity", "person", "absence"} <= set(ui["entities"])
    status = next(f for f in ui["entities"]["task"]["fields"] if f["key"] == "status")
    assert (status["label"], status["type"], status["optionset"], status["filterable"], status["is_list"]) == \
        ("Status", "select", "status", True, False)
    assert status["label_raw"] == {"en": "Status", "fr": "Statut"} and status["filter_widget"] == "multiselect"
    assert [o["label"] for o in ui["optionsets"]["status"]["options"]] == ["To do", "In progress", "On hold", "Done"]
    assert {p["name"] for p in ui["people"]} == {"Alice", "Bob"} and "short_text" in {t["name"] for t in ui["types"]}
    assert ui["entities"]["task"]["has_display_id"] and not ui["entities"]["person"]["has_display_id"]


def test_ui_schema_follows_the_language(app):
    app.set_language("fr")
    ui = app.get_ui_schema()
    assert [o["label"] for o in ui["optionsets"]["status"]["options"]][:2] == ["À faire", "En cours"]
    assert ui["entities"]["task"]["label"] == "Tâche"


# ---------- enregistrements ----------
def test_generic_crud_roundtrip(app):
    task = app.create_record("task", {"title": "Hello", "assignee": app.people["Alice"]})
    assert task["display_id"] == "TASK-00001" and task["data"]["status"] == "todo"
    app.update_record(task["id"], {"title": "Hello 2", "priority": "high"})
    assert app.get_record(task["id"])["data"]["priority"] == "high"
    found = app.list_records("task", {"filters": {"priority": {"in": ["high"]}}, "search": "alice"})
    assert [r["id"] for r in found] == [task["id"]]
    with pytest.raises(ValidationError):
        app.create_record("task", {"title": ""})
    with pytest.raises(BusinessRuleError):
        app.get_record("nope")


def test_trash_restore_and_purge(app, monkeypatch):
    restrict_admins(app, monkeypatch)
    task = app.create_record("task", {"title": "Trash me"})
    app.create_record("activity", {"activity_type": "meeting", "start_date": "2026-11-16", "end_date": "2026-11-17"}, task["id"])
    app.delete_record(task["id"])
    trash = app.get_trash()
    assert [t["summary"] for t in trash] == ["TASK-00001 · Trash me"] and trash[0]["entity"] == "task"   # l'activité revient avec la tâche
    assert app.list_records("task") == [] and app.list_records("task", {"deleted": True})[0]["id"] == task["id"]
    app.restore_record(task["id"])
    assert len(app.list_records("task")) == 1 and len(app.list_records("activity")) == 1 and app.get_trash() == []
    app.delete_record(task["id"])
    with pytest.raises(BusinessRuleError):
        app.purge_record(task["id"])                         # destruction définitive : administrateurs seulement
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    app.purge_record(task["id"])
    assert app.get_trash() == [] and app.list_records("task", {"deleted": True}) == []


def test_trash_summaries_for_activities_and_absences(app):
    a = app.create_record("absence", {"person": app.people["Bob"], "start_date": "2026-12-01", "end_date": "2026-12-05"})
    app.delete_record(a["id"])
    summary = app.get_trash()[0]["summary"]
    assert "Bob" in summary and "2026-12-01" in summary


# ---------- modules par rôles ----------
def test_absence_guard_blocks_planning_on_leave_through_roles(app):
    task = app.create_record("task", {"title": "T", "assignee": app.people["Alice"]})
    app.create_record("absence", {"person": app.people["Alice"], "start_date": "2026-11-16", "end_date": "2026-11-21"})
    base = {"activity_type": "work"}
    with pytest.raises(BusinessRuleError, match="Alice is on leave"):
        app.create_record("activity", {**base, "start_date": "2026-11-18", "end_date": "2026-11-19"}, task["id"])
    ok = app.create_record("activity", {**base, "start_date": "2026-11-21", "end_date": "2026-11-23"}, task["id"])   # fin exclusive
    with pytest.raises(BusinessRuleError):
        app.update_record(ok["id"], {"start_date": "2026-11-17", "end_date": "2026-11-18"})
    other = app.create_record("task", {"title": "Bob's", "assignee": app.people["Bob"]})
    app.update_record(ok["id"], {"start_date": "2026-11-17", "end_date": "2026-11-18"}, {"parent_id": other["id"]})   # Bob n'est pas absent


def test_modules_only_know_roles_not_field_names(admin):
    """Retirer le champ qui porte un rôle requis désactive proprement la fonctionnalité."""
    assert admin.planning.enabled() and admin.absences.enabled()
    ops(admin, {"op": "archive_field", "entity": "activity", "key": "end_date"})
    assert admin.planning.enabled() is False
    assert admin.get_planning_data({}) == {"resources": [], "events": []}
    ops(admin, {"op": "restore_field", "entity": "activity", "key": "end_date"})
    assert admin.planning.enabled()


def test_planning_data_comes_from_roles_and_option_attributes(app):
    task = app.create_record("task", {"title": "Plan me", "assignee": app.people["Alice"]})
    app.create_record("activity", {"activity_type": "meeting", "reference": "REF-1", "start_date": "2026-11-16",
                                   "end_date": "2026-11-18"}, task["id"])
    data = app.get_planning_data({})
    assert data["resources"] == [{"id": task["id"], "name": "TASK-00001 - Plan me"}]
    event = data["events"][0]
    assert (event["text"], event["color"], event["start"], event["resource"]) == ("Meeting - REF-1", "#4A90D9", "2026-11-16", task["id"])
    assert app.get_planning_data({"filters": {"priority": {"in": ["high"]}}}) == {"resources": [], "events": []}


def test_workload_uses_roles_and_split_load_per_assignee(admin):
    ops(admin, {"op": "update_field", "entity": "task", "field_key": "assignee", "changes": {"params": {"multiple": True}}})
    task = admin.create_record("task", {"title": "T", "assignee": list(admin.people.values())})
    admin.create_record("activity", {"activity_type": "work", "start_date": "2026-11-16", "end_date": "2026-11-18"}, task["id"])
    matrix = admin.get_workload(2026)["matrix"]
    assert matrix["Alice"]["2026-S47"] == 50 and matrix["Bob"]["2026-S47"] == 50


# ---------- administration du schéma ----------
def test_admin_methods_need_admin_rights(app, monkeypatch):
    restrict_admins(app, monkeypatch)
    for call in (lambda: app.schema_preview(1, []), lambda: app.schema_apply(1, []), lambda: app.schema_history(),
                 lambda: app.schema_restore(1, 2), lambda: app.regenerate_display_ids("task")):
        with pytest.raises(BusinessRuleError):
            call()


def test_configuration_is_open_to_everyone_until_an_administrator_is_defined(app, monkeypatch):
    monkeypatch.delenv("TEAMTASK_ADMIN", raising=False)
    ui = app.get_ui_schema()
    assert app.is_admin() is True and ui["admin_open"] is True and ui["current_user"] == getpass.getuser()
    ops(app, {"op": "update_field", "entity": "task", "field_key": "priority", "changes": {"label": "Importance"}})   # sans variable
    assert app.schema_history()


def test_once_administrators_are_listed_only_they_can_configure(app, monkeypatch):
    monkeypatch.delenv("TEAMTASK_ADMIN", raising=False)
    ops(app, {"op": "set_settings", "settings": {"admins": [getpass.getuser().upper(), "alice"]}})   # moi + alice : casse ignorée
    assert app.is_admin() is True and app.get_ui_schema()["admin_open"] is False
    monkeypatch.setattr(getpass, "getuser", lambda: "mallory")
    assert app.is_admin() is False
    with pytest.raises(BusinessRuleError):
        ops(app, {"op": "set_settings", "settings": {"admins": []}})
    monkeypatch.setattr(getpass, "getuser", lambda: "ALICE")
    assert app.is_admin() is True


def test_an_administrator_cannot_lock_themselves_out(app, monkeypatch):
    monkeypatch.delenv("TEAMTASK_ADMIN", raising=False)
    with pytest.raises(BusinessRuleError, match=getpass.getuser()):
        ops(app, {"op": "set_settings", "settings": {"admins": ["someone-else"]}})            # exclut l'utilisateur courant
    with pytest.raises(BusinessRuleError):
        app.schema_preview(app.get_ui_schema()["revision"], [{"op": "set_settings", "settings": {"admins": ["x"]}}])
    assert app.get_ui_schema()["admin_open"] is True                                          # rien n'a été enregistré
    ops(app, {"op": "set_settings", "settings": {"admins": [getpass.getuser(), "someone-else"]}})   # se lister soi-même : accepté


def test_the_environment_variable_always_works_to_recover(app, monkeypatch):
    restrict_admins(app, monkeypatch)
    assert app.is_admin() is False
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    assert app.is_admin() is True
    ops(app, {"op": "set_settings", "settings": {"admins": ["another"]}})                     # pas de blocage avec la variable


def test_preview_reports_the_impact_without_writing(admin):
    task = admin.create_record("task", {"title": "T", "priority": "low"})
    revision = admin.get_ui_schema()["revision"]
    preview = admin.schema_preview(revision, [{"op": "merge_options", "set_id": "priority", "from_id": "low", "into_id": "high"}])
    assert preview["impact"][0]["op"] == "merge_options" and preview["impact"][0]["affected"] == 1
    assert admin.get_ui_schema()["revision"] == revision and admin.get_record(task["id"])["data"]["priority"] == "low"
    admin.schema_apply(revision, [{"op": "merge_options", "set_id": "priority", "from_id": "low", "into_id": "high"}])
    assert admin.get_record(task["id"])["data"]["priority"] == "high" and admin.get_ui_schema()["revision"] == revision + 1


def test_a_new_field_is_immediately_usable_filterable_and_sortable(admin):
    ops(admin,
        {"op": "add_optionset", "set_id": "severity", "label": {"en": "Severity", "fr": "Gravité"},
         "options": [{"label": "Minor", "id": "minor"}, {"label": "Major", "id": "major"}]},
        {"op": "add_field", "entity": "task", "definition": {"key": "severity", "label": "Severity", "type": "select", "optionset": "severity"}},
        {"op": "add_field", "entity": "task", "definition": {"key": "points", "label": "Points", "type": "integer", "params": {"min": 0}}})
    a = admin.create_record("task", {"title": "A", "severity": "major", "points": 8})
    b = admin.create_record("task", {"title": "B", "severity": "minor", "points": 3})
    admin.create_record("task", {"title": "C"})
    assert [r["id"] for r in admin.list_records("task", {"filters": {"severity": {"in": ["major"]}}})] == [a["id"]]
    assert [r["id"] for r in admin.list_records("task", {"filters": {"points": {"range": [5, None]}}})] == [a["id"]]
    assert [r["data"]["title"] for r in admin.list_records("task", {"sort": [["points", "desc"]]})] == ["A", "B", "C"]
    fields = {f["key"]: f for f in admin.get_ui_schema()["entities"]["task"]["fields"]}
    assert fields["severity"]["filterable"] and fields["points"]["sortable"] and b["data"]["severity"] == "minor"


def test_renaming_an_option_through_admin_keeps_every_record(admin):
    task = admin.create_record("task", {"title": "T", "priority": "high"})
    ops(admin, {"op": "rename_option", "set_id": "priority", "option_id": "high", "label": {"en": "Urgent", "fr": "Urgent"}})
    assert admin.get_record(task["id"])["data"]["priority"] == "high"
    ui = admin.get_ui_schema()
    assert next(o for o in ui["optionsets"]["priority"]["options"] if o["id"] == "high")["label"] == "Urgent"


def test_conflicting_admin_sessions_are_refused(admin):
    revision = admin.get_ui_schema()["revision"]
    ops(admin, {"op": "update_field", "entity": "task", "field_key": "priority", "changes": {"label": "Importance"}})
    with pytest.raises(SchemaConflictError):
        admin.schema_apply(revision, [{"op": "update_field", "entity": "task", "field_key": "priority", "changes": {"label": "Other"}}])


@pytest.mark.parametrize("bad", [
    {"op": "drop_database"}, {"op": "add_field", "entity": "task"}, {"op": "rename_option", "set_id": "priority", "bogus": 1},
    "not a dict", {"op": "archive_field", "entity": "task", "key": "title"}, {"op": "change_type", "entity": "task", "key": "due_date", "new_type": "integer"},
    {"op": "update_field", "entity": "task", "field_key": "priority", "changes": {"key": "x"}},
])
def test_invalid_or_unsafe_operations_are_refused_and_change_nothing(admin, bad):
    revision = admin.get_ui_schema()["revision"]
    with pytest.raises(SchemaError):
        admin.schema_apply(revision, [{"op": "update_field", "entity": "task", "field_key": "priority", "changes": {"label": "X"}}, bad])
    ui = admin.get_ui_schema()
    assert ui["revision"] == revision                                       # tout ou rien : la 1re opération non plus


def test_history_and_restore(admin):
    ops(admin, {"op": "update_field", "entity": "task", "field_key": "priority", "changes": {"label": "Importance"}})
    history = admin.schema_history()
    assert [h["revision"] for h in history] == [2, 1] and history[0]["current"]
    restored = admin.schema_restore(1, 2)
    assert restored["revision"] == 3
    priority = next(f for f in admin.get_ui_schema()["entities"]["task"]["fields"] if f["key"] == "priority")
    assert priority["label"] == "Priority"


def test_display_id_template_and_regeneration_through_admin(admin):
    first = admin.create_record("task", {"title": "one"})
    ops(admin, {"op": "set_id_config", "entity": "task", "template": "N{seq:3}"})
    second = admin.create_record("task", {"title": "two"})
    assert (first["display_id"], second["display_id"]) == ("TASK-00001", "N002")
    assert admin.regenerate_display_ids("task") == 1                    # seul « TASK-00001 » change (N002 est déjà conforme)
    assert [admin.get_record(r["id"])["display_id"] for r in (first, second)] == ["N001", "N002"]
    assert admin.records.find_by_display_id("task", "TASK-00001")["id"] == first["id"]


def test_admin_changes_reach_other_workstations(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    shared = str(tmp_path / "shared")
    a, b = (Api(AppConfig.for_data_dir(tmp_path / n, language="en")) for n in ("a", "b"))
    for api in (a, b):
        assert api.save_settings({"sync_dir": shared})["success"]
    ops(a, {"op": "add_field", "entity": "task", "definition": {"key": "notes2", "label": "Notes 2", "type": "short_text"}})
    task = a.create_record("task", {"title": "T", "notes2": "hello"})
    b.check_for_updates()
    assert b.get_record(task["id"])["data"]["notes2"] == "hello"
    assert "notes2" in {f["key"] for f in b.get_ui_schema()["entities"]["task"]["fields"]}
