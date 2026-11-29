"""Type case à cocher (vrai / faux)."""

from teamtask.schema.types.base import FieldType, FieldValueError, register_type

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@register_type
class Checkbox(FieldType):
    name = "checkbox"
    filter_ops = ("eq",)
    filter_widget = "checkbox"

    def validate(self, value, field, ctx):
        if isinstance(value, bool):
            return value
        if value in (0, 1):
            return bool(value)
        text = str(value).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise FieldValueError("err.field.invalid", detail="true/false")

    def _op_eq(self, field, arg, ctx):
        """Une case jamais renseignée compte comme décochée : « Non » la retrouve, « Oui » seulement les cases cochées."""
        expr, p = self._expr(field)
        if arg is False:
            return f"({expr} IS NULL OR {expr} = 0)", p + p
        return f"{expr} = 1", p

    def display_text(self, value, field, ctx):
        return "true" if value else "false"
