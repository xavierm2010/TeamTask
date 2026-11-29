"""Types texte court et texte long."""

from teamtask.core.errors import SchemaError
from teamtask.schema.types.base import FieldType, FieldValueError, register_type


class _TextType(FieldType):
    filter_ops = ("eq", "contains", "empty")
    params_allowed = ("max_length",)
    max_default = 255
    max_limit = 2000
    can_sort_values = True

    def check_definition(self, field, schema):
        super().check_definition(field, schema)
        limit = field.params.get("max_length", self.max_default)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= self.max_limit:
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: max_length must be 1..{self.max_limit}")

    def validate(self, value, field, ctx):
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise FieldValueError("err.field.invalid", detail="text expected")
        text = str(value).strip()
        limit = field.params.get("max_length", self.max_default)
        if len(text) > limit:
            raise FieldValueError("err.field.tooLong", max=limit)
        return text

    def search_sql(self, field, needle, ctx):
        return self._op_contains(field, needle, ctx)

    def sort_sql(self, field, ctx):
        return "tt_fold(json_extract(data, ?))", ["$." + field.key]


@register_type
class ShortText(_TextType):
    name = "short_text"


@register_type
class LongText(_TextType):
    name = "long_text"
    filter_ops = ("contains", "empty")
    max_default = 20000
    max_limit = 200000
    supports_filter = False

    def can_sort(self, field):
        return False
