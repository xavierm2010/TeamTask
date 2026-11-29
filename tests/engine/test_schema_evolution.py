"""Évolutions de schéma SANS perte de données (champs, listes, types, archivage, purge)."""
import json

import pytest

from teamtask.core.errors import SchemaError
from teamtask.schema.editor import SchemaEditor

from tests.engine.conftest import NOW


@pytest.fixture
def populated(store, schema, people):
    rows = {}
    rows["a"] = store.create(schema, "task", {"title": "A", "priority": "high", "category": "bug", "due_date": "2026-12-01",
                                              "assignee": people["Alice"], "description": "long"}, now=NOW)
    rows["b"] = store.create(schema, "task", {"title": "B", "priority": "low", "category": "bug"}, now=NOW)
    rows["c"] = store.create(schema, "task", {"title": "C", "priority": "high"}, now=NOW)
    return rows


def commit(schema_store, editor):
    return schema_store.commit(editor)


@pytest.fixture
def live(schema_store, store, schema):
    """Schéma partagé initialisé + helper pour ouvrir un éditeur sur la révision courante."""
    current = schema_store.load_or_initialize(lambda: schema)
    return current


def editor(schema_store, store):
    return SchemaEditor(schema_store.load(), store)


# ---------- listes d'options ----------
def test_renaming_an_option_changes_only_its_label(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.rename_option("priority", "high", {"en": "Urgent", "fr": "Urgent"})
    new = commit(schema_store, ed)
    assert new.optionset("priority").get("high").label == {"en": "Urgent", "fr": "Urgent"}
    assert store.get(populated["a"]["id"])["data"]["priority"] == "high"          # donnée intacte (identifiant stable)
    assert len(store.list(new, "task", filters={"priority": ["high"]})) == 2      # le filtre suit sans rien changer


def test_deactivating_an_option_keeps_data_visible_but_unselectable(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.set_option_active("priority", "low", False)
    assert ed.impact[-1] == {"op": "deactivate_option", "affected": 1, "optionset": "priority", "option": "low"}
    new = commit(schema_store, ed)
    assert store.get(populated["b"]["id"])["data"]["priority"] == "low"
    assert store.update(new, populated["b"]["id"], {"title": "B2"})["data"]["priority"] == "low"
    from teamtask.core.errors import ValidationError
    with pytest.raises(ValidationError):
        store.update(new, populated["c"]["id"], {"priority": "low"})


def test_removing_a_used_option_is_refused_with_the_count(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    with pytest.raises(SchemaError) as e:
        ed.remove_option("priority", "high")
    assert e.value.params["count"] == 2
    ed.remove_option("priority", "medium")          # inutilisée : autorisé
    assert ed.schema.optionset("priority").get("medium") is None


def test_merge_options_remaps_all_data_atomically(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.merge_options("priority", "low", "high")
    assert ed.impact[-1]["affected"] == 1
    new = commit(schema_store, ed)
    assert {store.get(populated[k]["id"])["data"]["priority"] for k in "abc"} == {"high"}
    assert new.optionset("priority").get("low") is None


def test_merge_remaps_defaults_and_multiselect_values(schema_store, store, live):
    ed = editor(schema_store, store)
    ed.add_field("task", {"key": "tags", "label": "Tags", "type": "multiselect", "optionset": "category"})
    new = commit(schema_store, ed)
    task = store.create(new, "task", {"title": "x", "tags": ["bug", "feature"]})
    ed = SchemaEditor(new, store)
    ed.merge_options("category", "bug", "feature")
    new = commit(schema_store, ed)
    assert store.get(task["id"])["data"]["tags"] == ["feature"]                  # fusionné sans doublon


def test_adding_a_list_and_a_field_that_uses_it(schema_store, store, live):
    ed = editor(schema_store, store)
    ed.add_optionset("severity", {"en": "Severity", "fr": "Gravité"}, [{"label": "Minor"}, {"label": "Major"}])
    ed.add_field("task", {"key": "severity", "label": "Severity", "type": "select", "optionset": "severity"})
    new = commit(schema_store, ed)
    field = new.entity("task").field("severity")
    assert field.filterable and field.sortable                                    # filtre disponible d'office
    minor = new.optionset("severity").options[0].id
    task = store.create(new, "task", {"title": "x", "severity": minor})
    assert store.list(new, "task", filters={"severity": [minor]})[0]["id"] == task["id"]


def test_removing_a_list_used_by_a_field_is_refused(schema_store, store, live):
    with pytest.raises(SchemaError):
        editor(schema_store, store).remove_optionset("priority")


# ---------- champs ----------
def test_archiving_a_field_keeps_its_data_and_restoring_brings_it_back(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.archive_field("task", "priority")
    assert ed.impact[-1]["affected"] == 3
    new = commit(schema_store, ed)
    assert new.entity("task").field("priority") is None
    assert store.get(populated["a"]["id"])["data"]["priority"] == "high"         # toujours en base
    store.update(new, populated["a"]["id"], {"title": "A2"})                       # et l'édition ne l'abîme pas
    assert store.get(populated["a"]["id"])["data"]["priority"] == "high"
    ed = SchemaEditor(new, store)
    ed.restore_field("task", "priority")
    back = commit(schema_store, ed)
    assert len(store.list(back, "task", filters={"priority": ["high"]})) == 2


def test_a_field_key_can_never_be_reused_while_archived(schema_store, store, live):
    ed = editor(schema_store, store)
    ed.archive_field("task", "priority")
    with pytest.raises(SchemaError):
        ed.add_field("task", {"key": "priority", "label": "Other", "type": "short_text"})


def test_the_title_field_is_protected(schema_store, store, live):
    ed = editor(schema_store, store)
    for call in (lambda: ed.archive_field("task", "title"), lambda: ed.change_type("task", "title", "long_text"),
                 lambda: ed.update_field("task", "title", role="status"), lambda: ed.update_field("task", "title", required=False)):
        with pytest.raises(SchemaError):
            call()


def test_keys_are_immutable_and_labels_are_free(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    with pytest.raises(SchemaError):
        ed.update_field("task", "priority", key="urgency")
    ed.update_field("task", "priority", label="Importance")
    new = commit(schema_store, ed)
    assert new.entity("task").field("priority").label == "Importance"
    assert store.get(populated["a"]["id"])["data"]["priority"] == "high"


@pytest.mark.parametrize("key", ["Title2", "9x", "a-b", "", "id", "data", "x" * 41, "é"])
def test_invalid_field_keys_are_rejected(schema_store, store, live, key):
    with pytest.raises(SchemaError):
        editor(schema_store, store).add_field("task", {"key": key, "label": "L", "type": "short_text"})


def test_roles_are_unique_per_entity(schema_store, store, live):
    ed = editor(schema_store, store)
    with pytest.raises(SchemaError) as e:
        ed.add_field("task", {"key": "other_status", "label": "S", "type": "select", "optionset": "status", "role": "status"})
    assert e.value.code == "err.schema.roleTaken"


def test_reorder_fields_and_visibility(schema_store, store, live):
    ed = editor(schema_store, store)
    keys = [f.key for f in ed.schema.entity("task").active_fields()]
    ed.reorder_fields("task", list(reversed(keys)))
    ed.update_field("task", "priority", visibility={"list": False}, editable=False)
    new = commit(schema_store, ed)
    assert [f.key for f in new.entity("task").active_fields()] == list(reversed(keys))
    assert new.entity("task").field("priority").visibility == {"list": False, "create": True, "detail": True}
    with pytest.raises(SchemaError):
        editor(schema_store, store).reorder_fields("task", keys[:-1])             # il faut lister tous les champs


def test_failed_operation_leaves_the_editor_valid(schema_store, store, live):
    ed = editor(schema_store, store)
    before = ed.schema.to_dict()
    with pytest.raises(SchemaError):
        ed.add_field("task", {"key": "bad", "label": "Bad", "type": "select"})     # liste manquante
    assert ed.schema.to_dict() == before


# ---------- changement de type ----------
def test_type_change_matrix_blocks_unsafe_conversions(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    for old, new_type in (("due_date", "integer"), ("priority", "date"), ("assignee", "short_text"), ("assignee", "select")):
        with pytest.raises(SchemaError) as e:
            ed.change_type("task", old, new_type)
        assert e.value.code == "err.schema.typeChangeBlocked"


def test_safe_conversions_convert_all_values(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.change_type("task", "due_date", "datetime")
    ed.change_type("task", "priority", "multiselect")
    new = commit(schema_store, ed)
    a = store.get(populated["a"]["id"])["data"]
    assert a["due_date"] == "2026-12-01T00:00:00" and a["priority"] == ["high"]
    assert len(store.list(new, "task", filters={"priority": {"in": ["high"]}})) == 2


def test_conversion_that_fails_on_any_value_changes_nothing(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.add_field("task", {"key": "ref", "label": "Ref", "type": "short_text"})
    new = commit(schema_store, ed)
    store.update(new, populated["a"]["id"], {"ref": "12"})
    store.update(new, populated["b"]["id"], {"ref": "twelve"})
    ed = SchemaEditor(new, store)
    with pytest.raises(SchemaError) as e:
        ed.change_type("task", "ref", "integer")
    assert e.value.code == "err.schema.typeChangeData" and e.value.params["count"] == 1
    assert store.get(populated["a"]["id"])["data"]["ref"] == "12"                  # rien n'a été converti


def test_person_single_to_multiple_converts_and_back_is_checked(schema_store, store, live, populated, people):
    ed = editor(schema_store, store)
    ed.update_field("task", "assignee", params={"multiple": True})
    new = commit(schema_store, ed)
    assert store.get(populated["a"]["id"])["data"]["assignee"] == [people["Alice"]]
    store.update(new, populated["b"]["id"], {"assignee": [people["Alice"], people["Bob"]]})
    ed = SchemaEditor(new, store)
    ed.update_field("task", "assignee", params={"multiple": False})
    with pytest.raises(SchemaError):
        commit(schema_store, ed)                                                    # une tâche a 2 personnes : refus
    assert store.get(populated["b"]["id"])["data"]["assignee"] == [people["Alice"], people["Bob"]]


# ---------- purge ----------
def test_purge_requires_archiving_exports_then_removes_values(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    with pytest.raises(SchemaError) as e:
        ed.purge_field("task", "priority")
    assert e.value.code == "err.schema.purgeNeedsArchive"
    ed.archive_field("task", "priority")
    ed.purge_field("task", "priority")
    new = commit(schema_store, ed)
    assert "priority" not in store.get(populated["a"]["id"])["data"]
    exports = list(schema_store.history_dir.glob("purged_task_priority_*.json"))
    assert len(exports) == 1
    assert set(json.loads(exports[0].read_text(encoding="utf-8")).values()) == {"high", "low"}
    assert new.entity("task").field("priority", include_archived=True) is None


def test_data_ops_roll_back_together_with_a_failed_commit(schema_store, store, live, populated, monkeypatch):
    ed = editor(schema_store, store)
    ed.merge_options("priority", "low", "high")
    monkeypatch.setattr(schema_store, "_atomic_write", lambda s: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        commit(schema_store, ed)
    assert store.get(populated["b"]["id"])["data"]["priority"] == "low"             # données ET schéma inchangés
    assert schema_store.load().optionset("priority").get("low") is not None


def test_events_of_a_rolled_back_commit_are_never_published(schema_store, store, live, populated, monkeypatch):
    events = []
    store.listener = events.append
    ed = editor(schema_store, store)
    ed.merge_options("priority", "low", "high")
    monkeypatch.setattr(schema_store, "_atomic_write", lambda s: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        commit(schema_store, ed)
    assert events == []


def test_events_are_published_after_a_successful_commit(schema_store, store, live, populated):
    events = []
    store.listener = events.append
    ed = editor(schema_store, store)
    ed.merge_options("priority", "low", "high")
    commit(schema_store, ed)
    assert [(e["op"], e["changes"]) for e in events] == [("update", {"priority": "high"})]   # b est passé de low à high


def test_deactivating_the_default_option_clears_the_default_and_says_so(schema_store, store, live):
    ed = editor(schema_store, store)
    ed.set_option_active("status", "todo", False)
    assert ed.schema.entity("task").field("status").default is None
    assert any(i["op"] == "default_cleared" and i["fields"] == ["task.status"] for i in ed.impact)
    commit(schema_store, ed)


# ---------- changement de liste d'un champ existant ----------
def _with_compatible_list(schema_store, store):
    ed = editor(schema_store, store)
    ed.add_optionset("priority2", "Priority 2", [{"label": "High", "id": "high"}, {"label": "Low", "id": "low"},
                                                 {"label": "Medium", "id": "medium"}, {"label": "Critical", "id": "critical"}])
    return commit(schema_store, ed)


def test_changing_the_list_is_allowed_when_every_stored_value_exists_in_the_new_list(schema_store, store, live, populated):
    _with_compatible_list(schema_store, store)
    ed = editor(schema_store, store)
    ed.change_optionset("task", "priority", "priority2")
    assert ed.impact[-1] == {"op": "change_optionset", "affected": 3, "entity": "task", "key": "priority", "optionset": "priority2"}
    new = commit(schema_store, ed)
    assert new.entity("task").field("priority").optionset == "priority2"
    assert store.get(populated["a"]["id"])["data"]["priority"] == "high"             # données intactes
    store.update(new, populated["a"]["id"], {"priority": "critical"})                # et la nouvelle option est choisissable


def test_changing_the_list_is_refused_when_a_stored_value_would_be_orphaned(schema_store, store, live, populated):
    ed = editor(schema_store, store)
    ed.add_optionset("other", "Other", [{"label": "High", "id": "high"}])           # « low » (utilisé par la tâche B) n'y est pas
    new = commit(schema_store, ed)
    ed = SchemaEditor(new, store)
    with pytest.raises(SchemaError) as e:
        ed.change_optionset("task", "priority", "other")
    assert e.value.code == "err.schema.listChangeBlocked" and e.value.params["count"] == 1
    assert ed.schema.entity("task").field("priority").optionset == "priority"


def test_changing_the_list_clears_a_default_missing_from_the_new_list_and_works_without_data(schema_store, store, live):
    ed = editor(schema_store, store)
    ed.add_optionset("tiny", "Tiny", [{"label": "Only", "id": "only"}])
    ed.update_field("task", "priority", default="high")
    ed.change_optionset("task", "priority", "tiny")                                  # aucune donnée : toute liste convient
    assert ed.schema.entity("task").field("priority").default is None
    assert ed.impact[-1]["affected"] == 0


def test_changing_the_list_of_a_field_without_a_list_is_invalid_and_multiselect_values_are_checked(schema_store, store, live):
    ed = editor(schema_store, store)
    with pytest.raises(SchemaError):
        ed.change_optionset("task", "title", "priority")
    ed.add_field("task", {"key": "tags", "label": "Tags", "type": "multiselect", "optionset": "category"})
    new = commit(schema_store, ed)
    store.create(new, "task", {"title": "x", "tags": ["bug", "feature"]})
    ed = SchemaEditor(new, store)
    ed.add_optionset("half", "Half", [{"label": "Bug", "id": "bug"}])
    ed2 = SchemaEditor(commit(schema_store, ed), store)
    with pytest.raises(SchemaError):
        ed2.change_optionset("task", "tags", "half")                                 # « feature » n'existe pas dans « half »
