"""Comportements du moteur de schéma (champs, listes, identifiants, historique) vus à travers la façade de test."""
import json

import pytest


def settings(api, **lists):
    api.save_global_settings({**api.get_global_settings(), **lists})


def test_displayed_id_never_changes_when_a_field_changes(api):
    t = api.add_task("Group A", "Stable", "2026-12-01")
    before = api.get_tasks()[0]["DisplayId"]
    api.save_task_edit({"id": t["id"], "Groupe": "Group B", "Desc": "Renamed", "Type": "Bug"})
    got = api.get_tasks()[0]
    assert got["DisplayId"] == before == "TASK-00001" and got["Groupe"] == "Group B"


def test_removing_a_list_value_keeps_the_data_and_readding_restores_it(api):
    t = api.add_task("Group A", "T", "2026-12-01")
    api.save_task_edit({"id": t["id"], "Type": "Bug"})
    settings(api, Type=["Feature"])                                      # « Bug » retiré de la liste
    assert api.get_global_settings()["Type"] == ["Feature"]
    assert api.get_tasks()[0]["Type"] == "Bug"                           # la tâche garde sa valeur
    api.save_task_edit({"id": t["id"], "Desc": "edited"})                # et reste modifiable
    assert api.get_tasks()[0]["Type"] == "Bug"
    settings(api, Type=["Feature", "Bug"])                               # remis : même option, mêmes données
    assert api.get_global_settings()["Type"] == ["Feature", "Bug"]


def test_removed_value_cannot_be_newly_assigned(api, tt):
    from teamtask.core.errors import ValidationError
    t = api.add_task("Group A", "T", "2026-12-01")
    settings(api, Type=["Feature"])
    with pytest.raises(ValidationError):
        api.save_task_edit({"id": t["id"], "Type": "Bug"})


def test_status_semantics_come_from_the_list_not_from_names(api):
    assert api.get_status_semantics() == {"initial": "A faire", "final": "Terminé"}
    settings(api, Status=["Open", "Working", "Closed"])
    assert api.get_status_semantics() == {"initial": "Open", "final": "Closed"}
    assert api.add_task("Group A", "T", "2026-12-01") and api.get_tasks()[0]["Status"] == "Open"


def test_active_only_filter_uses_the_final_state(api, tt):
    settings(api, Status=["Open", "Closed"])
    a = api.add_task("Group A", "a", "2026-12-01")
    b = api.add_task("Group A", "b", "2026-12-02")
    api.save_task_edit({"id": b["id"], "Status": "Closed"})
    got = api.get_tasks({"Status": [tt.FILTER_STATUS_ACTIVE_ONLY]})
    assert [t["id"] for t in got] == [a["id"]]


def test_no_final_state_means_active_only_shows_everything(api, tt):
    settings(api, Status=["Open", "Working"])                            # aucun nom reconnu comme « final »
    api.add_task("Group A", "a", "2026-12-01")
    assert api.get_status_semantics()["final"] is None
    assert len(api.get_tasks({"Status": [tt.FILTER_STATUS_ACTIVE_ONLY]})) == 1


def test_unassigned_filter_can_be_combined_with_a_person(api, tt):
    a = api.add_task("Group A", "mine", "2026-12-01")
    api.add_task("Group A", "nobody", "2026-12-02")
    b = api.add_task("Group A", "other", "2026-12-03")
    api.save_task_edit({"id": a["id"], "Technicien": "Member 1"})
    api.save_task_edit({"id": b["id"], "Technicien": "Member 2"})
    got = api.get_tasks({"Technicien": [tt.FILTER_NO_TECHNICIEN, "Member 1"]})
    assert {t["Desc"] for t in got} == {"mine", "nobody"}


def test_deleting_a_task_goes_to_the_trash_and_can_be_restored(api):
    t = api.add_task("Group A", "T", "2026-12-01")
    api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16", "End_Date": "2026-11-17", "Type": "Meeting"})
    api.delete_task(t["id"])
    assert api.get_tasks() == [] and api.repo.get_activities() == []
    api.records.restore(t["id"])
    assert len(api.get_tasks()) == 1 and len(api.repo.get_activities()) == 1


def test_an_activity_can_be_moved_to_another_task_and_it_syncs(make_api, tmp_path):
    a = make_api("A", tmp_path / "shared")
    b = make_api("B", tmp_path / "shared")
    t1 = a.add_task("Group A", "one", "2026-12-01")
    t2 = a.add_task("Group A", "two", "2026-12-01")
    a.add_activity({"Tache_id": t1["id"], "Start_Date": "2026-11-16", "End_Date": "2026-11-17", "Type": "Meeting"})
    act = a.repo.get_activities()[0]
    a.update_activity(act["id"], t2["id"], "2026-11-16", "2026-11-17")
    assert a.repo.get_activities()[0]["Tache_id"] == t2["id"]
    b.check_for_updates()
    assert b.repo.get_activities()[0]["Tache_id"] == t2["id"]


def test_activity_types_keep_load_and_colour(api):
    settings(api, ActiviteType=[["Meeting", 15, "#112233"], ["Deep work", 60, "#445566"]])
    assert api.get_global_settings()["ActiviteType"] == [["Meeting", 15, "#112233"], ["Deep work", 60, "#445566"]]


def test_people_are_kept_when_removed_from_the_list_and_tasks_still_show_them(api):
    t = api.add_task("Group A", "T", "2026-12-01")
    api.save_task_edit({"id": t["id"], "Technicien": "Member 2"})
    settings(api, Technicien=[["Member 1", "1"]])
    assert api.get_tasks()[0]["Technicien"] == "Member 2"                # la référence n'est pas perdue
    assert dict(api.get_global_settings()["Technicien"])["Member 2"] == "0"


def test_the_schema_is_shared_and_conflicts_are_not_silently_lost(make_api, tmp_path):
    a = make_api("A", tmp_path / "shared")
    b = make_api("B", tmp_path / "shared")
    settings(a, Groupe=["Group A", "Group B", "From A"])
    settings(b, Priorite=["High", "Low", "From B"])                      # B repart toujours de la révision courante
    merged = a.get_global_settings()
    assert "From A" in merged["Groupe"] and "From B" in merged["Priorite"]


def test_newer_data_format_is_reported_as_outdated(api, tmp_path):
    path = tmp_path / "shared" / "config" / "schema.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["format"] = 99
    path.write_text(json.dumps(data), encoding="utf-8")
    assert api.get_version_status()["status"] == "outdated"


def test_switching_the_sync_folder_starts_a_clean_cache(make_api, tmp_path):
    api = make_api("A", tmp_path / "one")
    api.add_task("Group A", "in folder one", "2026-12-01")
    assert api.save_settings({"sync_dir": str(tmp_path / "two")})["success"]
    assert api.get_tasks() == []                                          # chaque dossier = son propre jeu de données
    api.save_settings({"sync_dir": str(tmp_path / "one")})
    api.check_for_updates()
    assert [t["Desc"] for t in api.get_tasks()] == ["in folder one"]


def test_workload_is_computed_from_engine_data_across_posts(make_api, tmp_path):
    a = make_api("A", tmp_path / "shared")
    b = make_api("B", tmp_path / "shared")
    t = a.add_task("Group A", "T", "2026-12-31")
    a.save_task_edit({"id": t["id"], "Technicien": "Member 1"})
    a.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16", "End_Date": "2026-11-18", "Type": "Development"})
    b.check_for_updates()
    assert b.get_workload(2026)["matrix"]["Member 1"]["2026-S47"] == 50
