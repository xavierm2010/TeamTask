"""Caractérisation : calcul de charge hebdomadaire."""
import pytest

from teamtask.modules.workload import WorkloadService


@pytest.fixture
def task(api):
    t = api.add_task("Group A", "Tâche", "2026-12-31")
    api.save_task_edit({"id": t["id"], "Technicien": "Member 1"})
    return t


def _act(task, start, end, typ="Meeting", **extra):
    return {"Tache_id": task["id"], "Start_Date": start, "End_Date": end, "Type": typ, **extra}


def test_standard_load_comes_from_activity_type(api, task):
    api.add_activity(_act(task, "2026-11-16", "2026-11-18"))  # semaine ISO 47
    w = api.get_workload(2026)
    assert w["matrix"]["Member 1"]["2026-S47"] == 10


def test_explicit_charge_overrides_type(api, task):
    api.add_activity(_act(task, "2026-11-16", "2026-11-18", Charge=35))
    assert api.get_workload(2026)["matrix"]["Member 1"]["2026-S47"] == 35


def test_load_applies_on_every_week_spanned(api, task):
    api.add_activity(_act(task, "2026-11-16", "2026-11-30"))  # fin exclusive : S47 et S48
    m = api.get_workload(2026)["matrix"]["Member 1"]
    assert (m["2026-S47"], m["2026-S48"]) == (10, 10)
    assert "2026-S49" not in m


def test_loads_accumulate(api, task):
    api.add_activity(_act(task, "2026-11-16", "2026-11-18", typ="Development"))
    api.add_activity(_act(task, "2026-11-17", "2026-11-19"))
    assert api.get_workload(2026)["matrix"]["Member 1"]["2026-S47"] == 60


def test_conge_adds_20_percent_per_working_day(api, task):
    api.add_conge("Member 1", "2026-11-16", "2026-11-19")  # lun-mar-mer
    w = api.get_workload(2026)
    assert w["matrix"]["Member 1"]["2026-S47"] == 60
    assert w["absences"]["Member 1"] == ["2026-S47"]


def test_full_week_of_conge_is_capped_at_100(api, task):
    api.add_conge("Member 1", "2026-11-16", "2026-11-23")
    assert api.get_workload(2026)["matrix"]["Member 1"]["2026-S47"] == 100


def test_weekend_conge_days_do_not_count(api, task):
    api.add_conge("Member 1", "2026-11-21", "2026-11-23")  # sam-dim
    assert "Member 1" not in api.get_workload(2026)["matrix"]


def test_active_people_listed_even_without_load(api):
    w = api.get_workload(2026)
    assert "Member 1" in w["people"] and "Member 3" not in w["people"]


def test_year_with_53_iso_weeks(api):
    assert len(api.get_workload(2026)["weeks"]) == 53   # 2026 a 53 semaines ISO
    assert len(api.get_workload(2025)["weeks"]) == 52


def test_unassigned_activity_goes_to_unassigned_bucket(api):
    t = api.add_task("Group A", "Libre", "2026-12-31")
    api.add_activity(_act(t, "2026-11-16", "2026-11-18"))
    assert WorkloadService.UNASSIGNED in api.get_workload(2026)["people"]
