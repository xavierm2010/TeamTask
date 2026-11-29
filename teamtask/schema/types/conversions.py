"""Conversions de type autorisées (matrice de compatibilité). Toute autre conversion est refusée :
il faut alors créer un nouveau champ. Une conversion s'applique à TOUTES les valeurs ou à aucune."""

from teamtask.schema.types.base import FieldValueError, get_type, register_conversion


def _via_target_validation(value, old_field, new_field, ctx):
    return get_type(new_field.type).validate(value, new_field, ctx)


def _to_text(value, old_field, new_field, ctx):
    return get_type(new_field.type).validate(
        ("%g" % value) if isinstance(value, float) else str(value), new_field, ctx)


def _date_to_datetime(value, old_field, new_field, ctx):
    return value + "T00:00:00"


def _select_to_multiselect(value, old_field, new_field, ctx):
    return [value]


def _multiselect_to_select(value, old_field, new_field, ctx):
    if len(value) > 1:
        raise FieldValueError("err.field.invalid", detail="several values")
    return value[0]


for _pair in (("short_text", "long_text"), ("long_text", "short_text"), ("short_text", "integer"),
              ("short_text", "decimal"), ("integer", "decimal"), ("decimal", "integer")):
    register_conversion(*_pair, _via_target_validation)
for _pair in (("integer", "short_text"), ("decimal", "short_text"), ("date", "short_text")):
    register_conversion(*_pair, _to_text)
register_conversion("date", "datetime", _date_to_datetime)
register_conversion("select", "multiselect", _select_to_multiselect)
register_conversion("multiselect", "select", _multiselect_to_select)
