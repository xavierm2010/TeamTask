"""Caractérisation : tâches, filtres, identifiants numériques."""

import pytest


def test_add_task_assigns_sequential_numids(api):
    a = api.add_task("Group A", "Première", "2026-12-01")
    b = api.add_task("Group A", "Seconde", "2026-12-02")
    assert (a["NumId"], b["NumId"]) == (1, 2)
    assert a["id"] != b["id"]


def test_add_task_defaults(api):
    api.add_task("Group A", "Tâche", "2026-12-01")
    task = api.get_tasks()[0]
    assert task["Groupe"] == "Group A"
    assert task["Status"] == "A faire"   # valeur par défaut actuellement codée en dur
    assert task["Desc"] == "Tâche"
    assert task["Technicien"] is None


def test_numid_never_reused_after_delete(api):
    a = api.add_task("Group A", "A", "2026-12-01")
    api.delete_task(a["id"])
    b = api.add_task("Group A", "B", "2026-12-01")
    assert b["NumId"] == 2


def test_edit_resolves_foreign_keys_by_name(api):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.save_task_edit({"id": t["id"], "Type": "Bug", "Priorite": "High",
                        "Technicien": "Member 1", "Info": "détails"})
    task = api.get_tasks()[0]
    assert (task["Type"], task["Priorite"], task["Technicien"], task["Info"]) == \
           ("Bug", "High", "Member 1", "détails")


def test_edit_with_only_id_does_nothing(api):
    t = api.add_task("Group A", "A", "2026-12-01")
    assert api.save_task_edit({"id": t["id"]}) is False


def test_empty_string_foreign_key_clears_value(api):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.save_task_edit({"id": t["id"], "Technicien": "Member 1"})
    api.save_task_edit({"id": t["id"], "Technicien": ""})
    assert api.get_tasks()[0]["Technicien"] is None


def test_delete_task_cascades_activities(api):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-12-01",
                      "End_Date": "2026-12-02", "Type": "Meeting"})
    api.delete_task(t["id"])
    assert api.get_tasks() == []
    assert api.repo.get_activities() == []


def _three_tasks(api):
    a = api.add_task("Group A", "A", "2026-12-03")
    b = api.add_task("Group B", "B", "2026-12-02")
    c = api.add_task("Group A", "C", "2026-12-01")
    api.save_task_edit({"id": a["id"], "Technicien": "Member 1"})
    api.save_task_edit({"id": b["id"], "Status": "Terminé"})
    return a, b, c


def test_get_tasks_ordered_by_deadline(api):
    _three_tasks(api)
    assert [t["Desc"] for t in api.get_tasks()] == ["C", "B", "A"]


def test_filter_single_and_multiple_values(api):
    _three_tasks(api)
    assert {t["Desc"] for t in api.get_tasks({"Groupe": ["Group B"]})} == {"B"}
    assert {t["Desc"] for t in api.get_tasks({"Groupe": ["Group A", "Group B"]})} == {"A", "B", "C"}
    assert {t["Desc"] for t in api.get_tasks({"Groupe": "Group B"})} == {"B"}  # rétrocompatibilité


def test_filter_columns_are_anded(api):
    _three_tasks(api)
    res = api.get_tasks({"Groupe": ["Group A"], "Technicien": ["Member 1"]})
    assert [t["Desc"] for t in res] == ["A"]


def test_filter_no_technicien_sentinel(api, tt):
    _three_tasks(api)
    res = api.get_tasks({"Technicien": [tt.FILTER_NO_TECHNICIEN]})
    assert {t["Desc"] for t in res} == {"B", "C"}


def test_filter_active_only_hides_terminé(api, tt):
    _three_tasks(api)
    res = api.get_tasks({"Status": [tt.FILTER_STATUS_ACTIVE_ONLY]})
    assert {t["Desc"] for t in res} == {"A", "C"}


def test_filter_unknown_value_returns_nothing(api):
    _three_tasks(api)
    assert api.get_tasks({"Groupe": ["inexistant"]}) == []


def test_write_actions_blocked_when_sync_dir_unreachable(api, tmp_path, tt):
    import shutil
    shutil.rmtree(api.sync_dir)
    with pytest.raises(tt.SyncConnectionError):
        api.add_task("Group A", "A", "2026-12-01")
