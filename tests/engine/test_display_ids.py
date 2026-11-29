"""Identifiants affichés : gabarits, compteurs, stabilité, alias."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from teamtask.core.errors import SchemaError, ValidationError
from teamtask.schema import display_id
from teamtask.schema.editor import SchemaEditor
from teamtask.schema.records import RecordStore
from teamtask.sync.counters import ClaimCounters
from tests.engine.conftest import NOW


def new_task(store, schema, title="T", now=NOW, **kw):
    return store.create(schema, "task", {"title": title, **kw}, now=now)


def test_default_template_is_a_simple_unique_id(store, schema):
    assert [new_task(store, schema)["display_id"] for _ in range(3)] == ["TASK-00001", "TASK-00002", "TASK-00003"]


def test_technical_id_is_a_stable_uuid_independent_of_display_id(store, schema):
    task = new_task(store, schema)
    assert len(task["id"]) == 36 and task["id"] != task["display_id"]


@pytest.mark.parametrize("template,expected", [
    ("{year}-{seq:4}", "2026-0001"), ("{yy}/{seq}", "26/1"), ("T{seq:3}-{field:category}", "T001-FEAT"),
    ("{field:status}-{seq:2}", "To-do-01"),
])
def test_template_rendering(store, schema, template, expected):
    ed = SchemaEditor(schema, store)
    ed.update_field("task", "category", required=True)        # un champ utilisé dans l'identifiant doit être obligatoire
    ed.set_id_config("task", template=template, scope="global")
    assert new_task(store, ed.schema, category="feature", status="todo")["display_id"] == expected


@pytest.mark.parametrize("template", [
    "", "{seq", "no-seq-here", "{seq}-{seq}", "{unknown}-{seq}", "{field:nope}-{seq}", "{field:due_date}-{seq}",
    "{field:description}-{seq}", "{seq:0}", "{seq:99}", "x" * 90 + "{seq}", "a\n{seq}",
])
def test_invalid_templates_are_rejected(schema, template):
    with pytest.raises(SchemaError):
        SchemaEditor(schema).set_id_config("task", template=template)


def test_field_token_requires_a_required_field(schema):
    with pytest.raises(SchemaError):
        SchemaEditor(schema).set_id_config("task", template="{field:category}-{seq}")   # category non obligatoire
    ed = SchemaEditor(schema)
    ed.update_field("task", "category", required=True)
    ed.set_id_config("task", template="{field:category}-{seq}")


def test_counter_scope_per_field_value(store, schema):
    ed = SchemaEditor(schema, store)
    ed.update_field("task", "category", required=True)
    ed.set_id_config("task", template="{field:category}-{seq:3}", scope="field:category")
    s = ed.schema
    got = [new_task(store, s, category=c)["display_id"] for c in ("bug", "bug", "feature", "bug", "feature")]
    assert got == ["BUG-001", "BUG-002", "FEAT-001", "BUG-003", "FEAT-002"]


def test_counter_scope_per_year(store, schema):
    ed = SchemaEditor(schema, store)
    ed.set_id_config("task", template="{year}-{seq:3}", scope="year")
    s = ed.schema
    from datetime import datetime
    got = [new_task(store, s, now=datetime(y, 6, 1))["display_id"] for y in (2026, 2026, 2027, 2026, 2027)]
    assert got == ["2026-001", "2026-002", "2027-001", "2026-003", "2027-002"]


def test_display_id_is_frozen_when_a_field_changes(store, schema):
    ed = SchemaEditor(schema, store)
    ed.update_field("task", "category", required=True)
    ed.set_id_config("task", template="{field:category}-{seq:3}")
    s = ed.schema
    task = new_task(store, s, category="bug")
    changed = store.update(s, task["id"], {"category": "feature"})
    assert changed["display_id"] == "BUG-001"             # l'identifiant ne bouge pas : pas de référence cassée


def test_optional_recalculation_keeps_the_old_id_findable(store, schema):
    ed = SchemaEditor(schema, store)
    ed.update_field("task", "category", required=True)
    ed.set_id_config("task", template="{field:category}-{seq:3}", recalculate_on_change=True)
    s = ed.schema
    task = new_task(store, s, category="bug")
    changed = store.update(s, task["id"], {"category": "feature"})
    assert changed["display_id"] == "FEAT-001"
    assert store.find_by_display_id("task", "BUG-001")["id"] == task["id"]      # alias
    assert store.find_by_display_id("task", "FEAT-001")["id"] == task["id"]


def test_changing_the_template_only_affects_new_records(store, schema):
    first = new_task(store, schema)
    ed = SchemaEditor(schema, store)
    ed.set_id_config("task", template="N{seq:3}")
    second = new_task(store, ed.schema)
    assert store.get(first["id"])["display_id"] == "TASK-00001" and second["display_id"] == "N002"


def test_regenerate_all_is_explicit_atomic_and_keeps_aliases(store, schema):
    a, b = new_task(store, schema), new_task(store, schema)
    ed = SchemaEditor(schema, store)
    ed.set_id_config("task", template="N{seq:3}")
    assert store.regenerate_display_ids(ed.schema, "task") == 2
    assert [store.get(r["id"])["display_id"] for r in (a, b)] == ["N001", "N002"]
    assert store.find_by_display_id("task", "TASK-00002")["id"] == b["id"]


def test_regenerate_rolls_back_on_conflict(store, schema):
    from teamtask.core.errors import BusinessRuleError
    a, b = new_task(store, schema), new_task(store, schema)
    store._conn.execute("UPDATE records SET seq = 1 WHERE id = ?", (b["id"],))     # deux enregistrements, même numéro
    ed = SchemaEditor(schema, store)
    ed.set_id_config("task", template="N{seq}")                                    # -> « N1 » pour les deux : collision
    with pytest.raises(BusinessRuleError):
        store.regenerate_display_ids(ed.schema, "task")
    assert [store.get(r["id"])["display_id"] for r in (a, b)] == ["TASK-00001", "TASK-00002"]   # rien n'a bougé


def test_entities_without_a_template_have_no_display_id(store, schema):
    person = store.create(schema, "person", {"name": "P"})
    assert (person["display_id"], person["seq"]) == (None, None)


def test_missing_field_for_token_is_a_clear_error(store, schema):
    ed = SchemaEditor(schema, store)
    ed.update_field("task", "category", required=True)
    ed.set_id_config("task", template="{field:category}-{seq}")
    with pytest.raises(ValidationError):
        store.create(ed.schema, "task", {"title": "x"})          # category obligatoire : refus avant tout compteur


# ---------- compteurs partagés (claims) ----------
def test_claim_counters_are_unique_across_workstations(tmp_path):
    a, b = ClaimCounters(tmp_path), ClaimCounters(tmp_path)
    got = [c.next("task", "all") for c in (a, b, a, b, a, b)]
    assert sorted(got) == [1, 2, 3, 4, 5, 6] and len(set(got)) == 6


def test_claim_counters_scopes_are_independent_and_survive_restart(tmp_path):
    c = ClaimCounters(tmp_path)
    assert [c.next("task", "2026"), c.next("task", "2026"), c.next("task", "2027")] == [1, 2, 1]
    assert ClaimCounters(tmp_path).next("task", "2026") == 3         # nouvelle instance : reprend après le max


def test_claim_counters_have_no_9999_limit_and_no_directory_scan_per_call(tmp_path):
    c = ClaimCounters(tmp_path)
    folder = tmp_path / "task" / "all"
    folder.mkdir(parents=True)
    (folder / "000009999.claim").write_bytes(b"")
    assert c.next("task", "all") == 10000
    listed = []
    original = type(folder).glob
    type(folder).glob = lambda self, pattern: (listed.append(1), original(self, pattern))[1]
    try:
        c.next("task", "all"); c.next("task", "all")
    finally:
        type(folder).glob = original
    assert listed == []                                               # indice mémorisé : pas de relecture du dossier


def test_claim_counters_concurrent_threads(tmp_path):
    counters = [ClaimCounters(tmp_path) for _ in range(4)]
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda i: counters[i % 4].next("task", "all"), range(80)))
    assert sorted(got) == list(range(1, 81))


def test_claim_counters_hostile_scope_names_stay_inside_root(tmp_path):
    c = ClaimCounters(tmp_path / "root")
    for scope in ("..", "../../etc", "a/b", "é\\x", "."):
        assert c.next("task", scope) == 1
    assert not (tmp_path / "etc").exists()
    assert all(p.is_relative_to(tmp_path / "root") for p in (tmp_path / "root").rglob("*"))


def test_store_with_claim_counters_gives_unique_display_ids_between_two_stores(tmp_path, schema):
    shared = tmp_path / "claims"
    s1, s2 = RecordStore(counters=ClaimCounters(shared)), RecordStore(counters=ClaimCounters(shared))
    got = [s.create(schema, "task", {"title": "x"})["display_id"] for s in (s1, s2, s1, s2)]
    assert sorted(got) == ["TASK-00001", "TASK-00002", "TASK-00003", "TASK-00004"]


def test_sanitize_values_used_in_identifiers():
    assert display_id.sanitize("  a b/c\\d  ") == "a-b-c-d"
    assert display_id.sanitize("Électricité & Co") == "Électricité-Co"
