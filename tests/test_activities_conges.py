"""Caractérisation : activités, congés, blocage de planification."""
import pytest


@pytest.fixture
def task(api):
    t = api.add_task("Group A", "Tâche", "2026-12-31")
    api.save_task_edit({"id": t["id"], "Technicien": "Member 1"})
    return t


def _act(task, start="2026-11-16", end="2026-11-20", **extra):
    return {"Tache_id": task["id"], "Start_Date": start, "End_Date": end,
            "Type": "Meeting", **extra}


def test_add_update_delete_activity(api, task):
    api.add_activity(_act(task, Ref="WR-1", Charge=30))
    act = api.repo.get_activities()[0]
    assert (act["Type"], act["Ref"], act["Charge"]) == ("Meeting", "WR-1", 30)

    api.update_activity(act["id"], task["id"], "2026-11-23T00:00:00", "2026-11-27T00:00:00")
    moved = api.repo.get_activities()[0]
    assert (moved["Start_Date"], moved["End_Date"]) == ("2026-11-23", "2026-11-27")
    assert (moved["Type"], moved["Ref"], moved["Charge"]) == ("Meeting", "WR-1", 30)  # inchangés au drag&drop

    api.delete_activity(act["id"])
    assert api.repo.get_activities() == []


def test_iso_datetime_is_cleaned_on_add(api, task):
    api.add_activity(_act(task, start="2026-11-16T00:00:00", end="2026-11-17T00:00:00"))
    act = api.repo.get_activities()[0]
    assert (act["Start_Date"], act["End_Date"]) == ("2026-11-16", "2026-11-17")


def test_scheduler_data_respects_filters(api, task):
    other = api.add_task("Group B", "Autre", "2026-12-31")
    api.add_activity(_act(task))
    api.add_activity(_act(other))
    data = api.get_scheduler_data({"Groupe": ["Group A"]})
    assert [r["id"] for r in data["resources"]] == [task["id"]]
    assert len(data["events"]) == 1


def test_conge_overlap_blocks_activity(api, task, tt):
    api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    with pytest.raises(tt.BusinessRuleError):
        api.add_activity(_act(task, "2026-11-18", "2026-11-19"))
    assert api.repo.get_activities() == []


def test_conge_end_bound_is_exclusive(api, task):
    api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    api.add_activity(_act(task, "2026-11-21", "2026-11-23"))  # commence le jour de fin : autorisé
    assert len(api.repo.get_activities()) == 1


def test_conge_blocks_move_of_existing_activity(api, task, tt):
    api.add_activity(_act(task, "2026-11-02", "2026-11-04"))
    act = api.repo.get_activities()[0]
    api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    with pytest.raises(tt.BusinessRuleError):
        api.update_activity(act["id"], task["id"], "2026-11-17", "2026-11-18")


def test_unassigned_task_is_never_blocked(api):
    t = api.add_task("Group A", "Sans tech", "2026-12-31")
    api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    api.add_activity(_act(t, "2026-11-17", "2026-11-18"))
    assert len(api.repo.get_activities()) == 1


def test_conge_crud_and_scheduler_data(api):
    c = api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    api.update_conge(c["id"], "Member 2", "2026-11-23", "2026-11-28")
    conges = api.get_conges()
    assert [(x["Technicien"], x["Start_Date"]) for x in conges] == [("Member 2", "2026-11-23")]
    data = api.get_conge_scheduler_data()
    assert {r["id"] for r in data["resources"]} >= {"Member 1", "Member 2"}  # actifs
    assert "Member 3" not in {r["id"] for r in data["resources"]}            # inactif sans congé
    api.delete_conge(c["id"])
    assert api.get_conges() == []


def test_update_conge_requires_technicien(api, tt):
    c = api.add_conge("Member 1", "2026-11-16", "2026-11-21")
    with pytest.raises(tt.BusinessRuleError):
        api.update_conge(c["id"], "", "2026-11-16", "2026-11-21")
