"""Schéma partagé (révisions, verrou optimiste, historique, format) et validation structurelle."""
import json
import os
import time

import pytest

from teamtask.core import i18n
from teamtask.core.errors import SchemaConflictError, SchemaError, SchemaTooNewError
from teamtask.schema.defaults import default_schema
from teamtask.schema.editor import SchemaEditor
from teamtask.schema.model import FieldDef, Option, Schema, localize
from teamtask.schema.store import SchemaStore


# ---------- SchemaStore ----------
def test_first_load_creates_revision_1_from_the_default_schema(schema_store):
    assert not schema_store.exists()
    s = schema_store.load_or_initialize(default_schema)
    assert (s.revision, schema_store.exists()) == (1, True)
    assert schema_store.load_or_initialize(lambda: pytest.fail("must not rebuild")).revision == 1


def test_commit_increments_the_revision_and_archives_the_previous_one(schema_store, store, schema):
    schema_store.load_or_initialize(lambda: schema)
    ed = SchemaEditor(schema_store.load(), store)
    ed.update_field("task", "priority", label="Importance")
    new = schema_store.commit(ed)
    assert new.revision == 2 and schema_store.load().revision == 2
    assert [r for r, _ in schema_store.history()] == [1]
    assert schema_store.history()[0][1].parent.name == "history"
    assert not list(schema_store.dir.glob("*.tmp")) and not schema_store.lock_path.exists()


def test_stale_editor_is_refused_and_nothing_is_written(schema_store, store, schema):
    """Deux administrateurs : le second ne peut pas écraser le premier sans recharger."""
    schema_store.load_or_initialize(lambda: schema)
    first = SchemaEditor(schema_store.load(), store)
    second = SchemaEditor(schema_store.load(), store)
    first.update_field("task", "priority", label="First")
    second.update_field("task", "priority", label="Second")
    schema_store.commit(first)
    with pytest.raises(SchemaConflictError) as e:
        schema_store.commit(second)
    assert e.value.params == {"current": 2, "expected": 1}
    assert schema_store.load().entity("task").field("priority").label == "First"
    # après rechargement, la modification passe
    retry = SchemaEditor(schema_store.load(), store)
    retry.update_field("task", "priority", label="Second")
    assert schema_store.commit(retry).revision == 3


def test_two_workstations_share_the_same_folder(tmp_path, schema):
    a, b = SchemaStore(tmp_path / "shared"), SchemaStore(tmp_path / "shared")
    a.load_or_initialize(lambda: schema)
    ed = SchemaEditor(a.load())
    ed.add_optionset("severity", "Severity", [{"label": "Minor"}])
    a.commit(ed)
    assert b.load().optionset("severity") is not None and b.load().revision == 2


def test_restore_a_previous_revision(schema_store, store, schema):
    schema_store.load_or_initialize(lambda: schema)
    ed = SchemaEditor(schema_store.load(), store)
    ed.update_field("task", "priority", label="Changed")
    schema_store.commit(ed)
    restored = schema_store.restore(1, expected_revision=2)
    assert restored.revision == 3 and restored.entity("task").field("priority").label == schema.entity("task").field("priority").label
    assert [r for r, _ in schema_store.history()] == [1, 2]
    with pytest.raises(SchemaConflictError):
        schema_store.restore(1, expected_revision=2)
    with pytest.raises(SchemaError):
        schema_store.restore(99, expected_revision=3)


def test_older_application_refuses_a_newer_data_format(schema_store, schema):
    schema_store.load_or_initialize(lambda: schema)
    data = json.loads(schema_store.path.read_text(encoding="utf-8"))
    data["format"] = 99
    schema_store.path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SchemaTooNewError) as e:
        schema_store.load()
    i18n.set_language("fr")
    assert "Merci de mettre à jour" in str(e.value)


def test_corrupt_or_malformed_schema_file_gives_a_clear_error(schema_store, schema):
    schema_store.load_or_initialize(lambda: schema)
    schema_store.path.write_text("{not json", encoding="utf-8")
    with pytest.raises(SchemaError):
        schema_store.load()
    schema_store.path.write_text(json.dumps({"format": 2, "entities": {"task": {"fields": [{"key": "x"}]}}}), encoding="utf-8")
    with pytest.raises(SchemaError):
        schema_store.load()


def test_a_held_lock_blocks_then_times_out(schema_store, store, schema):
    schema_store.load_or_initialize(lambda: schema)
    schema_store.lock_timeout = 0.2
    schema_store.lock_path.write_text("1")
    ed = SchemaEditor(schema_store.load(), store)
    with pytest.raises(SchemaConflictError) as e:
        schema_store.commit(ed)
    assert e.value.code == "err.schema.locked"


def test_a_stale_lock_is_removed(schema_store, store, schema):
    schema_store.load_or_initialize(lambda: schema)
    schema_store.lock_path.write_text("1")
    old = time.time() - 3600
    os.utime(schema_store.lock_path, (old, old))
    assert schema_store.commit(SchemaEditor(schema_store.load(), store)).revision == 2


# ---------- validation structurelle ----------
def test_default_schema_is_valid_and_round_trips(schema):
    assert Schema.from_dict(schema.to_dict()).to_dict() == schema.to_dict()


def test_copy_is_independent(schema):
    clone = schema.copy()
    clone.entity("task").field("priority").label = "X"
    clone.optionset("priority").options.pop()
    assert schema.entity("task").field("priority").label != "X" and len(schema.optionset("priority").options) == 3


@pytest.mark.parametrize("mutate", [
    lambda s: s.optionset("status").options.append(Option("todo", "dup")),                        # id d'option dupliqué
    lambda s: s.optionset("status").options.append(Option("second", "S", semantic="initial")),    # deux « initial »
    lambda s: setattr(s.optionset("status").options[0], "semantic", "weird"),
    lambda s: s.entity("task").fields.append(FieldDef("bad", "Bad", "select")),                    # liste manquante
    lambda s: s.entity("task").fields.append(FieldDef("bad", "Bad", "short_text", optionset="status")),
    lambda s: s.entity("task").fields.append(FieldDef("bad", "Bad", "unknown_type")),
    lambda s: s.entity("task").fields.append(FieldDef("title", "Dup", "short_text")),              # clé dupliquée
    lambda s: s.entity("task").fields.append(FieldDef("Bad Key", "Bad", "short_text")),
    lambda s: s.entity("task").fields.append(FieldDef("data", "Reserved", "short_text")),
    lambda s: s.entity("task").fields.append(FieldDef("x", "", "short_text")),                      # libellé vide
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "short_text", role="nonsense")),
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "short_text", role="status")),     # rôle déjà pris
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "short_text", params={"max_length": 0})),
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "short_text", params={"bogus": 1})),
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "integer", params={"min": 5, "max": 1})),
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "long_text", filterable=True)),    # type non filtrable
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "select", optionset="status", default="nope")),
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "person", default="someone")),
    lambda s: s.entity("task").fields.append(FieldDef("x", "X", "person", params={"multiple": True}, sortable=True)),
    lambda s: setattr(s.entity("task").field("title"), "required", False),
    lambda s: setattr(s.entity("task").field("title"), "archived", True),
    lambda s: s.entities.pop("person"),
    lambda s: setattr(s, "revision", 0),
])
def test_invalid_schemas_are_rejected(schema, mutate):
    mutate(schema)
    with pytest.raises(SchemaError):
        schema.validate()


def test_localized_labels():
    label = {"en": "Status", "fr": "Statut"}
    assert localize(label, "fr") == "Statut" and localize(label, "fr-BE") == "Statut"
    assert localize(label, "de") == "Status"                       # repli sur l'anglais
    assert localize({"de": "Zustand"}, "fr") == "Zustand"          # sinon la première valeur
    assert localize("Plain", "fr") == "Plain" and localize(None) == ""


def test_label_resolution_follows_the_current_language(store, schema):
    ctx = store.context(schema, "fr")
    assert ctx.label(schema.optionset("status").get("todo").label) == "À faire"
