"""Vues enregistrées : un nom + des filtres, une recherche et un tri. Propres à chaque poste (aucune synchro)."""

import uuid

from teamtask.core.errors import BusinessRuleError

MAX_VIEWS = 50
MAX_NAME = 60


def normalize_views(schema, entity, views):
    es = schema.entity(entity)
    if not isinstance(views, list):
        raise BusinessRuleError("err.view.invalid")
    if len(views) > MAX_VIEWS:
        raise BusinessRuleError("err.view.tooMany", max=MAX_VIEWS)
    clean, seen = [], set()
    for view in views:
        if not isinstance(view, dict):
            raise BusinessRuleError("err.view.invalid")
        name = str(view.get("name") or "").strip()[:MAX_NAME]
        if not name:
            raise BusinessRuleError("err.view.nameRequired")
        view_id = str(view.get("id") or uuid.uuid4().hex[:10])
        if view_id in seen:
            view_id = uuid.uuid4().hex[:10]
        seen.add(view_id)
        filters = view.get("filters") if isinstance(view.get("filters"), dict) else {}
        filters = {k: v for k, v in filters.items() if k == "display_id" or es.field(k) is not None}   # champ supprimé depuis : ignoré
        sort = [[str(k), "desc" if d == "desc" else "asc"] for k, d in
                (s for s in (view.get("sort") or []) if isinstance(s, (list, tuple)) and len(s) == 2)
                if es.field(str(k)) is not None or k in ("created_at", "updated_at", "seq", "display_id")]
        clean.append({"id": view_id, "name": name, "filters": filters,
                      "search": str(view.get("search") or "")[:200], "sort": sort})
    return clean
