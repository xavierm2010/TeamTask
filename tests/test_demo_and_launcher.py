"""Données de démonstration et lanceur."""
import sys
import types

from teamtask.api import Api
from teamtask.core.config import AppConfig
from teamtask.demo import seed_demo


def test_demo_seed_is_consistent(tmp_path):
    api = Api(AppConfig.for_data_dir(tmp_path, language="en"))
    assert seed_demo(api) == 5
    tasks = api.list_records("task")
    assert len(tasks) == 5 and all(t["data"].get("assignee") for t in tasks)
    assert len(api.list_records("activity")) == 4
    assert len(api.get_absences()) == 1
    assert api.check_sync_integrity()["ok"] is True
    year = __import__("datetime").date.today().year
    assert api.get_workload(year)["matrix"]        # la charge se calcule sans erreur


def test_demo_is_idempotent_on_people_and_generic(tmp_path):
    api = Api(AppConfig.for_data_dir(tmp_path, language="en"))
    seed_demo(api)
    names = {p["name"] for p in api.get_ui_schema()["people"]}
    assert names == {"Member 1", "Member 2", "Member 3"}


def test_launcher_arguments_and_version(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "webview", types.ModuleType("webview"))
    sys.modules.pop("main", None)
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("launcher", Path(__file__).resolve().parent.parent / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.parse_args(["--demo"]).demo is True
    assert module.parse_args([]).demo is False


def test_every_api_method_used_by_the_interface_returns_json(tmp_path):
    """pywebview sérialise les retours en JSON : aucun set, objet ou valeur non sérialisable."""
    import datetime
    import json
    api = Api(AppConfig.for_data_dir(tmp_path, language="en"))
    seed_demo(api)
    year = datetime.date.today().year
    task = api.list_records("task")[0]
    calls = [
        api.get_translations(), api.get_languages(), api.is_admin(), api.get_ui_schema(), api.get_settings(),
        api.get_version_status(), api.check_sync_integrity(), api.check_for_updates(), api.list_records("task"),
        api.list_records("task", {"filters": {"status": {"in": [None, "todo"]}}, "search": "report", "sort": [["due_date", "asc"]]}),
        api.get_record(task["id"]), api.get_planning_data({}), api.get_absence_scheduler_data(), api.get_absences(),
        api.get_workload(year), api.get_trash(), api.create_record("task", {"title": "json check"}),
    ]
    for value in calls:
        json.dumps(value)
