"""Fixtures du moteur de schéma."""
from datetime import datetime

import pytest

from teamtask.schema.defaults import default_schema
from teamtask.schema.records import RecordStore
from teamtask.schema.store import SchemaStore

NOW = datetime(2026, 11, 14, 9, 30)


@pytest.fixture
def schema():
    return default_schema()


@pytest.fixture
def store():
    s = RecordStore(":memory:")
    yield s
    s.close()


@pytest.fixture
def schema_store(tmp_path):
    return SchemaStore(tmp_path / "shared")


@pytest.fixture
def people(store, schema):
    """Trois personnes ; retourne {nom: id}."""
    return {n: store.create(schema, "person", {"name": n})["id"] for n in ("Alice", "Bob", "Chloé")}


@pytest.fixture
def make_task(store, schema, people):
    def _make(title="T", **values):
        return store.create(schema, "task", {"title": title, **values}, now=NOW)
    return _make
