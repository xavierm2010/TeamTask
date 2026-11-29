"""Types date et date-heure (ISO 8601, stockés en texte : l'ordre alphabétique = l'ordre chronologique)."""

from datetime import date, datetime

from teamtask.schema.types.base import FieldType, FieldValueError, register_type


class _TemporalType(FieldType):
    filter_ops = ("eq", "range", "empty")
    filter_widget = "daterange"

    def default_value(self, field, now):
        token = field.default
        if token == "@today":
            return now.date().isoformat()
        if token == "@now":
            return now.replace(microsecond=0, tzinfo=None).isoformat()
        return token


@register_type
class Date(_TemporalType):
    name = "date"

    def validate(self, value, field, ctx):
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        try:
            return date.fromisoformat(str(value).strip()[:10]).isoformat()   # tolère "2026-11-16T00:00:00"
        except ValueError:
            raise FieldValueError("err.field.invalid", detail="YYYY-MM-DD")


@register_type
class DateTime(_TemporalType):
    name = "datetime"

    def validate(self, value, field, ctx):
        if isinstance(value, datetime):
            return value.replace(microsecond=0, tzinfo=None).isoformat()
        if isinstance(value, date):
            return datetime(value.year, value.month, value.day).isoformat()
        text = str(value).strip().replace(" ", "T")
        try:
            if len(text) == 10:
                text += "T00:00:00"
            return datetime.fromisoformat(text).replace(microsecond=0, tzinfo=None).isoformat()
        except ValueError:
            raise FieldValueError("err.field.invalid", detail="YYYY-MM-DDTHH:MM")
