"""
Import CSV générique : l'utilisateur associe des colonnes à des champs, chaque ligne est convertie selon le
type du champ puis validée par le moteur (mêmes règles qu'une saisie). Rapport « à blanc » sans écriture ;
l'import réel est UNE transaction (donc un seul fichier de synchronisation).
"""

import csv
import io
import unicodedata

from teamtask.core import i18n
from teamtask.core.errors import BusinessRuleError, TeamTaskError, ValidationError
from teamtask.schema.model import localize
from teamtask.schema.types import get_type
from teamtask.schema.validation import validate_values

MAX_ROWS = 20000
MAX_BYTES = 10_000_000
MULTI_SEPARATOR = "|"
_YES = {"1", "true", "yes", "y", "x", "oui", "vrai", "o", "si", "on"}
_NO = {"0", "false", "no", "n", "non", "faux", "off"}


def _fold(text):
    text = unicodedata.normalize("NFKD", str(text)).casefold().strip()
    return "".join(c for c in text if not unicodedata.combining(c))


def decode(content):
    """Texte d'un fichier : UTF-8 (avec ou sans BOM), à défaut Windows-1252 (export Excel français)."""
    if isinstance(content, str):
        return content
    if len(content) > MAX_BYTES:
        raise BusinessRuleError("err.import.tooLarge")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def parse_csv(content, delimiter=None):
    """-> {"headers", "rows" (listes de textes), "delimiter"}. Délimiteur détecté si non fourni."""
    text = decode(content)
    if not text.strip():
        raise BusinessRuleError("err.import.empty")
    if delimiter is None:
        first = text.splitlines()[0]
        delimiter = max(",;\t|", key=first.count) if any(first.count(c) for c in ",;\t|") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        rows = [r for r in reader if any(cell.strip() for cell in r)]
    except csv.Error as e:
        raise BusinessRuleError("err.import.invalidCsv", detail=str(e))
    if len(rows) < 2:
        raise BusinessRuleError("err.import.noRows")
    if len(rows) - 1 > MAX_ROWS:
        raise BusinessRuleError("err.import.tooManyRows", max=MAX_ROWS)
    headers = [h.strip() for h in rows[0]]
    return {"headers": headers, "rows": rows[1:], "delimiter": delimiter}


def suggest_mapping(entity_schema, headers):
    """Colonne -> clé de champ, d'après la clé ou le libellé (toutes langues, sans accents ni casse)."""
    names = {}
    for field in entity_schema.active_fields():
        if not field.editable:
            continue
        names[_fold(field.key)] = field.key
        labels = field.label.values() if isinstance(field.label, dict) else [field.label]
        for label in labels:
            names.setdefault(_fold(label), field.key)
    mapping, used = {}, set()
    for index, header in enumerate(headers):
        key = names.get(_fold(header))
        if key and key not in used:
            mapping[str(index)] = key
            used.add(key)
    return mapping


class _Lookup:
    """Résolution texte -> identifiant (options de liste, personnes), insensible à la casse et aux accents."""

    def __init__(self, schema, records, language):
        self.schema, self.records, self.language = schema, records, language
        self._options, self._people = {}, None

    def option(self, set_id, text):
        if set_id not in self._options:
            table = {}
            for o in self.schema.optionset(set_id).options:
                if not o.active:
                    continue
                table[_fold(o.id)] = o.id
                for label in (o.label.values() if isinstance(o.label, dict) else [o.label]):
                    table.setdefault(_fold(label), o.id)
                table.setdefault(_fold(localize(o.label, self.language)), o.id)
            self._options[set_id] = table
        return self._options[set_id].get(_fold(text))

    def person(self, text):
        if self._people is None:
            title = self.schema.entity("person").by_role("title")
            self._people = {}
            for p in self.records.list(self.schema, "person"):
                self._people.setdefault(_fold(p["data"].get(title.key, "")), p["id"])
        return self._people.get(_fold(text))


def _convert(field, text, lookup, date_order):
    """Texte brut d'une cellule -> valeur à valider (ou None si vide). Lève ValueError(code) si inexploitable."""
    text = text.strip()
    if text == "":
        return None
    ftype = get_type(field.type)
    if ftype.kind == "list" or (field.type == "person" and ftype.is_list(field)):
        return [_convert_single(field, part, lookup, date_order) for part in text.split(MULTI_SEPARATOR) if part.strip()]
    return _convert_single(field, text, lookup, date_order)


def _convert_single(field, text, lookup, date_order):
    text = text.strip()
    if field.type in ("select", "multiselect"):
        found = lookup.option(field.optionset, text)
        if found is None:
            raise ValueError("err.import.unknownOption")
        return found
    if field.type == "person":
        found = lookup.person(text)
        if found is None:
            raise ValueError("err.import.unknownPerson")
        return found
    if field.type == "checkbox":
        folded = _fold(text)
        if folded in _YES:
            return True
        if folded in _NO:
            return False
        raise ValueError("err.import.badCheckbox")
    if field.type in ("date", "datetime"):
        return _dmy_to_iso(text, date_order)
    if field.type in ("integer", "decimal"):
        cleaned = text.replace(" ", "").replace(" ", "")
        if "," in cleaned and "." not in cleaned:
            cleaned = cleaned.replace(",", ".")
        return cleaned
    return text


def _dmy_to_iso(text, order):
    """« 31/12/2026 » -> « 2026-12-31 » (ordre jour-mois ou mois-jour choisi par l'utilisateur) ; l'ISO passe tel quel."""
    head, _, tail = text.partition(" ")
    for sep in ("/", ".", "-"):
        parts = head.split(sep)
        if len(parts) == 3 and len(parts[0]) <= 2 and parts[2].isdigit() and len(parts[2]) in (2, 4):
            day, month = (parts[0], parts[1]) if order == "dmy" else (parts[1], parts[0])
            year = parts[2] if len(parts[2]) == 4 else "20" + parts[2]
            if day.isdigit() and month.isdigit():
                return f"{year}-{int(month):02d}-{int(day):02d}" + (("T" + tail.strip()) if tail.strip() else "")
    return text


def _row_errors(exc, language):
    if isinstance(exc, ValidationError):
        return [{"field": e["field"], "message": i18n.t(e["code"], **e["params"])} for e in exc.errors]
    return [{"field": None, "message": i18n.t(exc.code, **exc.params)}]


def build_rows(schema, records, entity, parsed, mapping, options=None):
    """Convertit toutes les lignes. -> [{"line", "values", "errors"}] (errors vide = ligne valide)."""
    options = options or {}
    es = schema.entity(entity)
    language = i18n.get_language()
    date_order = "mdy" if options.get("date_order") == "mdy" else "dmy"
    columns = {}
    for index, key in (mapping or {}).items():
        field = es.field(key)
        if field is None or not field.editable:
            raise BusinessRuleError("err.import.badMapping", field=str(key))
        columns[int(index)] = field
    if len({f.key for f in columns.values()}) != len(columns):
        raise BusinessRuleError("err.import.duplicateMapping")
    lookup, ctx, out = _Lookup(schema, records, language), records.context(schema, language), []
    for n, row in enumerate(parsed["rows"], start=2):
        values, errors = {}, []
        for index, field in columns.items():
            cell = row[index] if index < len(row) else ""
            try:
                value = _convert(field, cell, lookup, date_order)
            except ValueError as e:
                errors.append({"field": field.key, "message": i18n.t(str(e), field=localize(field.label, language), value=cell.strip())})
                continue
            if value is not None:
                values[field.key] = value
        if not errors:
            try:
                validate_values(ctx, es, values, "create")
            except TeamTaskError as e:
                errors = _row_errors(e, language)
        out.append({"line": n, "values": values, "errors": errors})
    return out


def report(rows, sample=20):
    bad = [r for r in rows if r["errors"]]
    return {"total": len(rows), "valid": len(rows) - len(bad), "invalid": len(bad),
            "errors": [{"line": r["line"], "errors": r["errors"]} for r in bad[:100]],
            "sample": [{"line": r["line"], "values": r["values"]} for r in rows[:sample] if not r["errors"]]}


class ImportService:
    def __init__(self, workspace, record_service):
        self.ws, self.service = workspace, record_service

    @staticmethod
    def _bytes(content_b64):
        import base64
        import binascii
        try:
            return base64.b64decode(content_b64 or "", validate=False)
        except (binascii.Error, ValueError):
            raise BusinessRuleError("err.import.invalidCsv", detail="base64")

    def analyze(self, entity, content_b64, delimiter=None):
        schema = self.ws.schema()
        es = schema.entity(entity)
        parsed = parse_csv(self._bytes(content_b64), delimiter)
        return {"headers": parsed["headers"], "delimiter": parsed["delimiter"], "total": len(parsed["rows"]),
                "sample": parsed["rows"][:5], "mapping": suggest_mapping(es, parsed["headers"])}

    def _rows(self, entity, content_b64, delimiter, mapping, options):
        parsed = parse_csv(self._bytes(content_b64), delimiter)
        return build_rows(self.ws.schema(), self.ws.records, entity, parsed, mapping, options)

    def preview(self, entity, content_b64, delimiter, mapping, options=None):
        return report(self._rows(entity, content_b64, delimiter, mapping, options))

    def run(self, entity, content_b64, delimiter, mapping, options=None):
        options = options or {}
        rows = self._rows(entity, content_b64, delimiter, mapping, options)
        bad = [r for r in rows if r["errors"]]
        if bad and options.get("on_error") != "skip":
            raise BusinessRuleError("err.import.invalidRows", count=len(bad), line=bad[0]["line"])
        good = [r for r in rows if not r["errors"]]
        created = 0
        with self.ws.records.transaction():                  # tout ou rien, et UN seul fichier de synchro
            for row in good:
                self.service.create(entity, row["values"])
                created += 1
        return {"created": created, "skipped": len(bad), "errors": report(rows)["errors"]}
