"""Types nombre entier et nombre décimal."""

import math

from teamtask.core.errors import SchemaError
from teamtask.schema.types.base import FieldType, FieldValueError, register_type


class _NumberType(FieldType):
    filter_ops = ("eq", "in", "range", "empty")
    filter_widget = "range"
    params_allowed = ("min", "max")

    def check_definition(self, field, schema):
        super().check_definition(field, schema)
        lo, hi = field.params.get("min"), field.params.get("max")
        for bound in (lo, hi):
            if bound is not None and (isinstance(bound, bool) or not isinstance(bound, (int, float))):
                raise SchemaError("err.schema.invalid", detail=f"{field.key}: min/max must be numbers")
        if lo is not None and hi is not None and lo > hi:
            raise SchemaError("err.schema.invalid", detail=f"{field.key}: min > max")

    def _parse(self, value):
        raise NotImplementedError

    def validate(self, value, field, ctx):
        number = self._parse(value)
        lo, hi = field.params.get("min"), field.params.get("max")
        if lo is not None and number < lo:
            raise FieldValueError("err.field.min", min=lo)
        if hi is not None and number > hi:
            raise FieldValueError("err.field.max", max=hi)
        return number


@register_type
class Integer(_NumberType):
    name = "integer"

    def _parse(self, value):
        if isinstance(value, bool):
            raise FieldValueError("err.field.invalid", detail="integer expected")
        if isinstance(value, int):
            return value
        try:
            if isinstance(value, float):
                if value != int(value):
                    raise ValueError
                return int(value)
            return int(str(value).strip())
        except (ValueError, OverflowError):
            raise FieldValueError("err.field.invalid", detail="integer expected")


@register_type
class Decimal(_NumberType):
    name = "decimal"

    def _parse(self, value):
        if isinstance(value, bool):
            raise FieldValueError("err.field.invalid", detail="number expected")
        try:
            number = float(str(value).strip().replace(",", ".")) if isinstance(value, str) else float(value)
        except (ValueError, OverflowError):
            raise FieldValueError("err.field.invalid", detail="number expected")
        if not math.isfinite(number):
            raise FieldValueError("err.field.invalid", detail="finite number expected")
        return number
