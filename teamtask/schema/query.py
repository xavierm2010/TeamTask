"""Compilation des filtres, de la recherche et du tri en SQL PARAMÉTRÉ (jamais de texte issu des
données dans la requête : les clés de champ sont validées contre le schéma)."""

from teamtask.core.errors import FilterError
from teamtask.schema.types import get_type

CORE_SORT = {"created_at": "created_at", "updated_at": "updated_at", "seq": "seq", "display_id": "tt_fold(display_id)"}


def _normalize_spec(spec):
    if isinstance(spec, dict):
        return spec
    if isinstance(spec, (list, tuple)):
        return {"in": list(spec)}
    return {"eq": spec}


def compile_filters(ctx, entity_schema, filters):
    clauses, params = [], []
    for key, spec in (filters or {}).items():
        if key == "display_id":
            spec = _normalize_spec(spec)
            if set(spec) != {"contains"}:
                raise FilterError("err.filter.unsupportedOp", op=",".join(spec), field=key)
            clauses.append("tt_fold(display_id) LIKE ? ESCAPE '\\'")
            from teamtask.schema.types.base import _escape_like
            params.append("%" + _escape_like(str(spec["contains"]).casefold()) + "%")
            continue
        field = entity_schema.field(key)
        if field is None or not field.filterable:
            raise FilterError("err.filter.unknownField", field=key)
        clause, p = get_type(field.type).filter_sql(field, _normalize_spec(spec), ctx)
        clauses.append(f"({clause})")
        params.extend(p)
    return clauses, params


def compile_search(ctx, entity_schema, needle):
    clauses, params = [], []
    for token in str(needle or "").split():
        alternatives, token_params = ["tt_fold(display_id) LIKE ? ESCAPE '\\'"], []
        from teamtask.schema.types.base import _escape_like
        token_params.append("%" + _escape_like(token.casefold()) + "%")
        for field in entity_schema.active_fields():
            if not field.searchable:
                continue
            found = get_type(field.type).search_sql(field, token, ctx)
            if found:
                alternatives.append(f"({found[0]})")
                token_params.extend(found[1])
        clauses.append("(" + " OR ".join(alternatives) + ")")
        params.extend(token_params)
    return clauses, params


def compile_sort(ctx, entity_schema, sort):
    parts, params = [], []
    for key, direction in (sort or [("created_at", "asc")]):
        direction = "DESC" if str(direction).lower() == "desc" else "ASC"
        if key in CORE_SORT:
            parts.append(f"{CORE_SORT[key]} {direction}")
            continue
        field = entity_schema.field(key)
        if field is None or not field.sortable:
            raise FilterError("err.sort.unknownField", field=key)
        expr, p = get_type(field.type).sort_sql(field, ctx)
        parts.append(f"({expr}) IS NULL, ({expr}) {direction}")
        params.extend(p + p)
    parts.append("created_at ASC")
    parts.append("id ASC")
    return ", ".join(parts), params
