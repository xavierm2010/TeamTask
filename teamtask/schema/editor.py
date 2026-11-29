"""
Évolution du schéma SANS perte de données.

Un SchemaEditor travaille sur une COPIE du schéma ; chaque opération est validée immédiatement
(l'état reste toujours valide) et consigne son impact (`editor.impact`) pour un aperçu
« N enregistrements concernés » AVANT validation. Rien n'est écrit tant que
`SchemaStore.commit(editor)` n'est pas appelé : il vérifie la révision (verrou optimiste), exécute
les migrations de données en une seule transaction, puis écrit le schéma.

Règles de sûreté :
  - la CLÉ d'un champ est immuable ; seuls les libellés changent ;
  - supprimer un champ = l'ARCHIVER (valeurs conservées) ; la purge est explicite et exporte d'abord ;
  - changer de type n'est possible que selon la matrice de compatibilité, tout ou rien ;
  - une option de liste se renomme (libellé seul), se désactive ou se fusionne ; on ne la supprime que
    si elle n'est plus utilisée ;
  - rendre un champ obligatoire n'invalide jamais les enregistrements existants.
"""

import json
import uuid
from types import SimpleNamespace

from teamtask.core.errors import SchemaError
from teamtask.schema.model import (DEFAULT_VISIBILITY, KEY_RE, FieldDef, IdConfig, Option, OptionSet,
                                   RESERVED_KEYS, Schema)
from teamtask.schema.records import REMOVE
from teamtask.schema.types import conversion, get_type

CHANGEABLE = {"label", "required", "default", "visibility", "editable", "filterable", "searchable",
              "sortable", "role", "order", "params"}


class SchemaEditor:
    def __init__(self, schema, records=None):
        self.base_revision = schema.revision
        self.schema = schema.copy()
        self._base_dict = schema.to_dict()
        self.records = records
        self.impact = []
        self._data_ops = []

    def base_schema_dict(self):
        """Le schéma tel qu'il était à l'ouverture de l'éditeur (pour savoir si quelque chose a changé)."""
        return self._base_dict

    # ---------- infrastructure ----------
    def _apply(self, fn):
        backup = self.schema.to_dict()
        ops_before = len(self._data_ops)
        impact_before = len(self.impact)
        try:
            result = fn()
            self.schema.validate()
            return result
        except Exception:
            self.schema = Schema.from_dict(backup, validate=False)
            del self._data_ops[ops_before:]
            del self.impact[impact_before:]
            raise

    def _entity(self, key):
        return self.schema.entity(key)

    def _field(self, entity, key, include_archived=False):
        field = self._entity(entity).field(key, include_archived)
        if field is None:
            raise SchemaError("err.schema.unknownField", field=key)
        return field

    def _optionset(self, set_id):
        s = self.schema.optionset(set_id)
        if s is None:
            raise SchemaError("err.schema.invalid", detail=f"unknown list {set_id!r}")
        return s

    def _note(self, op, affected=0, **info):
        self.impact.append({"op": op, "affected": affected, **info})

    def _need_records(self):
        if self.records is None:
            raise SchemaError("err.schema.invalid", detail="this operation needs access to the data")
        return self.records

    # ---------- listes d'options ----------
    @staticmethod
    def _new_option_id(optionset):
        while True:
            candidate = "o_" + uuid.uuid4().hex[:8]
            if optionset.get(candidate) is None:
                return candidate

    def add_optionset(self, set_id, label, options=()):
        def op():
            if set_id in self.schema.optionsets:
                raise SchemaError("err.schema.invalid", detail=f"list {set_id!r} already exists")
            new = OptionSet(set_id, label, [])
            self.schema.optionsets[set_id] = new
            for o in options:
                self._add_option(new, **o)
        self._apply(op)
        self._note("add_optionset", optionset=set_id)

    def rename_optionset(self, set_id, label):
        self._apply(lambda: setattr(self._optionset(set_id), "label", label))

    def remove_optionset(self, set_id):
        def op():
            self._optionset(set_id)
            users = [f"{e}.{f.key}" for e, f in self.schema.fields_using_optionset(set_id)]
            if users:
                raise SchemaError("err.schema.optionsetUsed", fields=", ".join(users))
            del self.schema.optionsets[set_id]
        self._apply(op)

    def _add_option(self, optionset, label, id=None, active=True, semantic=None, attrs=None):
        option = Option(id or self._new_option_id(optionset), label, active, semantic, dict(attrs or {}))
        optionset.options.append(option)
        return option.id

    def add_option(self, set_id, label, **kwargs):
        result = self._apply(lambda: self._add_option(self._optionset(set_id), label, **kwargs))
        self._note("add_option", optionset=set_id, option=result)
        return result

    def _option(self, set_id, option_id):
        option = self._optionset(set_id).get(option_id)
        if option is None:
            raise SchemaError("err.schema.invalid", detail=f"unknown option {set_id}.{option_id}")
        return option

    def rename_option(self, set_id, option_id, label):
        """Change le LIBELLÉ seulement : l'identifiant, donc les données, ne bougent pas."""
        self._apply(lambda: setattr(self._option(set_id, option_id), "label", label))

    def set_option_attrs(self, set_id, option_id, attrs):
        self._apply(lambda: setattr(self._option(set_id, option_id), "attrs", dict(attrs)))

    def set_option_semantic(self, set_id, option_id, semantic):
        self._apply(lambda: setattr(self._option(set_id, option_id), "semantic", semantic))

    def set_option_active(self, set_id, option_id, active):
        """Désactiver = ne plus pouvoir CHOISIR l'option ; les anciennes valeurs restent affichées."""
        cleared = []

        def op():
            self._option(set_id, option_id).active = bool(active)
            if not active:                      # une option désactivée ne peut plus servir de valeur par défaut
                for entity, field in self.schema.fields_using_optionset(set_id):
                    if field.default == option_id:
                        field.default = None
                        cleared.append(f"{entity}.{field.key}")
        self._apply(op)
        if cleared:
            self._note("default_cleared", fields=cleared, optionset=set_id, option=option_id)
        if not active and self.records is not None:
            self._note("deactivate_option", self.records.count_option_usage(self.schema, set_id, option_id),
                       optionset=set_id, option=option_id)

    def reorder_options(self, set_id, ordered_ids):
        def op():
            optionset = self._optionset(set_id)
            if sorted(ordered_ids) != sorted(o.id for o in optionset.options):
                raise SchemaError("err.schema.invalid", detail="reorder needs every option exactly once")
            optionset.options.sort(key=lambda o: ordered_ids.index(o.id))
        self._apply(op)

    def remove_option(self, set_id, option_id):
        """Suppression réservée aux options INUTILISÉES (sinon : désactiver ou fusionner)."""
        records = self._need_records()

        def op():
            self._option(set_id, option_id)
            count = records.count_option_usage(self.schema, set_id, option_id)
            if count:
                raise SchemaError("err.schema.optionUsed", count=count)
            optionset = self._optionset(set_id)
            optionset.options = [o for o in optionset.options if o.id != option_id]
        self._apply(op)

    def merge_options(self, set_id, from_id, into_id):
        """Reporte toutes les valeurs de `from_id` sur `into_id`, puis retire `from_id`."""
        records = self._need_records()

        def op():
            self._option(set_id, from_id)
            target = self._option(set_id, into_id)
            if from_id == into_id or not target.active:
                raise SchemaError("err.schema.invalid", detail="merge target must be another active option")
            affected = records.count_option_usage(self.schema, set_id, from_id)
            for entity, field in self.schema.fields_using_optionset(set_id):
                if field.default == from_id:
                    field.default = into_id
                self._data_ops.append(self._remap_op(entity, field, from_id, into_id))
            optionset = self._optionset(set_id)
            optionset.options = [o for o in optionset.options if o.id != from_id]
            self._note("merge_options", affected, optionset=set_id, option=from_id, into=into_id)
        self._apply(op)

    @staticmethod
    def _remap_op(entity, field, from_id, into_id):
        is_list = get_type(field.type).is_list(field)

        def run(ctx):
            def fn(value, record):
                if is_list:
                    mapped = [into_id if v == from_id else v for v in value]
                    return list(dict.fromkeys(mapped))
                return into_id if value == from_id else value
            ctx.records.map_field(entity, field.key, fn)
        return run

    # ---------- champs ----------
    def add_field(self, entity, definition):
        def op():
            es = self._entity(entity)
            d = dict(definition)
            key = d.get("key", "")
            if not isinstance(key, str) or not KEY_RE.match(key) or key in RESERVED_KEYS:
                raise SchemaError("err.schema.keyInvalid", key=key)
            if es.field(key, include_archived=True) is not None:
                raise SchemaError("err.schema.keyExists", field=key)
            ftype = get_type(d["type"]) if d.get("type") else None
            if ftype is None:
                raise SchemaError("err.schema.invalid", detail="field type required")
            flags = ftype.new_field_defaults()
            es.fields.append(FieldDef(
                key=key, label=d.get("label", ""), type=d["type"], required=d.get("required", False),
                default=d.get("default"), optionset=d.get("optionset"), params=dict(d.get("params") or {}),
                visibility={**DEFAULT_VISIBILITY, **(d.get("visibility") or {})}, editable=d.get("editable", True),
                filterable=d.get("filterable", flags["filterable"]), searchable=d.get("searchable", flags["searchable"]),
                sortable=d.get("sortable", flags["sortable"]), role=d.get("role"), archived=False,
                order=d.get("order", max((f.order for f in es.fields), default=0) + 10)))
        self._apply(op)
        self._note("add_field", entity=entity, key=definition.get("key"))

    def update_field(self, entity, field_key, /, **changes):
        """Modifie les propriétés d'un champ (jamais sa clé, son type ni sa liste : voir change_type)."""
        def op():
            field = self._field(entity, field_key)
            for prop in changes:
                if prop not in CHANGEABLE:
                    raise SchemaError("err.schema.fieldNotChangeable", prop=prop)
            if "role" in changes and field.role == "title" and changes["role"] != "title":
                raise SchemaError("err.schema.titleProtected")
            if "params" in changes:
                self._update_params(entity, field, dict(changes.pop("params")))
            for prop, value in changes.items():
                setattr(field, prop, {**DEFAULT_VISIBILITY, **value} if prop == "visibility" else value)
        self._apply(op)

    def _update_params(self, entity, field, new_params):
        if field.type == "person" and "multiple" in new_params and bool(new_params["multiple"]) != bool(field.params.get("multiple")):
            make_list = bool(new_params["multiple"])
            if make_list:
                if field.sortable:
                    field.sortable = False
                self._data_ops.append(lambda ctx, e=entity, k=field.key: ctx.records.map_field(
                    e, k, lambda v, r: [v] if not isinstance(v, list) else v))
            else:
                def single(value, record):
                    from teamtask.schema.types import FieldValueError
                    if isinstance(value, list):
                        if len(value) > 1:
                            raise FieldValueError("err.field.invalid", detail="several values")
                        return value[0] if value else REMOVE
                    return value
                self._data_ops.append(lambda ctx, e=entity, k=field.key: ctx.records.map_field(e, k, single))
        field.params = {**field.params, **new_params}

    def change_optionset(self, entity, key, optionset_id):
        """
        Branche un champ à liste sur UNE AUTRE liste. Autorisé seulement si TOUTES les valeurs déjà saisies existent
        dans la nouvelle liste (mêmes identifiants d'option) : sinon des enregistrements perdraient le sens de leur valeur.
        La valeur par défaut absente de la nouvelle liste est effacée.
        """
        records = self._need_records()

        def op():
            field = self._field(entity, key)
            if not get_type(field.type).needs_optionset:
                raise SchemaError("err.schema.invalid", detail=f"{key}: type {field.type} takes no list")
            target = self._optionset(optionset_id)
            if field.optionset == optionset_id:
                return
            known = {o.id for o in target.options}
            incompatible = []
            for record_id, value in records.export_field_values(entity, key).items():
                if any(v not in known for v in (value if isinstance(value, list) else [value])):
                    incompatible.append(record_id)
            if incompatible:
                raise SchemaError("err.schema.listChangeBlocked", count=len(incompatible), example=incompatible[0])
            affected = records.count_field_values(entity, key)
            field.optionset = optionset_id
            if field.default is not None and field.default not in known:
                field.default = None
            self._note("change_optionset", affected, entity=entity, key=key, optionset=optionset_id)
        self._apply(op)

    def change_type(self, entity, key, new_type, params=None):
        """Conversion de type selon la matrice de compatibilité ; toutes les valeurs ou aucune."""
        records = self._need_records()

        def op():
            old = self._field(entity, key)
            if old.role == "title":
                raise SchemaError("err.schema.titleProtected")
            convert = conversion(old.type, new_type)
            if convert is None:
                raise SchemaError("err.schema.typeChangeBlocked", from_type=old.type, to_type=new_type)
            old_copy = FieldDef(**{**old.__dict__, "params": dict(old.params), "visibility": dict(old.visibility)})
            old.type = new_type
            old.params = dict(params or {})
            flags = get_type(new_type).new_field_defaults()
            old.filterable = old.filterable and flags["filterable"]
            old.sortable = old.sortable and flags["sortable"]
            if old.default is not None:
                old.default = None                       # un défaut d'un autre type n'a plus de sens
            if not get_type(new_type).needs_optionset:
                old.optionset = None
            affected = records.count_field_values(entity, key)

            def run(ctx, new_field=old):
                ctx.records.map_field(entity, key, lambda v, r: convert(v, old_copy, new_field, ctx.validation))
            # contrôle à blanc : on échoue AVANT l'écriture si une valeur ne se convertit pas
            self._dry_run_conversion(entity, key, convert, old_copy, old)
            self._data_ops.append(run)
            self._note("change_type", affected, entity=entity, key=key, from_type=old_copy.type, to_type=new_type)
        self._apply(op)

    def _dry_run_conversion(self, entity, key, convert, old_field, new_field):
        from teamtask.schema.types import FieldValueError
        records = self._need_records()
        ctx = records.context(self.schema)
        bad = []
        for record_id, value in records.export_field_values(entity, key).items():
            try:
                convert(value, old_field, new_field, ctx)
            except FieldValueError:
                bad.append(record_id)
        if bad:
            raise SchemaError("err.schema.typeChangeData", count=len(bad), example=bad[0])

    def archive_field(self, entity, key):
        def op():
            field = self._field(entity, key)
            if field.role == "title":
                raise SchemaError("err.schema.titleProtected")
            field.archived = True
        self._apply(op)
        if self.records is not None:
            self._note("archive_field", self.records.count_field_values(entity, key), entity=entity, key=key)

    def restore_field(self, entity, key):
        self._apply(lambda: setattr(self._field(entity, key, include_archived=True), "archived", False))

    def purge_field(self, entity, key):
        """Supprime DÉFINITIVEMENT les valeurs d'un champ archivé (export JSON automatique avant)."""
        records = self._need_records()

        def op():
            field = self._field(entity, key, include_archived=True)
            if not field.archived:
                raise SchemaError("err.schema.purgeNeedsArchive")
            self._entity(entity).fields.remove(field)
            affected = records.count_field_values(entity, key)

            def run(ctx):
                values = ctx.records.export_field_values(entity, key)
                if ctx.history_dir is not None and values:
                    ctx.history_dir.mkdir(parents=True, exist_ok=True)
                    path = ctx.history_dir / f"purged_{entity}_{key}_{ctx.stamp}.json"
                    path.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")
                ctx.records.map_field(entity, key, lambda v, r: REMOVE)
            self._data_ops.append(run)
            self._note("purge_field", affected, entity=entity, key=key)
        self._apply(op)

    def reorder_fields(self, entity, ordered_keys):
        def op():
            es = self._entity(entity)
            active = [f.key for f in es.active_fields()]
            if sorted(ordered_keys) != sorted(active):
                raise SchemaError("err.schema.invalid", detail="reorder needs every active field exactly once")
            for position, k in enumerate(ordered_keys):
                es.field(k).order = (position + 1) * 10
        self._apply(op)

    def set_id_config(self, entity, template=..., scope=None, recalculate_on_change=None):
        def op():
            config = self._entity(entity).id
            self._entity(entity).id = IdConfig(
                config.template if template is ... else template,
                config.scope if scope is None else scope,
                config.recalculate_on_change if recalculate_on_change is None else bool(recalculate_on_change))
        self._apply(op)

    def set_settings(self, settings):
        """Réglages partagés (ex. {"admins": ["alice"]}) : fusionnés dans les réglages existants."""
        def op():
            if not isinstance(settings, dict):
                raise SchemaError("err.schema.invalid", detail="settings must be an object")
            self.schema.settings = {**self.schema.settings, **settings}
        self._apply(op)

    # ---------- exécution à la validation (appelé par SchemaStore.commit) ----------
    def run_data_ops(self, records, final_schema, history_dir, stamp):
        if not self._data_ops:
            return
        ctx = SimpleNamespace(records=records, schema=final_schema, history_dir=history_dir, stamp=stamp,
                              validation=records.context(final_schema))
        for op in self._data_ops:
            op(ctx)
