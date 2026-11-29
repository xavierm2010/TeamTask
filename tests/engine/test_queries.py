"""Filtres, recherche et tri générés depuis le schéma (SQL paramétré)."""
import pytest

from teamtask.core.errors import FilterError
from teamtask.schema.model import FieldDef


@pytest.fixture(autouse=True)
def _title_is_filterable(schema):
    """Le schéma de départ ne propose pas le titre comme filtre (la recherche le couvre) ; ces tests exercent le filtre texte."""
    schema.entity("task").field("title").filterable = True


@pytest.fixture
def data(store, schema, people, make_task):
    t = {}
    t["a"] = make_task("Écrire le rapport", priority="high", category="bug", assignee=people["Alice"],
                       due_date="2026-12-01", status="in_progress", description="Rapport trimestriel")
    t["b"] = make_task("Réparer l'imprimante", priority="low", category="feature", assignee=people["Bob"],
                       due_date="2026-11-20")
    t["c"] = make_task("Appeler le client", priority="high", due_date="2027-01-15", status="done")
    t["d"] = make_task("Sans échéance")
    return t


def titles(store, schema, **kw):
    return [r["data"]["title"] for r in store.list(schema, "task", **kw)]


def ids(records):
    return {r["id"] for r in records}


def test_select_filters_are_automatic_for_every_list_field(store, schema, data):
    assert set(titles(store, schema, filters={"priority": ["high"]})) == {"Écrire le rapport", "Appeler le client"}
    assert set(titles(store, schema, filters={"priority": ["high", "low"]})) == \
        {"Écrire le rapport", "Appeler le client", "Réparer l'imprimante"}
    assert titles(store, schema, filters={"category": {"eq": "bug"}}) == ["Écrire le rapport"]
    assert titles(store, schema, filters={"category": "bug"}) == ["Écrire le rapport"]      # raccourci


def test_a_newly_created_list_field_is_filterable_without_any_code(store, schema, data):
    """L'exigence centrale : une liste ajoutée par l'admin devient filtre sans développement."""
    schema.optionsets["severity"] = type(schema.optionsets["priority"])("severity", "Severity", [])
    from teamtask.schema.model import Option
    schema.optionsets["severity"].options += [Option("minor", "Minor"), Option("major", "Major")]
    schema.entity("task").fields.append(FieldDef("severity", "Severity", "select", optionset="severity"))
    schema.validate()
    store.update(schema, data["a"]["id"], {"severity": "major"})
    assert titles(store, schema, filters={"severity": ["major"]}) == ["Écrire le rapport"]


def test_empty_filter(store, schema, data):
    assert titles(store, schema, filters={"assignee": {"empty": True}}, sort=[("title", "asc")]) == \
        ["Appeler le client", "Sans échéance"]
    assert set(titles(store, schema, filters={"assignee": {"empty": False}})) == {"Écrire le rapport", "Réparer l'imprimante"}


def test_person_filter(store, schema, data, people):
    assert titles(store, schema, filters={"assignee": [people["Alice"], people["Bob"]]}, sort=[("title", "asc")]) == \
        ["Réparer l'imprimante", "Écrire le rapport"]


def test_date_range_and_text_contains_are_unicode_case_insensitive(store, schema, data):
    assert set(titles(store, schema, filters={"due_date": {"range": ["2026-11-20", "2026-12-01"]}})) == \
        {"Réparer l'imprimante", "Écrire le rapport"}
    assert titles(store, schema, filters={"due_date": {"range": ["2027-01-01", None]}}) == ["Appeler le client"]
    assert titles(store, schema, filters={"title": {"contains": "ÉCRIRE"}}) == ["Écrire le rapport"]


def test_like_wildcards_in_user_text_are_literal(store, schema, make_task):
    make_task("100% sûr")
    make_task("1000 sûr")
    assert titles(store, schema, filters={"title": {"contains": "100%"}}) == ["100% sûr"]
    assert titles(store, schema, filters={"title": {"contains": "_"}}) == []


def test_filters_combine_with_and(store, schema, data):
    assert titles(store, schema, filters={"priority": ["high"], "status": ["done"]}) == ["Appeler le client"]


def test_multiselect_any_and_all(store, schema):
    schema.entity("task").fields.append(FieldDef("tags", "Tags", "multiselect", optionset="category", sortable=False))
    schema.validate()
    one = store.create(schema, "task", {"title": "one", "tags": ["bug"]})
    both = store.create(schema, "task", {"title": "both", "tags": ["bug", "feature"]})
    store.create(schema, "task", {"title": "none"})
    q = lambda spec: ids(store.list(schema, "task", filters={"tags": spec}))
    assert q({"in": ["bug"]}) == {one["id"], both["id"]}
    assert q({"any": ["feature", "question"]}) == {both["id"]}
    assert q({"all": ["bug", "feature"]}) == {both["id"]}
    assert len(q({"empty": True})) == 1


def test_checkbox_filter_on_people(store, schema):
    store.create(schema, "person", {"name": "Zed", "active": False})
    store.create(schema, "person", {"name": "Yan", "active": True})
    active = store.list(schema, "person", filters={"active": True})
    assert [p["data"]["name"] for p in active] == ["Yan"]


def test_search_covers_text_labels_people_and_display_id(store, schema, data, people):
    assert titles(store, schema, search="rapport") == ["Écrire le rapport"]                 # titre + description
    assert titles(store, schema, search="alice") == ["Écrire le rapport"]                  # nom de la personne assignée
    assert titles(store, schema, search="TASK-00002") == ["Réparer l'imprimante"]          # identifiant affiché
    assert titles(store, schema, search="imprimante réparer") == ["Réparer l'imprimante"]  # tous les mots, n'importe où


def test_search_matches_option_labels_in_the_current_language(store, schema, data):
    assert set(titles(store, schema, search="High")) == {"Écrire le rapport", "Appeler le client"}
    assert set(titles(store, schema, search="Haute", language="fr")) == {"Écrire le rapport", "Appeler le client"}


def test_sorting_dates_select_order_person_names_and_nulls_last(store, schema, data):
    assert titles(store, schema, sort=[("due_date", "asc")]) == \
        ["Réparer l'imprimante", "Écrire le rapport", "Appeler le client", "Sans échéance"]
    assert titles(store, schema, sort=[("due_date", "desc")])[-1] == "Sans échéance"        # NULL toujours en dernier
    assert titles(store, schema, sort=[("status", "asc")])[0] in {"Réparer l'imprimante", "Sans échéance"}   # todo avant done
    assert titles(store, schema, sort=[("status", "desc")])[0] == "Appeler le client"
    assert titles(store, schema, sort=[("assignee", "asc")])[:2] == ["Écrire le rapport", "Réparer l'imprimante"]


def test_pagination(store, schema, data):
    page = store.list(schema, "task", sort=[("title", "asc")], limit=2, offset=1)
    assert len(page) == 2


@pytest.mark.parametrize("bad", [
    {"nope": ["x"]}, {"title; DROP TABLE records": "x"}, {"description": {"contains": "x"}},   # non filtrable
    {"priority": {"contains": "x"}}, {"priority": {"in": []}}, {"due_date": {"range": [1]}},
])
def test_unknown_or_unsupported_filters_raise_instead_of_building_sql(store, schema, data, bad):
    with pytest.raises(FilterError):
        store.list(schema, "task", filters=bad)


def test_injection_attempts_are_inert(store, schema, data):
    assert store.list(schema, "task", filters={"title": {"contains": "'; DROP TABLE records; --"}}) == []
    assert store.list(schema, "task", search="x'); DROP TABLE records; --") == []
    assert len(store.list(schema, "task")) == 4
    with pytest.raises(FilterError):
        store.list(schema, "task", sort=[("title); DROP TABLE records; --", "asc")])


def test_archived_fields_are_not_filterable(store, schema, data):
    schema.entity("task").field("priority").archived = True
    with pytest.raises(FilterError):
        store.list(schema, "task", filters={"priority": ["high"]})


def test_parent_filter_and_trash_visibility(store, schema, data):
    task = data["a"]
    act = store.create(schema, "activity", {"activity_type": "meeting", "start_date": "2026-11-16", "end_date": "2026-11-17"},
                       parent_id=task["id"])
    assert [r["id"] for r in store.list(schema, "activity", parent_id=task["id"])] == [act["id"]]
    store.soft_delete(task["id"])
    assert store.list(schema, "activity", parent_id=task["id"]) == []          # enfants masqués avec leur parent
    assert ids(store.list(schema, "task", only_deleted=True)) == {task["id"]}
    store.restore(task["id"])
    assert len(store.list(schema, "activity", parent_id=task["id"])) == 1


def test_checkbox_never_set_counts_as_unchecked(store, schema, make_task):
    from teamtask.schema.model import FieldDef
    schema.entity("task").fields.append(FieldDef("urgent", "Urgent", "checkbox"))
    schema.validate()
    never = make_task("never set")
    no = store.create(schema, "task", {"title": "no", "urgent": False})
    yes = store.create(schema, "task", {"title": "yes", "urgent": True})
    got = lambda spec: {r["id"] for r in store.list(schema, "task", filters={"urgent": spec})}
    assert got({"eq": True}) == {yes["id"]}
    assert got({"eq": False}) == {never["id"], no["id"]}
