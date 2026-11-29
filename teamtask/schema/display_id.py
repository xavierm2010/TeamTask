"""
Identifiant affiché : gabarit configurable, calculé UNE FOIS à la création puis figé.

L'identifiant technique (UUID) reste la seule clé des relations ; le gabarit ne peut donc jamais
compromettre l'intégrité des données.

Jetons : {seq} ou {seq:5} (numéro, rempli de zéros) · {year} · {yy} · {field:clé}
Exemples : TASK-{seq:5}  ·  {year}-{seq:4}  ·  {field:category}-{seq:3}
Portée du compteur : global | year | field:<clé> (un compteur par valeur du champ).
"""

import re

from teamtask.core.errors import SchemaError
from teamtask.schema.types import get_type

TOKEN_RE = re.compile(r"\{([a-z]+)(?::([^{}]*))?\}")
MAX_TEMPLATE = 80
SCOPE_FIELD_TYPES = ("select", "person", "short_text")
UNSAFE_RE = re.compile(r"[^\w.\-]+", re.UNICODE)


def _bad(detail):
    raise SchemaError("err.schema.idTemplate", detail=detail)


def parse_template(template, entity_schema):
    if not isinstance(template, str) or not template.strip() or len(template) > MAX_TEMPLATE:
        _bad(f"1..{MAX_TEMPLATE} characters expected")
    parts, position, seq_count = [], 0, 0
    for match in TOKEN_RE.finditer(template):
        literal = template[position:match.start()]
        _check_literal(literal)
        if literal:
            parts.append(("lit", literal))
        name, arg = match.group(1), match.group(2)
        if name == "seq":
            width = 1
            if arg is not None:
                if not arg.isdigit() or not 1 <= int(arg) <= 12:
                    _bad("{seq:N} needs N between 1 and 12")
                width = int(arg)
            parts.append(("seq", width))
            seq_count += 1
        elif name in ("year", "yy") and arg is None:
            parts.append((name, None))
        elif name == "field" and arg:
            field = entity_schema.field(arg)
            if field is None:
                _bad(f"unknown field {arg!r}")
            if field.type not in SCOPE_FIELD_TYPES or get_type(field.type).is_list(field):
                _bad(f"field {arg!r} cannot be used in an identifier")
            if not field.required:
                _bad(f"field {arg!r} must be required to be used in an identifier")
            parts.append(("field", arg))
        else:
            _bad(f"unknown token {match.group(0)!r}")
        position = match.end()
    tail = template[position:]
    _check_literal(tail)
    if tail:
        parts.append(("lit", tail))
    if seq_count != 1:
        _bad("exactly one {seq} token is required (it guarantees uniqueness)")
    return parts


def _check_literal(text):
    if "{" in text or "}" in text:
        _bad("unbalanced braces")
    if any(ord(c) < 32 for c in text):
        _bad("control characters are not allowed")


def validate_config(entity_schema):
    config = entity_schema.id
    if config.template is None:
        return
    parse_template(config.template, entity_schema)
    scope = config.scope
    if scope in ("global", "year"):
        return
    if scope.startswith("field:"):
        field = entity_schema.field(scope[6:])
        if (field is None or field.type not in SCOPE_FIELD_TYPES or not field.required
                or get_type(field.type).is_list(field)):
            _bad(f"scope {scope!r}: needs an active, required, single-valued field")
        return
    _bad(f"unknown scope {scope!r}")


def sanitize(text):
    return UNSAFE_RE.sub("-", str(text).strip()).strip("-")


def scope_key(entity_schema, data, now):
    scope = entity_schema.id.scope
    if scope == "global":
        return "all"
    if scope == "year":
        return str(now.year)
    return sanitize(data.get(scope[6:], "")) or "none"


def render(entity_schema, ctx, parts, seq, data, now):
    out = []
    for kind, arg in parts:
        if kind == "lit":
            out.append(arg)
        elif kind == "seq":
            out.append(str(seq).zfill(arg))
        elif kind == "year":
            out.append(str(now.year))
        elif kind == "yy":
            out.append("%02d" % (now.year % 100))
        else:
            field = entity_schema.field(arg)
            value = data.get(arg)
            text = ""
            if value is not None:
                if field.type == "select":
                    option = ctx.schema.optionset(field.optionset).get(value)
                    text = (option.attrs.get("code") if option and option.attrs.get("code") else
                            get_type("select").display_text(value, field, ctx))
                else:
                    text = get_type(field.type).display_text(value, field, ctx)
            text = sanitize(text)
            if not text:
                from teamtask.core.errors import ValidationError
                raise ValidationError([{"field": arg, "code": "err.displayId.fieldEmpty", "params": {"field": arg}}])
            out.append(text)
    return "".join(out)
