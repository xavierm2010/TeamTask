"""Application des changements venus d'autres postes, instantanés, corbeille, événements."""
import pytest

from teamtask.core.errors import BusinessRuleError, SyncWriteError, ValidationError
from teamtask.schema.records import RecordStore
from tests.engine.conftest import NOW


def mirror(schema, source_events, target):
    for e in source_events:
        target.apply_remote(schema, e)


@pytest.fixture
def pair(schema):
    """Deux « postes » : tout événement émis par A est rejoué sur B."""
    events = []
    a = RecordStore(listener=events.append)
    b = RecordStore()
    yield a, b, events
    a.close(); b.close()


def test_in_filter_with_none_means_or_empty(store, schema, people, make_task):
    one = make_task("assigned", assignee=people["Alice"])
    none = make_task("nobody")
    other = make_task("bob", assignee=people["Bob"])
    got = {r["id"] for r in store.list(schema, "task", filters={"assignee": [None, people["Alice"]]})}
    assert got == {one["id"], none["id"]}
    assert {r["id"] for r in store.list(schema, "task", filters={"assignee": [None]})} == {none["id"]}
    assert other["id"] not in got


def test_events_are_emitted_for_every_kind_of_change(schema):
    events = []
    s = RecordStore(listener=events.append)
    p = s.create(schema, "person", {"name": "A"})
    t = s.create(schema, "task", {"title": "T", "assignee": p["id"]}, now=NOW)
    s.update(schema, t["id"], {"title": "T2"})
    s.soft_delete(t["id"]); s.restore(t["id"]); s.purge(t["id"])
    assert [e["op"] for e in events] == ["create", "create", "update", "delete", "restore", "purge"]
    assert events[2]["changes"] == {"title": "T2"} and events[1]["record"]["display_id"] == "TASK-00001"


def test_remote_changes_replay_to_an_identical_state(pair, schema):
    a, b, events = pair
    p = a.create(schema, "person", {"name": "Alice"})
    t = a.create(schema, "task", {"title": "T", "assignee": p["id"], "priority": "high"}, now=NOW)
    act = a.create(schema, "activity", {"activity_type": "meeting", "start_date": "2026-11-16", "end_date": "2026-11-17"},
                   parent_id=t["id"])
    a.update(schema, t["id"], {"title": "T2", "priority": None})
    a.soft_delete(act["id"])
    mirror(schema, events, b)
    assert b.export_state()["records"] == a.export_state()["records"]
    mirror(schema, events, b)                                           # rejouer = sans effet (idempotent)
    assert b.export_state()["records"] == a.export_state()["records"]


def test_remote_apply_never_re_emits(schema):
    got = []
    b = RecordStore(listener=got.append)
    event = {"op": "create", "entity": "person", "record": {
        "id": "p1", "entity": "person", "data": {"name": "X"}, "created_at": "2026-11-14T10:00:00+00:00"}}
    b.apply_remote(schema, event)
    assert b.get("p1") and got == []


def test_remote_data_is_untrusted(schema):
    b = RecordStore()
    base = {"id": "t1", "entity": "task", "seq": 1, "display_id": "TASK-00001", "created_at": "2026-11-14T10:00:00+00:00"}
    b.apply_remote(schema, {"op": "create", "entity": "task", "record": {**base, "data": {"title": "ok", "nope": "x"}}})
    assert b.get("t1")["data"] == {"title": "ok"}                         # clé inconnue ignorée, pas insérée
    with pytest.raises(ValidationError):                                    # forme invalide : refusé
        b.apply_remote(schema, {"op": "create", "entity": "task", "record": {
            **base, "id": "t2", "seq": 2, "display_id": "TASK-00002", "data": {"title": "x", "due_date": "garbage"}}})
    with pytest.raises(ValidationError):
        b.apply_remote(schema, {"op": "update", "entity": "task", "id": "t1", "changes": {"priority": "not-an-option"}})
    with pytest.raises(Exception):
        b.apply_remote(schema, {"op": "drop_everything", "entity": "task"})
    assert b.get("t2") is None and "priority" not in b.get("t1")["data"]


def test_remote_history_is_accepted_even_if_the_schema_moved_on(pair, schema):
    a, b, events = pair
    t = a.create(schema, "task", {"title": "T", "priority": "low"}, now=NOW)
    schema.optionset("priority").get("low").active = False            # option désactivée depuis
    schema.entity("task").field("category").archived = True
    mirror(schema, events, b)
    assert b.get(t["id"])["data"]["priority"] == "low"


def test_remote_duplicate_display_id_is_refused(pair, schema):
    a, b, events = pair
    a.create(schema, "task", {"title": "one"}, now=NOW)
    other = RecordStore()
    other.create(schema, "task", {"title": "two"}, now=NOW)              # même TASK-00001 sur un autre poste
    mirror(schema, events, b)
    from teamtask.core.errors import BusinessRuleError
    with pytest.raises(BusinessRuleError):
        b.apply_remote(schema, {"op": "create", "entity": "task", "record": other.list(schema, "task")[0]})


def test_purged_records_are_not_resurrected(pair, schema):
    a, b, events = pair
    t = a.create(schema, "task", {"title": "T"}, now=NOW)
    a.purge(t["id"])
    mirror(schema, events, b)
    assert b.get(t["id"]) is None
    b.apply_remote(schema, events[0])                                    # un vieux « create » rejoué
    assert b.get(t["id"]) is None


def test_snapshot_merge_adds_updates_and_purges_without_regressions(schema, tmp_path):
    from teamtask.sync.counters import ClaimCounters          # compteurs PARTAGÉS, comme en production
    a, b = RecordStore(counters=ClaimCounters(tmp_path)), RecordStore(counters=ClaimCounters(tmp_path))
    t1 = a.create(schema, "task", {"title": "one"}, now=NOW)
    t2 = a.create(schema, "task", {"title": "two"}, now=NOW)
    b.merge_state(schema, a.export_state())                              # poste vide : rattrapage complet
    assert {r["data"]["title"] for r in b.list(schema, "task")} == {"one", "two"}
    a.update(schema, t1["id"], {"title": "one v2"}, now=None)
    a.purge(t2["id"])
    local_only = b.create(schema, "task", {"title": "local"}, now=NOW)
    b.merge_state(schema, a.export_state())
    titles = {r["data"]["title"] for r in b.list(schema, "task")}
    assert titles == {"one v2", "local"}                                 # maj appliquée, purgé supprimé, local conservé
    assert b.get(local_only["id"]) is not None
    snapshot = a.export_state()
    b.merge_state(schema, snapshot)
    assert {r["data"]["title"] for r in b.list(schema, "task")} == titles    # idempotent


def test_snapshot_merge_keeps_newer_local_data(schema):
    a, b = RecordStore(), RecordStore()
    t = a.create(schema, "task", {"title": "v1"}, now=NOW)
    b.merge_state(schema, a.export_state())
    stale = a.export_state()
    b.update(schema, t["id"], {"title": "newer on B"})
    b._conn.execute("UPDATE records SET updated_at = '2999-01-01T00:00:00+00:00' WHERE id = ?", (t["id"],))
    b.merge_state(schema, stale)
    assert b.get(t["id"])["data"]["title"] == "newer on B"


def test_listener_errors(schema):
    def failing(event):
        raise SyncWriteError("err.syncWriteFailed", detail="disk full")
    s = RecordStore(listener=failing)
    with pytest.raises(SyncWriteError):
        s.create(schema, "person", {"name": "X"})
    assert len(s.list(schema, "person")) == 1                            # l'écriture locale a bien eu lieu
    s.listener = lambda e: 1 / 0                                         # bug quelconque d'un abonné : ignoré
    s.create(schema, "person", {"name": "Y"})


def test_clear_resets_the_cache(store, schema):
    store.create(schema, "task", {"title": "T"}, now=NOW)
    store.clear()
    assert store.list(schema, "task") == [] and store.create(schema, "task", {"title": "N"}, now=NOW)["display_id"] == "TASK-00001"


def test_batch_event_is_applied_atomically_and_idempotently(schema):
    src, dst = RecordStore(), RecordStore()
    captured = []
    src.batch_listener = captured.append
    with src.transaction():
        src.create(schema, "task", {"title": "one"}, now=NOW)
        src.create(schema, "task", {"title": "two"}, now=NOW)
    assert len(captured) == 1 and len(captured[0]) == 2
    event = {"op": "batch", "events": captured[0]}
    dst.apply_remote(schema, event)
    dst.apply_remote(schema, event)
    assert {r["data"]["title"] for r in dst.list(schema, "task")} == {"one", "two"}


def test_malformed_or_nested_batch_is_rejected(schema):
    s = RecordStore()
    for bad in ({"op": "batch"}, {"op": "batch", "events": [{"op": "batch", "events": []}]}, {"op": "batch", "events": ["x"]}):
        with pytest.raises(BusinessRuleError):
            s.apply_remote(schema, bad)
