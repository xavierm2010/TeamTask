"""Types de champs, validation à la création et à la modification."""
import pytest

from teamtask.core import i18n
from teamtask.core.errors import ValidationError
from teamtask.schema.model import FieldDef
from teamtask.schema.types import FieldType, FieldValueError, get_type, known_types, register_type
from teamtask.schema.validation import Context
from tests.engine.conftest import NOW


def ctx_for(schema, **kw):
    return Context(schema, **kw)


def field(type, **kw):
    return FieldDef(key="f", label="F", type=type, **kw)


def test_all_expected_types_are_registered():
    assert {"short_text", "long_text", "integer", "decimal", "date", "datetime", "checkbox",
            "select", "multiselect", "person"} <= set(known_types())


@pytest.mark.parametrize("type_name,raw,expected", [
    ("short_text", "  hello ", "hello"), ("integer", "42", 42), ("integer", 42.0, 42), ("decimal", "3,5", 3.5),
    ("decimal", 2, 2.0), ("date", "2026-11-16", "2026-11-16"), ("date", "2026-11-16T10:00:00", "2026-11-16"),
    ("datetime", "2026-11-16 10:30", "2026-11-16T10:30:00"), ("datetime", "2026-11-16", "2026-11-16T00:00:00"),
    ("checkbox", "true", True), ("checkbox", 0, False), ("checkbox", "no", False),
])
def test_value_normalisation(schema, type_name, raw, expected):
    assert get_type(type_name).validate(raw, field(type_name), ctx_for(schema)) == expected


@pytest.mark.parametrize("type_name,raw", [
    ("integer", "abc"), ("integer", 1.5), ("integer", True), ("decimal", "x"), ("decimal", float("nan")),
    ("date", "2026-13-40"), ("date", "yesterday"), ("datetime", "nope"), ("checkbox", "maybe"), ("short_text", ["a"]),
])
def test_invalid_values_are_rejected(schema, type_name, raw):
    with pytest.raises(FieldValueError):
        get_type(type_name).validate(raw, field(type_name), ctx_for(schema))


def test_text_length_and_number_bounds(schema):
    with pytest.raises(FieldValueError) as e:
        get_type("short_text").validate("x" * 11, field("short_text", params={"max_length": 10}), ctx_for(schema))
    assert e.value.code == "err.field.tooLong"
    bounded = field("integer", params={"min": 0, "max": 100})
    assert get_type("integer").validate(100, bounded, ctx_for(schema)) == 100
    for bad, code in ((-1, "err.field.min"), (101, "err.field.max")):
        with pytest.raises(FieldValueError) as e:
            get_type("integer").validate(bad, bounded, ctx_for(schema))
        assert e.value.code == code


def test_select_accepts_only_active_options(schema):
    ctx = ctx_for(schema)
    f = schema.entity("task").field("status")
    assert get_type("select").validate("done", f, ctx) == "done"
    with pytest.raises(FieldValueError):
        get_type("select").validate("Done", f, ctx)            # le libellé n'est pas un identifiant
    schema.optionset("status").get("on_hold").active = False
    with pytest.raises(FieldValueError):
        get_type("select").validate("on_hold", f, ctx)


def test_multiselect_dedupes_and_validates(schema):
    schema.entity("task").fields.append(FieldDef("tags", "Tags", "multiselect", optionset="category", sortable=False))
    f = schema.entity("task").field("tags")
    ctx = ctx_for(schema)
    assert get_type("multiselect").validate(["bug", "feature", "bug"], f, ctx) == ["bug", "feature"]
    assert get_type("multiselect").validate("bug", f, ctx) == ["bug"]
    with pytest.raises(FieldValueError):
        get_type("multiselect").validate(["bug", "nope"], f, ctx)


def test_create_applies_defaults_and_requires_mandatory_fields(store, schema):
    task = store.create(schema, "task", {"title": "Hello"}, now=NOW)
    assert task["data"] == {"title": "Hello", "status": "todo"}          # défaut de statut appliqué
    with pytest.raises(ValidationError) as e:
        store.create(schema, "task", {"status": "done"})
    assert [x["field"] for x in e.value.errors] == ["title"]


def test_dynamic_date_default_tokens(schema):
    f = schema.entity("task").field("due_date")
    f.default = "@today"
    schema.validate()
    assert get_type("date").default_value(f, NOW) == "2026-11-14"


def test_all_errors_are_collected_and_translated(store, schema):
    with pytest.raises(ValidationError) as e:
        store.create(schema, "task", {"title": "", "priority": "nope", "due_date": "x", "bogus": 1})
    assert {x["field"] for x in e.value.errors} == {"title", "priority", "due_date", "bogus"}
    i18n.set_language("fr")
    assert "obligatoire" in str(e.value)


def test_update_does_not_revalidate_untouched_or_unchanged_values(store, schema, make_task):
    task = make_task("T", priority="high")
    schema.optionset("priority").get("high").active = False             # option désactivée après coup
    updated = store.update(schema, task["id"], {"title": "T2", "priority": "high"})   # formulaire qui renvoie tout
    assert updated["data"]["priority"] == "high" and updated["data"]["title"] == "T2"
    with pytest.raises(ValidationError):
        store.update(schema, task["id"], {"priority": "low", "category": "nope"})


def test_making_a_field_required_never_blocks_existing_records(store, schema, make_task):
    task = make_task("T")                                                # sans priorité
    schema.entity("task").field("priority").required = True
    assert store.update(schema, task["id"], {"title": "Still editable"})["data"]["title"] == "Still editable"
    with pytest.raises(ValidationError):
        store.create(schema, "task", {"title": "New one"})               # mais exigé à la création
    store.update(schema, task["id"], {"priority": "low"})
    with pytest.raises(ValidationError):
        store.update(schema, task["id"], {"priority": None})             # une fois renseigné, on ne peut plus l'effacer


def test_clearing_optional_value_removes_it(store, schema, make_task):
    task = make_task("T", priority="high")
    assert "priority" not in store.update(schema, task["id"], {"priority": ""})["data"]


def test_read_only_fields(store, schema, make_task):
    task = make_task("T")
    schema.entity("task").field("category").editable = False
    with pytest.raises(ValidationError):
        store.update(schema, task["id"], {"category": "bug"})
    assert store.update(schema, task["id"], {"category": "bug"}, enforce_editable=False)["data"]["category"] == "bug"


def test_person_field_references_existing_people_only(store, schema, people, make_task):
    task = make_task("T", assignee=people["Alice"])
    assert task["data"]["assignee"] == people["Alice"]
    with pytest.raises(ValidationError):
        make_task("T2", assignee="not-a-person-id")
    with pytest.raises(ValidationError):
        make_task("T3", assignee=task["id"])                              # un id d'enregistrement qui n'est pas une personne


def test_adding_a_new_field_type_needs_only_a_class(store, schema):
    """Preuve de l'extensibilité : un type ajouté dans un test fonctionne comme les types livrés."""
    @register_type
    class Color(FieldType):
        name = "color_test"
        filter_ops = ("eq", "empty")

        def validate(self, value, field, ctx):
            if not (isinstance(value, str) and len(value) == 7 and value[0] == "#"):
                raise FieldValueError("err.field.invalid", detail="#RRGGBB")
            return value.upper()

    schema.entity("task").fields.append(FieldDef("color", "Color", "color_test", sortable=True))
    schema.validate()
    task = store.create(schema, "task", {"title": "c", "color": "#ff00aa"})
    assert task["data"]["color"] == "#FF00AA"
    assert [r["id"] for r in store.list(schema, "task", {"color": "#FF00AA"})] == [task["id"]]
    with pytest.raises(ValidationError):
        store.create(schema, "task", {"title": "d", "color": "red"})
