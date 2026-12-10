"""Caractérisation : synchronisation multi-postes par fichiers, compaction, claims."""
import json
import os


def two_posts(make_api, tmp_path):
    shared = tmp_path / "shared"
    return make_api("posteA", shared), make_api("posteB", shared)


def test_task_created_on_a_appears_on_b(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    t = a.add_task("Group A", "Partagée", "2026-12-01")
    assert b.get_tasks() == []
    assert b.check_for_updates() is True
    got = b.get_tasks()[0]
    assert (got["id"], got["NumId"], got["Desc"]) == (t["id"], t["NumId"], "Partagée")
    assert b.check_for_updates() is False   # idempotent


def test_edit_and_delete_propagate(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    t = a.add_task("Group A", "X", "2026-12-01")
    b.check_for_updates()
    a.save_task_edit({"id": t["id"], "Status": "En cours", "Technicien": "Member 1"})
    b.check_for_updates()
    got = b.get_tasks()[0]
    assert (got["Status"], got["Technicien"]) == ("En cours", "Member 1")
    a.delete_task(t["id"])
    b.check_for_updates()
    assert b.get_tasks() == []


def test_activities_and_conges_propagate(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    t = a.add_task("Group A", "X", "2026-12-01")
    a.add_activity({"Tache_id": t["id"], "Start_Date": "2026-11-16",
                    "End_Date": "2026-11-18", "Type": "Meeting"})
    a.add_conge("Member 2", "2026-11-23", "2026-11-28")
    b.check_for_updates()
    assert len(b.repo.get_activities()) == 1
    assert len(b.get_conges()) == 1


def test_numids_are_unique_across_posts(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    ids = [a.add_task("Group A", "a1", "2026-12-01")["NumId"],
           b.add_task("Group A", "b1", "2026-12-01")["NumId"],
           a.add_task("Group A", "a2", "2026-12-01")["NumId"],
           b.add_task("Group A", "b2", "2026-12-01")["NumId"]]
    assert sorted(ids) == [1, 2, 3, 4]


def test_shared_counters_live_in_the_sync_folder(make_api, tmp_path):
    a, _ = two_posts(make_api, tmp_path)
    a.add_task("Group A", "x", "2026-12-01")
    assert os.listdir(tmp_path / "shared" / "v2" / "claims" / "task" / "all") == ["000000001.claim"]


def test_compaction_creates_a_snapshot_and_a_new_post_rebuilds(make_api, tmp_path):
    a, _ = two_posts(make_api, tmp_path)
    a.sync.max_files_threshold = 3
    for i in range(5):
        a.add_task("Group A", f"t{i}", "2026-12-01")
    a.check_for_updates()   # déclenche la compaction
    shared = tmp_path / "shared"
    assert (shared / "v2" / "snapshot.json").exists()
    c = make_api("posteC", shared)
    c.check_for_updates()
    assert sorted(t["Desc"] for t in c.get_tasks()) == [f"t{i}" for i in range(5)]


def test_consistency_ok_then_detects_local_only_item(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    a.add_task("Group A", "x", "2026-12-01")
    a.check_for_updates()
    b.check_for_updates()
    assert a.check_sync_integrity()["ok"] is True and b.check_sync_integrity()["ok"] is True
    # Enregistrement présent en base locale mais absent du dossier partagé
    b.records._conn.execute("INSERT INTO records (id, entity, data, created_at, updated_at) "
                            "VALUES ('orphan-1', 'task', '{}', 'x', 'x')")
    report = b.check_sync_integrity()
    assert report["ok"] is False
    assert report["missing_in_folder"] == {"task": ["orphan-1"]}


def test_reset_local_cache_rebuilds_the_db_from_the_folder(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    a.sync.max_files_threshold = 3
    for i in range(5):
        a.add_task("Group A", f"t{i}", "2026-12-01")
    a.check_for_updates()                          # compaction : une partie de l'état n'est plus que dans le snapshot
    a.add_task("Group A", "after", "2026-12-01")
    b.check_for_updates()
    b.records._conn.execute("INSERT INTO records (id, entity, data, created_at, updated_at) "
                            "VALUES ('orphan-1', 'task', '{}', 'x', 'x')")
    b.records._conn.execute("DELETE FROM records WHERE id = (SELECT id FROM records WHERE entity = 'task' LIMIT 1)")
    assert b.check_sync_integrity()["ok"] is False

    report = b.reset_local_cache()

    assert report["ok"] is True
    assert sorted(t["Desc"] for t in b.get_tasks()) == sorted([f"t{i}" for i in range(5)] + ["after"])
    assert b.check_for_updates() is False          # rien n'est rejoué deux fois
    b.add_task("Group A", "new on b", "2026-12-01")   # la base recréée reste utilisable et publiée
    a.check_for_updates()
    assert "new on b" in [t["Desc"] for t in a.get_tasks()]


def test_unreadable_sync_file_is_quarantined_and_never_blocks(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    bad = tmp_path / "shared" / "v2" / "events" / "00000000T000000000000Z_x_0001.json"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("{pas du json", encoding="utf-8")
    os.utime(bad, (1, 1))                          # ancien : ce n'est pas une copie en cours
    a.add_task("Group A", "ok", "2026-12-01")
    b.check_for_updates()
    assert [t["Desc"] for t in b.get_tasks()] == ["ok"]
    assert (tmp_path / "shared" / "v2" / "quarantine" / bad.name).exists()


def test_unknown_files_at_the_folder_root_are_ignored(make_api, tmp_path):
    """Des fichiers étrangers à la racine du dossier de synchro (add_*.json) ne sont jamais interprétés."""
    a, b = two_posts(make_api, tmp_path)
    legacy = tmp_path / "shared" / "add_old.json"
    legacy.write_text(json.dumps({"action": "ADD", "id": "x", "Groupe": "Group A"}), encoding="utf-8")
    a.add_task("Group A", "ok", "2026-12-01")
    b.check_for_updates()
    assert [t["Desc"] for t in b.get_tasks()] == ["ok"] and legacy.exists()


def test_a_second_workstation_does_not_duplicate_people(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)               # chacun a enregistré la même liste de personnes
    a.check_for_updates(); b.check_for_updates()
    names = [n for n, _ in b.get_global_settings()["Technicien"]]
    assert sorted(names) == ["Member 1", "Member 2", "Member 3"]


def test_global_settings_are_shared_between_posts(make_api, tmp_path):
    a, b = two_posts(make_api, tmp_path)
    a.save_global_settings({"Groupe": ["Group A", "Group B", "Group Z"]})
    assert "Group Z" in b.get_global_settings()["Groupe"]
