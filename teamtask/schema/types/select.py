"""Listes déroulantes à choix unique et à choix multiple (valeurs = identifiants d'options stables)."""

from teamtask.schema.types.base import FieldType, FieldValueError, register_type


class _OptionType(FieldType):
    needs_optionset = True
    filter_widget = "multiselect"

    def _options(self, field, ctx):
        return ctx.schema.optionset(field.optionset)

    def _check(self, option_id, field, ctx):
        option = self._options(field, ctx).get(option_id) if isinstance(option_id, str) else None
        if option is None or not option.active:
            raise FieldValueError("err.field.unknownOption")
        return option_id

    def _matching_ids(self, field, needle, ctx):
        needle = needle.casefold()
        return [o.id for o in self._options(field, ctx).options
                if needle in ctx.label(o.label).casefold()]


@register_type
class Select(_OptionType):
    name = "select"
    filter_ops = ("in", "eq", "empty")

    def validate(self, value, field, ctx):
        return self._check(value, field, ctx)

    def display_text(self, value, field, ctx):
        option = self._options(field, ctx).get(value)
        return ctx.label(option.label) if option else str(value)

    def search_sql(self, field, needle, ctx):
        ids = self._matching_ids(field, needle, ctx)
        if not ids:
            return "0=1", []
        return self._op_in(field, ids, ctx)

    def sort_sql(self, field, ctx):
        ordered = [o.id for o in self._options(field, ctx).options]
        whens = " ".join("WHEN ? THEN %d" % i for i in range(len(ordered)))
        return f"CASE json_extract(data, ?) {whens} END", ["$." + field.key] + ordered


@register_type
class MultiSelect(_OptionType):
    name = "multiselect"
    kind = "list"
    filter_ops = ("in", "any", "all", "empty")

    def can_sort(self, field):
        return False

    def validate(self, value, field, ctx):
        values = value if isinstance(value, (list, tuple)) else [value]
        result = []
        for item in values:
            self._check(item, field, ctx)
            if item not in result:
                result.append(item)
        return result

    def display_text(self, value, field, ctx):
        opts = self._options(field, ctx)
        return ", ".join(ctx.label(opts.get(v).label) if opts.get(v) else str(v) for v in value or [])

    def search_sql(self, field, needle, ctx):
        ids = self._matching_ids(field, needle, ctx)
        if not ids:
            return "0=1", []
        return self._op_in(field, ids, ctx)
