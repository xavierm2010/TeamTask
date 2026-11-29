"""Régressions : chaque test protège un défaut déjà corrigé (injection SQL, charge vide, valeurs orphelines…)."""
import json

import pytest

from teamtask.modules.workload import WorkloadService


# ---------- 1. Injection SQL par noms de colonnes ----------
def test_edit_rejects_unknown_column_names(api, tt):
    t = api.add_task("Group A", "Intact", "2026-12-01")
    with pytest.raises(tt.BusinessRuleError):
        api.save_task_edit({"id": t["id"], "Desc = 'pwn', Info": "x"})
    assert api.get_tasks()[0]["Desc"] == "Intact"


def test_edit_never_overwrites_numid(api):
    # Le client renvoie l'objet tâche complet (NumId inclus) : toléré mais ignoré.
    t = api.add_task("Group A", "A", "2026-12-01")
    api.save_task_edit({"id": t["id"], "NumId": 4242, "Info": "ok"})
    got = api.get_tasks()[0]
    assert (got["NumId"], got["Info"]) == (t["NumId"], "ok")


def test_add_activity_rejects_unknown_column_names(api, tt):
    t = api.add_task("Group A", "A", "2026-12-01")
    with pytest.raises(tt.BusinessRuleError):
        api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16",
                          "End_Date": "2026-11-17", "Type": "Meeting",
                          "Ref) VALUES ('x'); DROP TABLE Tache; --": "x"})
    assert len(api.get_tasks()) == 1


def test_malicious_sync_file_cannot_inject_sql(make_api, tmp_path):
    a = make_api("posteA", tmp_path / "shared")
    b = make_api("posteB", tmp_path / "shared")
    t = a.add_task("Group A", "Intact", "2026-12-01")
    b.check_for_updates()
    evil = {"action": "EDIT", "id": t["id"], "Desc = 'pwn', Info": "x"}
    (tmp_path / "shared" / "edit_evil.json").write_text(json.dumps(evil), encoding="utf-8")
    b.check_for_updates()
    assert b.get_tasks()[0]["Desc"] == "Intact"


def test_legit_columns_still_editable_through_sync(make_api, tmp_path):
    a = make_api("posteA", tmp_path / "shared")
    b = make_api("posteB", tmp_path / "shared")
    t = a.add_task("Group A", "A", "2026-12-01")
    a.save_task_edit({"id": t["id"], "Info": "ok", "Ref_Externe": "R1", "Demandeur": "Dana",
                      "Avis": "oui", "Deadline": "2027-01-01", "Desc": "A2"})
    b.check_for_updates()
    got = b.get_tasks()[0]
    assert (got["Info"], got["Ref_Externe"], got["Demandeur"], got["Avis"],
            got["Deadline"], got["Desc"]) == ("ok", "R1", "Dana", "oui", "2027-01-01", "A2")


# ---------- 2. Charge vide ----------
@pytest.mark.parametrize("raw", ["", "  ", None])
def test_empty_charge_is_stored_as_null(api, raw):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16",
                      "End_Date": "2026-11-18", "Type": "Meeting", "Charge": raw})
    assert api.repo.get_activities()[0]["Charge"] is None
    assert api.get_workload(2026)["matrix"] == {WorkloadService.UNASSIGNED: {"2026-S47": 10}}  # charge du type


def test_numeric_string_charge_is_converted(api):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16",
                      "End_Date": "2026-11-18", "Type": "Meeting", "Charge": "35"})
    assert api.repo.get_activities()[0]["Charge"] == 35


def test_invalid_charge_is_rejected(api, tt):
    t = api.add_task("Group A", "A", "2026-12-01")
    with pytest.raises(tt.BusinessRuleError):
        api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16",
                          "End_Date": "2026-11-18", "Type": "Meeting", "Charge": "beaucoup"})


def test_out_of_range_charge_is_rejected_by_the_schema(api):
    from teamtask.core.errors import ValidationError
    t = api.add_task("Group A", "A", "2026-12-01")
    with pytest.raises(ValidationError):
        api.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16", "End_Date": "2026-11-18",
                          "Type": "Meeting", "Charge": 250})


# ---------- 3. Mode administrateur ----------
def test_deleting_goes_to_the_trash_for_everyone_but_purging_needs_admin(api, tt, monkeypatch):
    t = api.add_task("Group A", "A", "2026-12-01")
    api.schema_apply(api.get_ui_schema()["revision"], [{"op": "set_settings", "settings": {"admins": ["someone-else"]}}])
    monkeypatch.delenv("TEAMTASK_ADMIN", raising=False)
    assert api.is_admin() is False
    api.delete_task(t["id"])                                   # restaurable : ouvert à tous
    assert api.get_tasks() == []
    with pytest.raises(tt.BusinessRuleError):
        api.purge_record(t["id"])                              # destruction définitive : administrateurs seulement
    monkeypatch.setenv("TEAMTASK_ADMIN", "1")
    assert api.is_admin() is True
    api.purge_record(t["id"])
    assert api.get_trash() == []


# ---------- 4. Valeurs par défaut génériques ----------
def test_a_fresh_installation_contains_no_people_and_no_business_values(tmp_path, tt):
    from teamtask.core.config import AppConfig
    fresh = tt.Api(AppConfig.for_data_dir(tmp_path / "fresh", language="en"))
    settings = fresh.get_global_settings()
    assert settings["Technicien"] == []
    assert settings["Status"] and settings["Priorite"]            # des listes de départ génériques existent
    assert fresh.get_status_semantics() == {"initial": "To do", "final": "Done"}
