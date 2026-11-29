"""Type de champ de base et registre. AJOUTER UN TYPE = ajouter un fichier dans ce dossier."""

from teamtask.core.errors import FilterError, SchemaError

_REGISTRY = {}
_CONVERSIONS = {}          # (type_source, type_cible) -> fonction de conversion d'une valeur


class FieldValueError(Exception):
    """Valeur refusée par un type (convertie en ValidationError avec le libellé du champ)."""

    def __init__(self, code, **params):
        super().__init__(code)
        self.code, self.params = code, params


def register_type(cls):
    """Décorateur : enregistre une classe FieldType sous `cls.name`."""
    if not cls.name:
        raise ValueError("a field type needs a name")
    _REGISTRY[cls.name] = cls()
    return cls


def register_conversion(source, target, fn):
    _CONVERSIONS[(source, target)] = fn


def get_type(name):
    try:
        return _REGISTRY[name]
    except KeyError:
        raise SchemaError("err.schema.invalid", detail=f"unknown field type {name!r}")


def known_types():
    return sorted(_REGISTRY)


def conversion(source, target):
    return _CONVERSIONS.get((source, target))


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class FieldType:
    name = ""
    kind = "scalar"                  # "scalar" | "list"
    filter_widget = "text"           # indication pour l'interface : text, multiselect, range, daterange, checkbox
    filter_ops = ()                  # opérateurs de filtre pris en charge
    needs_optionset = False
    supports_filter = True
    params_allowed = ()              # paramètres de définition acceptés (ex. max_length)

    # ---- définition ----
    def check_definition(self, field, schema):
        if self.needs_optionset:
            if not field.optionset or field.optionset not in schema.optionsets:
                raise SchemaError("err.schema.invalid", detail=f"{field.key}: unknown or missing list {field.optionset!r}")
        elif field.optionset:
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: type {self.name} takes no list")
        unknown = set(field.params) - set(self.params_allowed)
        if unknown:
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: unknown parameter(s) {sorted(unknown)}")
        if field.filterable and not self.supports_filter:
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: type {self.name} cannot be filtered")
        if field.sortable and not self.can_sort(field):
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: type {self.name} cannot be sorted")

    def can_sort(self, field):
        return True

    def new_field_defaults(self):
        """Indicateurs par défaut d'un champ créé sans les préciser (adaptés au type)."""
        probe = type("Probe", (), {"params": {}, "key": "x"})()
        return {"filterable": self.supports_filter,
                "searchable": type(self).search_sql is not FieldType.search_sql,
                "sortable": self.can_sort(probe)}

    def is_list(self, field):
        return self.kind == "list"

    # ---- valeurs ----
    def validate(self, value, field, ctx):
        raise NotImplementedError

    def is_empty(self, value):
        return value is None or value == "" or value == []

    def default_value(self, field, now):
        return field.default

    def display_text(self, value, field, ctx):
        return "" if value is None else str(value)

    # ---- requêtes ----
    def _expr(self, field):
        return "json_extract(data, ?)", ["$." + field.key]

    def filter_sql(self, field, spec, ctx):
        clauses, params = [], []
        for op, arg in spec.items():
            if op not in self.filter_ops:
                raise FilterError("err.filter.unsupportedOp", op=op, field=field.key)
            if op in ("in", "any") and isinstance(arg, (list, tuple)) and None in arg:
                # `None` dans la liste = « ou valeur vide » (ex. « Non assigné » + une personne)
                clause, p = self._op_empty(field, True, ctx)
                rest = [v for v in arg if v is not None]
                if rest:
                    more, mp = getattr(self, "_op_" + op)(field, rest, ctx)
                    clause, p = f"({clause} OR {more})", p + mp
                clauses.append(clause)
                params.extend(p)
                continue
            method = getattr(self, "_op_" + op)
            clause, p = method(field, arg, ctx)
            clauses.append(clause)
            params.extend(p)
        return " AND ".join(clauses) if clauses else "1=1", params

    def _op_empty(self, field, arg, ctx):
        expr, p = self._expr(field)
        if self.is_list(field):
            clause = "(json_extract(data, ?) IS NULL OR json_array_length(data, ?) = 0)"
            params = p + p
        else:
            clause, params = f"({expr} IS NULL OR {expr} = '')", p + p
        return (clause if arg else f"NOT {clause}"), params

    def _op_eq(self, field, arg, ctx):
        expr, p = self._expr(field)
        return f"{expr} = ?", p + [self.sql_value(arg)]

    def _op_in(self, field, arg, ctx):
        if not isinstance(arg, (list, tuple)) or not arg:
            raise FilterError("err.filter.invalid", field=field.key, detail="non-empty list expected")
        marks = ",".join("?" * len(arg))
        if self.is_list(field):
            return (f"EXISTS (SELECT 1 FROM json_each(data, ?) WHERE value IN ({marks}))",
                    ["$." + field.key] + [self.sql_value(v) for v in arg])
        expr, p = self._expr(field)
        return f"{expr} IN ({marks})", p + [self.sql_value(v) for v in arg]

    _op_any = _op_in

    def _op_all(self, field, arg, ctx):
        if not isinstance(arg, (list, tuple)) or not arg:
            raise FilterError("err.filter.invalid", field=field.key, detail="non-empty list expected")
        return (" AND ".join("EXISTS (SELECT 1 FROM json_each(data, ?) WHERE value = ?)" for _ in arg),
                [x for v in arg for x in ("$." + field.key, self.sql_value(v))])

    def _op_contains(self, field, arg, ctx):
        expr, p = self._expr(field)
        return f"tt_fold({expr}) LIKE ? ESCAPE '\\'", p + ["%" + _escape_like(str(arg).casefold()) + "%"]

    def _op_range(self, field, arg, ctx):
        if not isinstance(arg, (list, tuple)) or len(arg) != 2:
            raise FilterError("err.filter.invalid", field=field.key, detail="[min, max] expected")
        expr, p = self._expr(field)
        clauses, params = [], []
        if arg[0] is not None:
            clauses.append(f"{expr} >= ?")
            params += p + [self.sql_value(arg[0])]
        if arg[1] is not None:
            clauses.append(f"{expr} <= ?")
            params += p + [self.sql_value(arg[1])]
        return (" AND ".join(clauses) or "1=1"), params

    def sql_value(self, value):
        return int(value) if isinstance(value, bool) else value

    def search_sql(self, field, needle, ctx):
        """Clause de recherche plein texte pour ce champ, ou None s'il n'est pas cherchable."""
        return None

    def sort_sql(self, field, ctx):
        return self._expr(field)
