"""Schéma de départ GÉNÉRIQUE (config/default_schema.json), libellés en anglais et en français."""

import json

from teamtask.core.paths import resource_path
from teamtask.core.errors import SchemaError
from teamtask.schema.model import Schema


def default_schema():
    path = resource_path("config/default_schema.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return Schema.from_dict(json.load(f))
    except FileNotFoundError:
        raise SchemaError("err.schema.resourceMissing", path=str(path))
