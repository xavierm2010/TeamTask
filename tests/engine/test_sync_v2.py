"""Protocole de synchronisation v2 : deux postes réels sur un même dossier partagé."""
import json
import os
import time

import pytest

from teamtask.core.errors import SyncWriteError
from teamtask.schema.defaults import default_schema
from teamtask.schema.records import RecordStore
from teamtask.schema.store import SchemaStore
from teamtask.sync.counters import ClaimCounters
from teamtask.sync.events import SyncEngine


class Post:
    """Un poste : base locale + moteur de synchro sur le dossier partagé."""

    def __init__(self, shared, name):
        self.shared = shared
        self.schema_store = SchemaStore(shared)
        self.schema_store.load_or_initialize(default_schema)
        self.records = RecordStore(counters=ClaimCounters(shared / "v2" / "claims"))
        self.sync = SyncEngine(shared, self.records, lambda force=False: self.schema_store.load(), origin=name)
        self.records.listener = self.sync.publish
        self.records.batch_listener = self.sync.publish_batch

    @property
    def schema(self):
        return self.schema_store.load()

    def titles(self, entity="task"):
        return sorted(r["data"].get("title", r["data"].get("name")) for r in self.records.list(self.schema, entity))


@pytest.fixture
def posts(tmp_path):
    shared = tmp_path / "shared"
    return Post(shared, "pa"), Post(shared, "pb")


def test_changes_flow_between_posts_in_both_directions(posts):
    a, b = posts
    a.records.create(a.schema, "task", {"title": "from A"})
    assert b.sync.pull() is True and b.titles() == ["from A"]
    assert b.sync.pull() is False                                   # rien de nouveau
    b.records.create(b.schema, "task", {"title": "from B"})
    a.sync.pull()
    assert a.titles() == b.titles() == ["from A", "from B"]


def test_own_events_are_not_replayed(posts):
    a, _ = posts
    t = a.records.create(a.schema, "task", {"title": "x"})
    a.records.update(a.schema, t["id"], {"title": "y"})
    assert a.sync.pull() is False and a.titles() == ["y"]


def test_display_ids_are_unique_across_posts(posts):
    a, b = posts
    got = [p.records.create(p.schema, "task", {"title": "t"})["display_id"] for p in (a, b, a, b)]
    assert sorted(got) == ["TASK-00001", "TASK-00002", "TASK-00003", "TASK-00004"]
    a.sync.pull(); b.sync.pull()
    assert a.titles() == b.titles() and len(a.titles()) == 4


def test_events_are_applied_in_time_order_not_by_file_prefix(posts):
    a, b = posts
    t = a.records.create(a.schema, "task", {"title": "v0"})
    for v in ("v1", "v2", "v3"):
        a.records.update(a.schema, t["id"], {"title": v})
    a.records.soft_delete(t["id"]); a.records.restore(t["id"])
    b.sync.pull()
    assert b.records.get(t["id"])["data"]["title"] == "v3" and not b.records.get(t["id"])["deleted_at"]


def test_event_names_are_strictly_increasing_even_if_the_clock_stalls(posts, monkeypatch):
    a, _ = posts
    import teamtask.sync.events as ev
    frozen = ev.datetime.now(ev.timezone.utc)
    class FrozenClock(ev.datetime):
        @classmethod
        def now(cls, tz=None):
            return frozen
    monkeypatch.setattr(ev, "datetime", FrozenClock)
    for i in range(5):
        a.records.create(a.schema, "task", {"title": f"t{i}"})
    names = a.sync._list_events()
    assert names == sorted(names) and len(set(names)) == 5


def test_unreadable_file_is_quarantined_after_the_grace_period_and_never_blocks(posts):
    a, b = posts
    a.records.create(a.schema, "task", {"title": "ok"})
    bad = b.sync.events_dir / "00000000T000000000000Z_evil_0001.json"
    bad.write_text("{not json", encoding="utf-8")
    old = time.time() - 3600
    os.utime(bad, (old, old))
    assert b.sync.pull() is True
    assert b.titles() == ["ok"] and b.sync.quarantined == 1
    assert (b.sync.quarantine_dir / bad.name).exists() and not bad.exists()
    assert (b.sync.quarantine_dir / (bad.name + ".reason.txt")).exists()


def test_a_file_being_copied_is_retried_not_quarantined(posts):
    a, b = posts
    partial = b.sync.events_dir
    partial.mkdir(parents=True, exist_ok=True)
    (partial / "99990101T000000000000Z_x_0001.json").write_text('{"op": "cre', encoding="utf-8")   # écriture en cours
    b.sync.pull()
    assert b.sync.quarantined == 0 and (partial / "99990101T000000000000Z_x_0001.json").exists()


@pytest.mark.parametrize("payload", [
    {"op": "create", "entity": "task", "record": {"id": "x", "entity": "task", "data": {"due_date": "garbage"},
                                                  "created_at": "2026-01-01T00:00:00+00:00"}},
    {"op": "explode", "entity": "task"},
    {"op": "update", "entity": "task", "id": "ghost", "changes": {"priority": "bogus"}},
    {"op": "create", "entity": "nonexistent", "record": {"id": "y", "entity": "nonexistent", "data": {}, "created_at": "x"}},
    ["not", "an", "object"],
])
def test_malicious_or_invalid_events_are_quarantined_and_harmless(posts, payload):
    a, b = posts
    a.records.create(a.schema, "task", {"title": "ok"})
    (b.sync.events_dir / "20990101T000000000000Z_evil_0001.json").write_text(json.dumps(payload), encoding="utf-8")
    b.sync.pull()
    assert b.titles() == ["ok"]
    assert b.records.get("x") is None and b.records.get("y") is None


def test_sql_in_event_keys_is_inert(posts):
    a, b = posts
    t = a.records.create(a.schema, "task", {"title": "Intact"})
    b.sync.pull()
    evil = {"op": "update", "entity": "task", "id": t["id"], "changes": {"title = 'pwn', x": "y", "title": "ok2"}}
    (b.sync.events_dir / "20990101T000000000000Z_evil_0001.json").write_text(json.dumps(evil), encoding="utf-8")
    b.sync.pull()
    assert b.records.get(t["id"])["data"] == {"title": "ok2", "status": "todo"}


def test_a_changed_schema_is_picked_up_before_applying_events(posts):
    """A ajoute une option puis l'utilise : B doit recharger le schéma pour accepter la donnée."""
    a, b = posts
    from teamtask.schema.editor import SchemaEditor
    ed = SchemaEditor(a.schema, a.records)
    ed.add_option("priority", "Critical", id="critical")
    a.schema_store.commit(ed)
    a.records.create(a.schema, "task", {"title": "urgent", "priority": "critical"})
    b.sync.pull()
    assert b.records.list(b.schema, "task")[0]["data"]["priority"] == "critical" and b.sync.quarantined == 0


def test_write_failure_is_reported_but_local_write_survives(posts, monkeypatch):
    a, _ = posts
    import teamtask.sync.events as ev
    monkeypatch.setattr(ev.os, "replace", lambda *x: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(SyncWriteError):
        a.records.create(a.schema, "task", {"title": "local only"})
    assert a.titles() == ["local only"]


def test_unreachable_folder_means_no_pull_and_no_publish(posts, tmp_path):
    a, _ = posts
    import shutil
    shutil.rmtree(a.shared)
    assert a.sync.pull() is False
    with pytest.raises(SyncWriteError):
        a.sync.publish({"op": "delete", "id": "x", "entity": "task"})
    assert a.sync.verify_consistency()["ok"] is True


# ---------- compaction ----------
def test_compaction_writes_a_snapshot_and_removes_covered_files(posts):
    a, b = posts
    a.sync.max_files_threshold = 3
    for i in range(6):
        a.records.create(a.schema, "task", {"title": f"t{i}"})
    a.sync.pull()
    assert a.sync.snapshot_path.exists() and a.sync._list_events() == []
    assert not (a.sync.base / "compaction.lock").exists()
    b.sync.pull()                                                   # B n'avait rien reçu : tout vient de l'instantané
    assert b.titles() == [f"t{i}" for i in range(6)]


def test_a_new_post_rebuilds_from_snapshot_plus_remaining_events(posts, tmp_path):
    a, _ = posts
    a.sync.max_files_threshold = 2
    for i in range(4):
        a.records.create(a.schema, "task", {"title": f"old{i}"})
    a.sync.pull()
    a.records.create(a.schema, "task", {"title": "after"})
    c = Post(a.shared, "pc")
    c.sync.pull()
    assert c.titles() == sorted([f"old{i}" for i in range(4)] + ["after"])
    assert c.sync.verify_consistency()["ok"] is True


def test_peer_that_missed_compacted_events_catches_up_including_deletions_and_purges(posts):
    a, b = posts
    t1 = a.records.create(a.schema, "task", {"title": "keep"})
    t2 = a.records.create(a.schema, "task", {"title": "delete me"})
    t3 = a.records.create(a.schema, "task", {"title": "purge me"})
    b.sync.pull()
    a.records.update(a.schema, t1["id"], {"title": "keep v2"})
    a.records.soft_delete(t2["id"])
    a.records.purge(t3["id"])
    a.sync.max_files_threshold = 2
    a.sync.pull()                                                   # compaction : les fichiers disparaissent
    assert a.sync._list_events() == []
    b.sync.pull()
    assert b.titles() == ["keep v2"] and b.records.get(t3["id"]) is None
    assert b.records.get(t2["id"])["deleted_at"]


def test_events_covered_by_a_snapshot_are_not_replayed_over_it(posts):
    """Un fichier encore présent mais déjà inclus dans l'instantané ne doit pas écraser une valeur plus récente."""
    a, b = posts
    t = a.records.create(a.schema, "task", {"title": "v0"})
    a.records.update(a.schema, t["id"], {"title": "v1"})
    a.records.update(a.schema, t["id"], {"title": "v2"})
    saved = {n: (a.sync.events_dir / n).read_bytes() for n in a.sync._list_events()}
    a.sync.max_files_threshold = 1
    a.sync.pull()
    for n, content in saved.items():                                 # la suppression n'avait pas encore eu lieu côté B
        (a.sync.events_dir / n).write_bytes(content)
    b.sync.pull()
    assert b.records.get(t["id"])["data"]["title"] == "v2"


def test_a_held_compaction_lock_prevents_a_second_compaction(posts):
    a, _ = posts
    a.sync.max_files_threshold = 1
    for i in range(3):
        a.records.create(a.schema, "task", {"title": f"t{i}"})
    (a.sync.base / "compaction.lock").write_text("x")
    a.sync.pull()
    assert not a.sync.snapshot_path.exists() and len(a.sync._list_events()) == 3


def test_a_stale_compaction_lock_is_cleared_then_compaction_runs_next_time(posts):
    a, _ = posts
    a.sync.max_files_threshold = 1
    for i in range(3):
        a.records.create(a.schema, "task", {"title": f"t{i}"})
    lock = a.sync.base / "compaction.lock"
    lock.write_text("x")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    a.sync.pull(); a.sync.pull()
    assert a.sync.snapshot_path.exists()


def test_compaction_refuses_to_snapshot_an_incomplete_state(posts):
    a, b = posts
    b.records.create(b.schema, "task", {"title": "unseen by A yet"})
    a.sync.max_files_threshold = 0
    a.sync._try_compaction()                                          # A n'a pas encore appliqué le fichier de B
    assert not a.sync.snapshot_path.exists()


# ---------- cohérence ----------
def test_consistency_report(posts):
    a, b = posts
    t = a.records.create(a.schema, "task", {"title": "x"})
    b.sync.pull()
    assert a.sync.verify_consistency()["ok"] and b.sync.verify_consistency()["ok"]
    b.records._conn.execute("INSERT INTO records (id, entity, data, created_at, updated_at) VALUES ('orphan', 'task', '{}', 'x', 'x')")
    report = b.sync.verify_consistency()
    assert report["ok"] is False and report["missing_in_folder"] == {"task": ["orphan"]}
    b.records._conn.execute("DELETE FROM records WHERE id = ?", (t["id"],))
    assert b.sync.verify_consistency()["missing_in_db"] == {"task": [t["id"]]}


def test_reset_clears_the_cache_and_replays_everything(posts):
    a, b = posts
    a.records.create(a.schema, "task", {"title": "x"})
    b.sync.pull()
    b.sync.reset()
    assert b.titles() == []
    b.sync.pull()
    assert b.titles() == ["x"]


def test_one_operation_with_many_changes_is_one_file_and_reaches_the_other_post(posts):
    a, b = posts
    with a.records.transaction():
        for i in range(5):
            a.records.create(a.schema, "task", {"title": f"bulk {i}"})
    files = list((a.shared / "v2" / "events").glob("*.json"))
    assert len(files) == 1
    assert b.sync.pull() is True
    assert b.titles() == [f"bulk {i}" for i in range(5)]
