"""Paramètres des modules (planning, absences, charge) : défauts, validation, effets sur les calculs, activation."""
import pytest

from teamtask.api import Api
from teamtask.core.config import AppConfig
from teamtask.core.errors import BusinessRuleError, SchemaError


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    api = Api(AppConfig.for_data_dir(tmp_path / "data", language="en"))
    api.people = {n: api.create_record("person", {"name": n})["id"] for n in ("Alice", "Bob")}
    return api


def modules(api, **changes):
    return api.schema_apply(api.get_ui_schema()["revision"], [{"op": "set_settings", "settings": {"modules": changes}}])


def week_of_leave(api, start, end, person="Alice"):
    api.create_record("absence", {"person": api.people[person], "start_date": start, "end_date": end})


def alice_load(api):
    return api.get_workload(2026)["matrix"].get("Alice", {})


# ---------- défauts et exposition à l'interface ----------
def test_defaults_are_exposed_to_the_interface(app):
    ui = app.get_ui_schema()["modules"]
    assert set(ui) == {"planning", "absences", "workload"}
    assert all(m["available"] and m["enabled"] and m["title"] is None for m in ui.values())
    assert ui["workload"]["params"] == {"working_days": [1, 2, 3, 4, 5], "absence_percent_per_day": None,
                                        "threshold_high": 70, "threshold_full": 100}


def test_default_behaviour_is_unchanged(app):
    week_of_leave(app, "2026-11-16", "2026-11-19")                          # lun-mar-mer : 3 jours × 20 %
    result = app.get_workload(2026)
    assert alice_load(app)["2026-S47"] == 60 and result["thresholds"] == {"high": 70, "full": 100} and result["enabled"] is True
    assert set(result) >= {"year", "weeks", "people", "rows", "matrix", "absences", "thresholds", "current_week_key"}
    assert result["rows"][0] == {"person": "Alice", "week": "2026-S47", "load": 60}


# ---------- paramètres de la charge ----------
def test_working_days_decide_which_absence_days_count_and_the_automatic_percentage(app):
    week_of_leave(app, "2026-11-21", "2026-11-23")                          # samedi + dimanche : ignorés par défaut
    assert "2026-S47" not in alice_load(app)
    modules(app, workload={"working_days": [1, 2, 3, 4, 5, 6]})            # 6 jours travaillés : 16,7 % par jour
    assert alice_load(app)["2026-S47"] == 16.7
    modules(app, workload={"working_days": [6, 7]})                          # week-end seulement : 50 % par jour
    assert alice_load(app)["2026-S47"] == 100


def test_fixed_absence_percentage_and_cap(app):
    week_of_leave(app, "2026-11-16", "2026-11-23")                          # semaine complète
    modules(app, workload={"absence_percent_per_day": 10})
    assert alice_load(app)["2026-S47"] == 50
    modules(app, workload={"absence_percent_per_day": 40})
    assert alice_load(app)["2026-S47"] == 100                                # plafonné à 100 %


def test_thresholds_are_returned_for_the_interface(app):
    modules(app, workload={"threshold_high": 60, "threshold_full": 90})
    assert app.get_workload(2026)["thresholds"] == {"high": 60, "full": 90}


# ---------- validation ----------
@pytest.mark.parametrize("bad", [
    {"nonexistent": {}}, {"workload": {"bogus": 1}}, {"workload": {"enabled": "yes"}}, {"workload": {"working_days": []}},
    {"workload": {"working_days": [0, 1]}}, {"workload": {"working_days": [1, 1]}}, {"workload": {"working_days": [8]}},
    {"workload": {"absence_percent_per_day": 0}}, {"workload": {"absence_percent_per_day": 101}},
    {"workload": {"absence_percent_per_day": "20"}}, {"workload": {"threshold_high": 100, "threshold_full": 100}},
    {"workload": {"threshold_high": 0}}, {"workload": {"threshold_full": 5000}}, {"planning": {"title": ""}},
    {"planning": {"title": {"en": ""}}}, {"absences": {"title": 5}}, {"planning": "x"},
])
def test_invalid_module_settings_are_refused_and_change_nothing(app, bad):
    revision = app.get_ui_schema()["revision"]
    with pytest.raises(SchemaError):
        modules(app, **bad)
    assert app.get_ui_schema()["revision"] == revision


def test_valid_titles_and_partial_settings_are_accepted(app):
    modules(app, planning={"title": "Schedule"}, workload={"title": {"en": "Capacity", "fr": "Capacité"}, "threshold_high": 80})
    ui = app.get_ui_schema()["modules"]
    assert ui["planning"]["title"] == "Schedule" and ui["workload"]["title"] == "Capacity"
    assert ui["workload"]["params"]["working_days"] == [1, 2, 3, 4, 5]       # le reste garde ses défauts
    app.set_language("fr")
    assert app.get_ui_schema()["modules"]["workload"]["title"] == "Capacité"


# ---------- activation ----------
def test_disabling_absences_removes_the_planning_guard_and_hides_absences(app):
    task = app.create_record("task", {"title": "T", "assignee": app.people["Alice"]})
    week_of_leave(app, "2026-11-16", "2026-11-21")
    base = {"activity_type": "work", "start_date": "2026-11-18", "end_date": "2026-11-19"}
    with pytest.raises(BusinessRuleError):
        app.create_record("activity", base, task["id"])
    modules(app, absences={"enabled": False})
    assert app.get_absences() == [] and app.get_absence_scheduler_data() == {"resources": [], "events": []}
    assert app.create_record("activity", base, task["id"])                    # plus de blocage
    assert app.get_ui_schema()["modules"]["absences"] == {**app.get_ui_schema()["modules"]["absences"], "enabled": False, "available": True}


def test_disabling_planning_and_workload(app):
    task = app.create_record("task", {"title": "T"})
    app.create_record("activity", {"activity_type": "work", "start_date": "2026-11-16", "end_date": "2026-11-18"}, task["id"])
    assert app.get_planning_data({})["events"] and app.get_workload(2026)["matrix"]
    modules(app, planning={"enabled": False}, workload={"enabled": False})
    assert app.get_planning_data({}) == {"resources": [], "events": []}
    off = app.get_workload(2026)
    assert off["enabled"] is False and off["matrix"] == {} and off["people"] == [] and off["thresholds"] == {"high": 70, "full": 100}
    assert len(app.list_records("task")) == 1 and len(app.list_records("activity")) == 1     # les données restent intactes


def test_a_module_is_unavailable_when_its_roles_are_missing_even_if_enabled(app):
    ops = [{"op": "archive_field", "entity": "absence", "key": "end_date"}]
    app.schema_apply(app.get_ui_schema()["revision"], ops)
    status = app.get_ui_schema()["modules"]["absences"]
    assert status["enabled"] is True and status["available"] is False
    assert app.get_absences() == []
    app.schema_apply(app.get_ui_schema()["revision"], [{"op": "restore_field", "entity": "absence", "key": "end_date"}])
    assert app.get_ui_schema()["modules"]["absences"]["available"] is True


def test_module_settings_are_shared_between_workstations(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    shared = str(tmp_path / "shared")
    a, b = (Api(AppConfig.for_data_dir(tmp_path / n, language="en")) for n in ("a", "b"))
    for api in (a, b):
        api.save_settings({"sync_dir": shared})
    modules(a, workload={"threshold_high": 55, "threshold_full": 95}, planning={"title": "Gantt"})
    assert b.get_workload(2026)["thresholds"] == {"high": 55, "full": 95}
    assert b.get_ui_schema()["modules"]["planning"]["title"] == "Gantt"
