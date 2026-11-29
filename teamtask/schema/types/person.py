"""Type « personne » : référence (identifiant stable) vers un enregistrement de l'entité `person`."""

from teamtask.core.errors import SchemaError
from teamtask.schema.types.base import FieldType, FieldValueError, register_type


@register_type
class Person(FieldType):
    name = "person"
    filter_widget = "multiselect"
    filter_ops = ("in", "eq", "all", "empty")
    params_allowed = ("multiple",)

    def check_definition(self, field, schema):
        super().check_definition(field, schema)
        if not isinstance(field.params.get("multiple", False), bool):
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: multiple must be true/false")
        if field.params.get("multiple") and field.sortable:
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: a multi-person field cannot be sortable")

    def is_list(self, field):
        return bool(field.params.get("multiple"))

    def can_sort(self, field):
        return not self.is_list(field)

    def validate(self, value, field, ctx):
        if self.is_list(field):
            values = value if isinstance(value, (list, tuple)) else [value]
            result = []
            for item in values:
                if not ctx.person_exists(item):
                    raise FieldValueError("err.field.unknownPerson")
                if item not in result:
                    result.append(item)
            return result
        if isinstance(value, (list, tuple)) or not ctx.person_exists(value):
            raise FieldValueError("err.field.unknownPerson")
        return value

    def display_text(self, value, field, ctx):
        ids = value if isinstance(value, list) else [value]
        return ", ".join(ctx.person_name(i) or str(i) for i in ids if i)

    def _op_eq(self, field, arg, ctx):
        if self.is_list(field):
            return self._op_in(field, [arg], ctx)
        return super()._op_eq(field, arg, ctx)

    def search_sql(self, field, needle, ctx):
        ids = ctx.people_matching(needle)
        if not ids:
            return "0=1", []
        return self._op_in(field, ids, ctx)

    def sort_sql(self, field, ctx):
        title = ctx.schema.entity("person").by_role("title").key
        return ("(SELECT tt_fold(json_extract(p.data, ?)) FROM records p WHERE p.id = json_extract(records.data, ?))",
                ["$." + title, "$." + field.key])
