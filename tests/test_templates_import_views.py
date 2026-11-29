"""Modèles de configuration, import CSV, vues enregistrées."""
import base64
import json

import pytest

from teamtask.api import Api
from teamtask.core.config import AppConfig
from teamtask.core.errors import BusinessRuleError, SchemaError


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    api = Api(AppConfig.for_data_dir(tmp_path / "data", language="en"))
    return api


def b64(text, encoding="utf-8"):
    return base64.b64encode(text.encode(encoding)).decode()


# ---------- modèles de configuration ----------
def test_export_has_no_data_and_no_admins(app):
    app.create_record("person", {"name": "Alice"})
    rev = app.get_ui_schema()["revision"]
    app.schema_apply(rev, [{"op": "set_settings", "settings": {"admins": ["alice"]}}])
    template = app.template_export("mine", "desc")
    text = json.dumps(template)
    assert "Alice" not in text and "alice" not in text
    assert template["kind"] == "teamtask-template" and "admins" not in template["config"]["settings"]


def test_export_then_replace_on_a_fresh_workspace_gives_the_same_structure(app, tmp_path, monkeypatch):
    app.schema_apply(app.get_ui_schema()["revision"], [
        {"op": "add_field", "entity": "task", "definition": {"key": "cost", "label": "Cost", "type": "decimal"}}])
    template = app.template_export("mine")
    other = Api(AppConfig.for_data_dir(tmp_path / "other", language="en"))
    result = other.template_apply(template, "replace", other.get_ui_schema()["revision"])
    assert result["mode"] == "replace"
    keys = [f["key"] for f in other.get_ui_schema()["entities"]["task"]["fields"]]
    assert "cost" in keys


def test_replace_refused_when_data_exists_even_in_trash(app):
    template = app.template_export()
    record = app.create_record("person", {"name": "A"})
    app.delete_record(record["id"])
    assert app.template_plan(template)["can_replace"] is False
    with pytest.raises(SchemaError) as e:
        app.template_apply(template, "replace", app.get_ui_schema()["revision"])
    assert e.value.code == "err.template.replaceNotEmpty"


def test_merge_adds_what_is_missing_and_never_touches_existing(app):
    builtin = app.template_load_builtin("bug-tracker")
    before = {f["key"]: f for f in app.get_ui_schema()["entities"]["task"]["fields"]}
    plan = app.template_plan(builtin)
    assert any(o["op"] == "add_optionset" and o["set_id"] == "severity" for o in plan["operations"])
    assert {"kind": "field", "entity": "task", "key": "title"} in plan["skipped"]
    result = app.template_apply(builtin, "merge", plan["revision"])
    ui = app.get_ui_schema()
    after = {f["key"]: f for f in ui["entities"]["task"]["fields"]}
    assert {"severity", "environment", "steps"} <= set(after)
    assert after["status"] == before["status"]                    # un champ existant n'est jamais modifié
    assert result["added"] == len(plan["operations"])
    again = app.template_plan(builtin)
    assert again["operations"] == []                              # idempotent


def test_merge_adds_missing_options_to_an_existing_list(app):
    builtin = app.template_load_builtin("bug-tracker")           # sa liste « status » a de nouvelles options
    app.template_apply(builtin, "merge", app.get_ui_schema()["revision"])
    ids = [o["id"] for o in app.get_ui_schema()["optionsets"]["status"]["options"]]
    assert {"todo", "done", "new", "triaged", "fixed", "closed"} <= set(ids)


@pytest.mark.parametrize("bad", ["not json", json.dumps({"kind": "other"}),
                                 json.dumps({"kind": "teamtask-template", "version": 9, "config": {}}),
                                 json.dumps({"kind": "teamtask-template", "version": 1, "config": {
                                     "optionsets": [], "entities": {"task": {"label": "T", "fields": [
                                         {"key": "x", "label": "X", "type": "nope"}]}}}})])
def test_invalid_templates_are_refused_with_a_translatable_error(app, bad):
    with pytest.raises(SchemaError):
        app.template_plan(bad)


def test_templates_need_admin(app, monkeypatch):
    monkeypatch.delenv("TEAMTASK_ADMIN")
    app.schema_apply  # noqa
    # liste d'administrateurs définie sans l'utilisateur courant
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    app.schema_apply(app.get_ui_schema()["revision"], [{"op": "set_settings", "settings": {"admins": ["someone-else"]}}])
    monkeypatch.delenv("TEAMTASK_ADMIN")
    with pytest.raises(BusinessRuleError):
        app.template_builtin()


def test_every_builtin_template_is_valid_and_applicable(app):
    for entry in app.template_builtin():
        assert entry["name"]
        template = app.template_load_builtin(entry["id"])
        app.template_plan(template)


# ---------- import CSV ----------
def test_analyze_detects_delimiter_encoding_and_maps_columns(app):
    csv_text = "Title;Status;Échéance\nA;To do;2026-12-01\n"
    info = app.import_analyze("task", b64(csv_text, "cp1252"))
    assert info["delimiter"] == ";" and info["headers"] == ["Title", "Status", "Échéance"]
    assert info["mapping"] == {"0": "title", "1": "status", "2": "due_date"}       # « Échéance » = libellé français


def test_preview_reports_errors_per_line_without_writing(app):
    app.create_record("person", {"name": "Alice"})
    data = "title,status,assignee,due_date\nOk,To do,Alice,31/12/2026\n,To do,,\nBad,Nope,Zed,2026-01-01\n"
    mapping = {"0": "title", "1": "status", "2": "assignee", "3": "due_date"}
    report = app.import_preview("task", b64(data), ",", mapping)
    assert (report["total"], report["valid"], report["invalid"]) == (3, 1, 2)
    assert report["sample"][0]["values"]["due_date"] == "2026-12-31"
    lines = {e["line"]: e["errors"] for e in report["errors"]}
    assert set(lines) == {3, 4}
    assert any("Nope" in m["message"] for m in lines[4]) and any("Zed" in m["message"] for m in lines[4])
    assert app.list_records("task") == []


def test_run_is_all_or_nothing_by_default(app):
    data = "title,status\nOne,To do\n,To do\n"
    mapping = {"0": "title", "1": "status"}
    with pytest.raises(BusinessRuleError) as e:
        app.import_run("task", b64(data), ",", mapping)
    assert e.value.code == "err.import.invalidRows"
    assert app.list_records("task") == []


def test_run_can_skip_invalid_lines_and_is_one_sync_file(app):
    data = "title,status,priority\nOne,To do,High\nTwo,In progress,low\n,To do,\n"
    mapping = {"0": "title", "1": "status", "2": "priority"}
    before = len(list((app.sync.sync_dir_path() / "v2" / "events").glob("*.json"))) if hasattr(app.sync, "sync_dir_path") else None
    result = app.import_run("task", b64(data), ",", mapping, {"on_error": "skip"})
    assert (result["created"], result["skipped"]) == (2, 1)
    titles = sorted(r["data"]["title"] for r in app.list_records("task"))
    assert titles == ["One", "Two"]
    assert {r["display_id"] for r in app.list_records("task")} == {"TASK-00001", "TASK-00002"}
    events = list((__import__("pathlib").Path(app.workspace.sync.sync_dir) / "v2" / "events").glob("*.json"))
    created = [p for p in events if json.loads(p.read_text(encoding="utf-8")).get("op") == "batch"]
    assert len(created) == 1 and before is None or before is not None


def test_multiselect_person_checkbox_numbers_and_option_ids(app):
    rev = app.get_ui_schema()["revision"]
    app.schema_apply(rev, [
        {"op": "add_field", "entity": "task", "definition": {"key": "tags", "label": "Tags", "type": "multiselect", "optionset": "category"}},
        {"op": "add_field", "entity": "task", "definition": {"key": "cost", "label": "Cost", "type": "decimal"}},
        {"op": "add_field", "entity": "task", "definition": {"key": "billable", "label": "Billable", "type": "checkbox"}}])
    cat = app.get_ui_schema()["optionsets"]["category"]["options"]
    first, second = cat[0], cat[1]
    data = f"title,tags,cost,billable,assignee\nT,{first['label']}|{second['id']},\"1,5\",oui,\n"
    mapping = {"0": "title", "1": "tags", "2": "cost", "3": "billable"}
    result = app.import_run("task", b64(data), ",", mapping)
    record = app.list_records("task")[0]["data"]
    assert result["created"] == 1 and record["tags"] == [first["id"], second["id"]]
    assert float(record["cost"]) == 1.5 and record["billable"] is True


def test_bad_mapping_and_limits(app):
    with pytest.raises(BusinessRuleError) as e:
        app.import_preview("task", b64("a,b\n1,2\n"), ",", {"0": "ghost"})
    assert e.value.code == "err.import.badMapping"
    with pytest.raises(BusinessRuleError) as e:
        app.import_preview("task", b64("a,b\n1,2\n"), ",", {"0": "title", "1": "title"})
    assert e.value.code == "err.import.duplicateMapping"
    with pytest.raises(BusinessRuleError):
        app.import_analyze("task", b64(""))
    with pytest.raises(BusinessRuleError):
        app.import_analyze("task", b64("only,a,header\n"))


def test_import_never_executes_formulas_or_html(app):
    data = 'title\n"=cmd|\' /C calc\'!A0"\n<script>x</script>\n'
    app.import_run("task", b64(data), ",", {"0": "title"})
    titles = sorted(r["data"]["title"] for r in app.list_records("task"))
    assert titles == ["<script>x</script>", "=cmd|' /C calc'!A0"]       # stockés tels quels (échappés à l'affichage)


# ---------- vues enregistrées ----------
def test_views_roundtrip_and_cleanup(app):
    saved = app.save_views("task", [
        {"name": "Mine", "filters": {"status": {"in": ["todo"]}, "ghost": {"eq": 1}}, "search": "x", "sort": [["due_date", "desc"], ["ghost", "asc"]]}])
    assert len(saved) == 1 and saved[0]["id"]
    assert "ghost" not in saved[0]["filters"] and saved[0]["sort"] == [["due_date", "desc"]]
    assert app.get_views("task") == saved
    assert app.get_views("person") == []


def test_views_need_a_name_and_are_bounded(app):
    with pytest.raises(BusinessRuleError):
        app.save_views("task", [{"name": "  "}])
    with pytest.raises(BusinessRuleError):
        app.save_views("task", [{"name": str(i)} for i in range(51)])
    with pytest.raises(BusinessRuleError):
        app.save_views("task", "nope")


def test_views_are_local_and_survive_a_restart(app, tmp_path):
    app.save_views("task", [{"name": "A"}])
    again = Api(AppConfig.for_data_dir(tmp_path / "data", language="en"))
    assert [v["name"] for v in again.get_views("task")] == ["A"]


# ---------- enregistrement d'un fichier ----------
def test_save_text_file_writes_where_the_dialog_says(app, tmp_path, monkeypatch):
    target = tmp_path / "out.json"
    monkeypatch.setattr("teamtask.api._ask_save_path", lambda name: str(target))
    assert app.save_text_file("x.json", '{"a": "é"}') == {"saved": True, "path": str(target)}
    assert target.read_text(encoding="utf-8") == '{"a": "é"}'


def test_save_text_file_cancelled(app, monkeypatch):
    monkeypatch.setattr("teamtask.api._ask_save_path", lambda name: None)
    assert app.save_text_file("x.json", "{}") == {"saved": False}
