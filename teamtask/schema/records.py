"""
Stockage des enregistrements (tâches, activités, personnes, absences… tout est un « enregistrement »).

Colonnes de cœur (identiques pour tous) : id (UUID, immuable), entity, parent_id, seq, display_id
(figé à la création), created_at, updated_at, deleted_at (suppression douce / corbeille).
Les valeurs des champs vivent dans la colonne JSON `data`, indexée par la CLÉ du champ : renommer un
libellé ou archiver un champ ne touche donc jamais aux données.
"""

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from teamtask.core.errors import BusinessRuleError, SchemaError, TeamTaskError, ValidationError
from teamtask.schema import display_id as did
from teamtask.schema import query
from teamtask.schema.types import FieldValueError, get_type
from teamtask.schema.validation import Context, validate_changes, validate_values

REMOVE = object()          # valeur renvoyée par une fonction de map_field pour supprimer la valeur
NO_CHANGE = object()       # « ne pas toucher » (distinct de None = « pas de parent »)


def _fold(value):
    return None if value is None else str(value).casefold()


class RecordNotFound(TeamTaskError):
    pass


class SqliteCounters:
    """Compteurs locaux (un poste). Pour plusieurs postes : sync.counters.ClaimCounters."""

    def __init__(self, store):
        self._store = store

    def next(self, entity, scope):
        with self._store.transaction():
            conn = self._store._conn
            conn.execute("INSERT INTO counters(entity, scope, value) VALUES (?, ?, 1) "
                         "ON CONFLICT(entity, scope) DO UPDATE SET value = value + 1", (entity, scope))
            return conn.execute("SELECT value FROM counters WHERE entity = ? AND scope = ?",
                                (entity, scope)).fetchone()[0]


class _People:
    """Annuaire vu par les types « personne » : les personnes sont des enregistrements `person`."""

    def __init__(self, store, schema):
        self._store, self._schema = store, schema

    def get(self, person_id):
        record = self._store.get(person_id)
        return record if record and record["entity"] == "person" and not record["deleted_at"] else None

    def search(self, needle):
        title = self._schema.entity("person").by_role("title")
        rows = self._store._conn.execute(
            "SELECT id FROM records WHERE entity = 'person' AND deleted_at IS NULL "
            "AND instr(tt_fold(json_extract(data, ?)), ?) > 0", ("$." + title.key, needle.casefold())).fetchall()
        return [r["id"] for r in rows]


class RecordStore:
    def __init__(self, path=":memory:", counters=None, listener=None):
        self._lock = threading.RLock()
        self._depth = 0
        self._pending = []          # événements émis pendant une transaction : publiés au COMMIT, jetés au ROLLBACK
        self.batch_listener = None  # reçoit la liste des événements d'une transaction (un seul fichier de synchro)
        self._applying_remote = False
        self.path = str(path)
        self._connect()
        self.counters = counters or SqliteCounters(self)
        self.listener = listener

    # ---------- infrastructure ----------
    def _connect(self):
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.create_function("tt_fold", 1, _fold, deterministic=True)
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._init_schema()

    def recreate(self):
        """
        Ferme la base, supprime son fichier (et ses fichiers -wal / -shm) puis la recrée vide.
        Le même objet reste utilisé : les références tenues ailleurs (Workspace, SyncEngine, Api) restent valides.
        """
        with self._lock:
            if self._depth:
                raise RuntimeError("recreate() impossible pendant une transaction")
            self._conn.close()
            if self.path != ":memory:":
                try:
                    for suffix in ("", "-wal", "-shm"):
                        if os.path.exists(self.path + suffix):
                            os.remove(self.path + suffix)
                except OSError as e:
                    # Fichier verrouillé (antivirus, autre processus...) : on se contente de la vider.
                    print(f"[Records] Suppression de la base impossible ({e}) : base vidée à la place")
                    self._connect()
                    self.clear()
                    return
            self._connect()
            
    def _init_schema(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS records (
                id TEXT PRIMARY KEY, entity TEXT NOT NULL, parent_id TEXT, seq INTEGER, display_id TEXT,
                data TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS ux_records_display ON records(entity, display_id) WHERE display_id IS NOT NULL;
            CREATE INDEX IF NOT EXISTS ix_records_entity ON records(entity, deleted_at);
            CREATE INDEX IF NOT EXISTS ix_records_parent ON records(parent_id);
            CREATE TABLE IF NOT EXISTS counters (entity TEXT NOT NULL, scope TEXT NOT NULL, value INTEGER NOT NULL,
                PRIMARY KEY (entity, scope));
            CREATE TABLE IF NOT EXISTS purged (id TEXT PRIMARY KEY, entity TEXT NOT NULL, purged_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sync_processed (name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS sync_meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS display_aliases (entity TEXT NOT NULL, alias TEXT NOT NULL, record_id TEXT NOT NULL,
                PRIMARY KEY (entity, alias));
        """)

    def close(self):
        self._conn.close()

    @contextmanager
    def transaction(self):
        with self._lock:
            if self._depth == 0:
                self._conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self._conn.execute("ROLLBACK")
                    self._pending.clear()
                raise
            else:
                self._depth -= 1
                if self._depth == 0:
                    self._conn.execute("COMMIT")
                    pending, self._pending = self._pending, []
                    failure = None
                    if self.batch_listener and len(pending) > 1:
                        try:
                            self.batch_listener(pending)
                        except TeamTaskError as e:
                            failure = e
                        pending = []
                    for event in pending:               # un échec n'empêche pas de publier les suivants
                        try:
                            self._emit(event)
                        except TeamTaskError as e:
                            failure = failure or e
                    if failure:
                        raise failure

    def _emit(self, event):
        if self._applying_remote:
            return                           # un changement venu des autres postes n'est jamais ré-émis
        if self._depth > 0:
            self._pending.append(event)
            return
        if self.listener:
            try:
                self.listener(event)
            except TeamTaskError:
                raise                        # ex. SyncWriteError : l'utilisateur doit le savoir
            except Exception as e:           # tout autre échec d'abonné ne casse jamais une écriture
                print(f"[RecordStore] listener error: {e}")

    def count_all(self):
        """Nombre total d'enregistrements, corbeille comprise."""
        return self._conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]

    def context(self, schema, language="en"):
        return Context(schema, people=_People(self, schema), language=language)

    @staticmethod
    def _stamp(now):
        # microsecondes : la fusion « le plus récent gagne » ne doit pas confondre deux modifications rapprochées
        return (now or datetime.now(timezone.utc)).isoformat(timespec="microseconds")

    @staticmethod
    def _row(row):
        if row is None:
            return None
        record = dict(row)
        record["data"] = json.loads(record["data"])
        return record

    # ---------- lecture ----------
    def get(self, record_id, include_deleted=True):
        with self._lock:
            row = self._conn.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()
        record = self._row(row)
        if record and record["deleted_at"] and not include_deleted:
            return None
        return record

    def find_by_display_id(self, entity, display_id):
        """Retrouve un enregistrement par son identifiant affiché ACTUEL ou un ancien (alias)."""
        with self._lock:
            row = self._conn.execute("SELECT * FROM records WHERE entity = ? AND display_id = ?",
                                     (entity, display_id)).fetchone()
            if row is None:
                alias = self._conn.execute("SELECT record_id FROM display_aliases WHERE entity = ? AND alias = ?",
                                           (entity, display_id)).fetchone()
                row = self._conn.execute("SELECT * FROM records WHERE id = ?", (alias["record_id"],)).fetchone() \
                    if alias else None
        return self._row(row)

    def list(self, schema, entity, filters=None, search=None, sort=None, parent_id=None,
             include_deleted=False, only_deleted=False, limit=None, offset=0, language="en"):
        es = schema.entity(entity)
        ctx = self.context(schema, language)
        where, params = ["entity = ?"], [entity]
        if only_deleted:
            where.append("deleted_at IS NOT NULL")
        elif not include_deleted:
            where.append("deleted_at IS NULL")
        if parent_id is not None:
            where.append("parent_id = ?")
            params.append(parent_id)
        for compiled in (query.compile_filters(ctx, es, filters), query.compile_search(ctx, es, search)):
            where += compiled[0]
            params += compiled[1]
        order, order_params = query.compile_sort(ctx, es, sort)
        sql = f"SELECT * FROM records WHERE {' AND '.join(where)} ORDER BY {order}"
        params += order_params
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params += [int(limit), int(offset)]
        with self._lock:
            return [self._row(r) for r in self._conn.execute(sql, params).fetchall()]

    def list_trash(self):
        """Éléments à la corbeille, SANS leurs enfants supprimés en même temps (ils reviennent avec leur parent)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.* FROM records c LEFT JOIN records p ON p.id = c.parent_id "
                "WHERE c.deleted_at IS NOT NULL AND (p.id IS NULL OR p.deleted_at IS NOT c.deleted_at) "
                "ORDER BY c.deleted_at DESC, c.id").fetchall()
        return [self._row(r) for r in rows]

    def count(self, schema, entity, filters=None, search=None, include_deleted=False):
        return len(self.list(schema, entity, filters, search, include_deleted=include_deleted))

    # ---------- écriture ----------
    def create(self, schema, entity, values, *, parent_id=None, record_id=None, now=None, language="en"):
        es = schema.entity(entity)
        ctx = self.context(schema, language)
        local_now = now or datetime.now()
        data = validate_values(ctx, es, values, "create", local_now)
        stamp = self._stamp(now)
        record_id = record_id or str(uuid.uuid4())
        with self.transaction():
            if parent_id is not None and self.get(parent_id, include_deleted=False) is None:
                raise BusinessRuleError("err.record.parentMissing")
            seq, display = self._allocate_id(ctx, es, data, local_now)
            try:
                self._conn.execute(
                    "INSERT INTO records (id, entity, parent_id, seq, display_id, data, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (record_id, entity, parent_id, seq, display, json.dumps(data, ensure_ascii=False), stamp, stamp))
            except sqlite3.IntegrityError as e:
                if "display_id" in str(e) or "ux_records_display" in str(e):
                    raise BusinessRuleError("err.displayId.conflict", display_id=display)
                raise
        record = self.get(record_id)
        self._emit({"op": "create", "record": record})
        return record

    def _allocate_id(self, ctx, es, data, now):
        if es.id.template is None:
            return None, None
        parts = did.parse_template(es.id.template, es)
        seq = self.counters.next(es.key, did.scope_key(es, data, now))
        return seq, did.render(es, ctx, parts, seq, data, now)

    def update(self, schema, record_id, changes, *, enforce_editable=True, now=None, language="en", parent_id=NO_CHANGE):
        with self.transaction():
            record = self.get(record_id)
            if record is None or record["deleted_at"]:
                raise RecordNotFound("err.record.notFound", id=record_id)
            es = schema.entity(record["entity"])
            ctx = self.context(schema, language)
            diff = validate_changes(ctx, es, record["data"], changes, enforce_editable)
            new_parent = record["parent_id"] if parent_id is NO_CHANGE else parent_id
            if new_parent != record["parent_id"] and new_parent is not None and self.get(new_parent, include_deleted=False) is None:
                raise BusinessRuleError("err.record.parentMissing")
            if not diff and new_parent == record["parent_id"]:
                return record
            data = dict(record["data"])
            for key, value in diff.items():
                if value is None:
                    data.pop(key, None)
                else:
                    data[key] = value
            display = record["display_id"]
            if es.id.recalculate_on_change and es.id.template and record["seq"] is not None:
                parts = did.parse_template(es.id.template, es)
                if any(kind == "field" and arg in diff for kind, arg in parts):
                    display = did.render(es, ctx, parts, record["seq"], data, datetime.fromisoformat(record["created_at"]))
                    if display != record["display_id"]:
                        self._add_alias(record["entity"], record["display_id"], record_id)
            try:
                self._conn.execute("UPDATE records SET data = ?, display_id = ?, parent_id = ?, updated_at = ? WHERE id = ?",
                                   (json.dumps(data, ensure_ascii=False), display, new_parent, self._stamp(now), record_id))
            except sqlite3.IntegrityError:
                raise BusinessRuleError("err.displayId.conflict", display_id=display)
        updated = self.get(record_id)
        event = {"op": "update", "id": record_id, "entity": record["entity"], "changes": diff, "record": updated}
        if new_parent != record["parent_id"]:
            event["parent_id"] = new_parent
        self._emit(event)
        return updated

    def _add_alias(self, entity, alias, record_id):
        if alias:
            self._conn.execute("INSERT OR REPLACE INTO display_aliases(entity, alias, record_id) VALUES (?, ?, ?)",
                               (entity, alias, record_id))

    def soft_delete(self, record_id, now=None):
        """Corbeille : l'enregistrement et ses enfants (ex. activités d'une tâche) sont masqués, pas détruits."""
        stamp = self._stamp(now)
        with self.transaction():
            record = self.get(record_id)
            if record is None:
                raise RecordNotFound("err.record.notFound", id=record_id)
            self._conn.execute("UPDATE records SET deleted_at = ?, updated_at = ? WHERE deleted_at IS NULL AND (id = ? OR parent_id = ?)",
                               (stamp, stamp, record_id, record_id))
        self._emit({"op": "delete", "id": record_id, "entity": record["entity"], "deleted_at": stamp, "updated_at": stamp})

    def restore(self, record_id):
        with self.transaction():
            record = self.get(record_id)
            if record is None or not record["deleted_at"]:
                raise RecordNotFound("err.record.notFound", id=record_id)
            stamp = self._stamp(None)
            self._conn.execute("UPDATE records SET deleted_at = NULL, updated_at = ? WHERE deleted_at = ? AND (id = ? OR parent_id = ?)",
                               (stamp, record["deleted_at"], record_id, record_id))
        self._emit({"op": "restore", "id": record_id, "entity": record["entity"], "updated_at": stamp})

    def purge(self, record_id):
        """Destruction définitive (administrateur) : l'enregistrement et ses enfants."""
        with self.transaction():
            record = self.get(record_id)
            if record is None:
                raise RecordNotFound("err.record.notFound", id=record_id)
            doomed = self._conn.execute("SELECT id, entity FROM records WHERE id = ? OR parent_id = ?",
                                        (record_id, record_id)).fetchall()
            self._conn.executemany("INSERT OR REPLACE INTO purged (id, entity, purged_at) VALUES (?, ?, ?)",
                                   [(r["id"], r["entity"], self._stamp(None)) for r in doomed])
            self._conn.execute("DELETE FROM records WHERE id = ? OR parent_id = ?", (record_id, record_id))
        self._emit({"op": "purge", "id": record_id, "entity": record["entity"]})

    # ---------- usages et migrations de données (utilisés par l'éditeur de schéma) ----------
    def count_field_values(self, entity, key):
        with self._lock:
            return self._conn.execute(
                "SELECT COUNT(*) FROM records WHERE entity = ? AND json_extract(data, ?) IS NOT NULL",
                (entity, "$." + key)).fetchone()[0]

    def count_option_usage(self, schema, optionset_id, option_id):
        total = 0
        with self._lock:
            for entity, field in schema.fields_using_optionset(optionset_id):
                if get_type(field.type).is_list(field):
                    sql = ("SELECT COUNT(*) FROM records WHERE entity = ? AND EXISTS "
                           "(SELECT 1 FROM json_each(data, ?) WHERE value = ?)")
                    args = (entity, "$." + field.key, option_id)
                else:
                    sql = "SELECT COUNT(*) FROM records WHERE entity = ? AND json_extract(data, ?) = ?"
                    args = (entity, "$." + field.key, option_id)
                total += self._conn.execute(sql, args).fetchone()[0]
        return total

    def export_field_values(self, entity, key):
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, json_extract(data, ?) AS v FROM records WHERE entity = ? AND json_extract(data, ?) IS NOT NULL",
                ("$." + key, entity, "$." + key)).fetchall()
        return {r["id"]: json.loads(r["v"]) if isinstance(r["v"], str) and r["v"][:1] in "[{" else r["v"] for r in rows}

    def map_field(self, entity, key, fn, now=None):
        """
        Transforme la valeur de `key` de tous les enregistrements de `entity` — TOUT OU RIEN (une seule
        transaction). `fn(valeur, record)` retourne la nouvelle valeur ou REMOVE ; une FieldValueError
        annule l'opération entière. Retourne le nombre d'enregistrements modifiés.
        """
        events, failures = [], []
        stamp = self._stamp(now)
        with self.transaction():
            rows = self._conn.execute("SELECT * FROM records WHERE entity = ? AND json_extract(data, ?) IS NOT NULL",
                                      (entity, "$." + key)).fetchall()
            for row in rows:
                record = self._row(row)
                try:
                    new = fn(record["data"][key], record)
                except FieldValueError:
                    failures.append(record)
                    continue
                data = dict(record["data"])
                if new is REMOVE or new is None:
                    data.pop(key, None)
                else:
                    data[key] = new
                if data == record["data"]:
                    continue
                self._conn.execute("UPDATE records SET data = ?, updated_at = ? WHERE id = ?",
                                   (json.dumps(data, ensure_ascii=False), stamp, record["id"]))
                events.append({"op": "update", "id": record["id"], "entity": entity,
                               "changes": {key: None if new is REMOVE or new is None else new}})
            if failures:
                raise SchemaError("err.schema.typeChangeData", count=len(failures),
                                  example=failures[0]["display_id"] or failures[0]["id"])
        for event in events:
            self._emit(event)
        return len(events)

    def regenerate_display_ids(self, schema, entity, now=None):
        """Recalcule TOUS les identifiants affichés d'une entité avec le gabarit courant (action admin).
        Les anciens identifiants restent retrouvables (alias). Tout ou rien."""
        es = schema.entity(entity)
        if es.id.template is None:
            return 0
        ctx = self.context(schema)
        parts = did.parse_template(es.id.template, es)
        changed = []
        with self.transaction():
            rows = self._conn.execute("SELECT * FROM records WHERE entity = ? AND seq IS NOT NULL ORDER BY created_at, id",
                                      (entity,)).fetchall()
            self._conn.execute("UPDATE records SET display_id = NULL WHERE entity = ?", (entity,))
            for row in rows:
                record = self._row(row)
                new = did.render(es, ctx, parts, record["seq"], record["data"], datetime.fromisoformat(record["created_at"]))
                try:
                    self._conn.execute("UPDATE records SET display_id = ? WHERE id = ?", (new, record["id"]))
                except sqlite3.IntegrityError:
                    raise BusinessRuleError("err.displayId.conflict", display_id=new)
                if new != row["display_id"]:
                    self._add_alias(entity, row["display_id"], record["id"])
                    changed.append((record["id"], new))
        for record_id, new in changed:
            self._emit({"op": "update", "id": record_id, "entity": entity, "changes": {}, "display_id": new})
        return len(changed)

    # ---------- synchronisation : changements venus des autres postes ----------
    def _sanitize_remote(self, schema, entity, data, ctx):
        """
        Les données du dossier partagé sont NON fiables : clés inconnues ignorées, valeurs de la
        bonne forme exigées (une option désactivée ou un champ archivé depuis reste acceptable : on
        ne rejette jamais l'historique). Lève ValidationError -> le fichier part en quarantaine.
        """
        es = schema.entity(entity)
        clean, errors = {}, []
        for key, value in (data or {}).items():
            field = es.field(key, include_archived=True)
            if field is None:
                print(f"[Sync] Champ inconnu ignoré : {entity}.{key}")
                continue
            if value is None:
                continue
            try:
                clean[key] = self._lenient(field, value, ctx)
            except FieldValueError as e:
                errors.append({"field": key, "code": e.code, "params": {"field": key, **e.params}})
        if errors:
            raise ValidationError(errors)
        return clean

    @staticmethod
    def _lenient(field, value, ctx):
        ftype = get_type(field.type)
        if field.type in ("select", "multiselect"):
            optionset = ctx.schema.optionset(field.optionset)
            values = value if isinstance(value, list) else [value]
            if field.type == "select" and isinstance(value, list):
                raise FieldValueError("err.field.invalid", detail="single value expected")
            if any(not isinstance(v, str) or optionset.get(v) is None for v in values):
                raise FieldValueError("err.field.unknownOption")
            return value
        if field.type == "person":
            values = value if isinstance(value, list) else [value]
            if any(not isinstance(v, str) or not v for v in values):
                raise FieldValueError("err.field.unknownPerson")
            return value
        return ftype.validate(value, field, ctx)

    def apply_remote(self, schema, event, language="en"):
        """Applique un événement publié par un autre poste (idempotent, sans ré-émission)."""
        op = event.get("op")
        if op == "batch":
            events = event.get("events")
            if not isinstance(events, list) or any(not isinstance(e, dict) or e.get("op") == "batch" for e in events):
                raise BusinessRuleError("err.sync.unknownOp", op="batch")
            with self.transaction():
                for sub in events:
                    self.apply_remote(schema, sub, language)
            return
        if op not in ("create", "update", "delete", "restore", "purge"):
            raise BusinessRuleError("err.sync.unknownOp", op=str(op))
        ctx = self.context(schema, language)
        self._applying_remote = True
        try:
            with self.transaction():
                if op == "create":
                    self._remote_create(schema, ctx, event["record"])
                elif op == "update":
                    self._remote_update(schema, ctx, event)
                elif op == "delete":
                    stamp = event.get("deleted_at") or self._stamp(None)
                    self._conn.execute("UPDATE records SET deleted_at = ?, updated_at = ? WHERE deleted_at IS NULL AND (id = ? OR parent_id = ?)",
                                       (stamp, event.get("updated_at") or stamp, event["id"], event["id"]))
                elif op == "restore":
                    row = self.get(event["id"])
                    if row and row["deleted_at"]:
                        self._conn.execute("UPDATE records SET deleted_at = NULL, updated_at = ? WHERE deleted_at = ? AND (id = ? OR parent_id = ?)",
                                           (event.get("updated_at") or self._stamp(None), row["deleted_at"], event["id"], event["id"]))
                else:
                    self._remote_purge(event["id"])
        finally:
            self._applying_remote = False

    def _remote_create(self, schema, ctx, record):
        entity = record["entity"]
        schema.entity(entity)
        if self._conn.execute("SELECT 1 FROM purged WHERE id = ?", (record["id"],)).fetchone():
            return                                      # déjà purgé ici : on ne le ressuscite pas
        if self.get(record["id"]) is not None:
            return                                      # déjà connu : événement rejoué
        data = self._sanitize_remote(schema, entity, record.get("data"), ctx)
        try:
            self._conn.execute(
                "INSERT INTO records (id, entity, parent_id, seq, display_id, data, created_at, updated_at, deleted_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (record["id"], entity, record.get("parent_id"), record.get("seq"), record.get("display_id"),
                 json.dumps(data, ensure_ascii=False), record["created_at"], record.get("updated_at") or record["created_at"],
                 record.get("deleted_at")))
        except sqlite3.IntegrityError:
            raise BusinessRuleError("err.displayId.conflict", display_id=record.get("display_id"))

    def _remote_update(self, schema, ctx, event):
        record = self.get(event["id"])
        if record is None:
            print(f"[Sync] Mise à jour d'un enregistrement inconnu ignorée : {event['id']}")
            return
        changes = event.get("changes") or {}
        cleaned = self._sanitize_remote(schema, record["entity"], {k: v for k, v in changes.items() if v is not None}, ctx)
        data = dict(record["data"])
        for key in changes:
            if changes[key] is None:
                data.pop(key, None)
            elif key in cleaned:
                data[key] = cleaned[key]
        display = event.get("display_id") or record["display_id"]
        if display != record["display_id"]:
            self._add_alias(record["entity"], record["display_id"], record["id"])
        parent = event["parent_id"] if "parent_id" in event else record["parent_id"]
        try:
            self._conn.execute("UPDATE records SET data = ?, display_id = ?, parent_id = ?, updated_at = ? WHERE id = ?",
                               (json.dumps(data, ensure_ascii=False), display, parent,
                                (event.get("record") or {}).get("updated_at") or event.get("updated_at") or self._stamp(None),
                                record["id"]))
        except sqlite3.IntegrityError:
            raise BusinessRuleError("err.displayId.conflict", display_id=display)

    def _remote_purge(self, record_id):
        doomed = self._conn.execute("SELECT id, entity FROM records WHERE id = ? OR parent_id = ?",
                                    (record_id, record_id)).fetchall()
        self._conn.executemany("INSERT OR REPLACE INTO purged (id, entity, purged_at) VALUES (?, ?, ?)",
                               [(r["id"], r["entity"], self._stamp(None)) for r in doomed])
        self._conn.execute("INSERT OR REPLACE INTO purged (id, entity, purged_at) VALUES (?, '', ?)",
                           (record_id, self._stamp(None)))
        self._conn.execute("DELETE FROM records WHERE id = ? OR parent_id = ?", (record_id, record_id))

    # ---------- instantanés (compaction) ----------
    def export_state(self):
        """Tout l'état (corbeille comprise) + les enregistrements purgés (tombstones)."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM records ORDER BY created_at, id").fetchall()
            purged = [r["id"] for r in self._conn.execute("SELECT id FROM purged").fetchall()]
        return {"records": [self._row(r) for r in rows], "purged": purged}

    def merge_state(self, schema, state, language="en"):
        """Fusionne un instantané : les enregistrements inconnus sont ajoutés, les plus récents
        (updated_at) remplacent les locaux, les purgés sont supprimés. Idempotent."""
        ctx = self.context(schema, language)
        self._applying_remote = True
        try:
            with self.transaction():
                for record_id in state.get("purged", []):
                    self._remote_purge(record_id)
                for record in state.get("records", []):
                    local = self.get(record["id"])
                    if self._conn.execute("SELECT 1 FROM purged WHERE id = ?", (record["id"],)).fetchone():
                        continue
                    if local is None:
                        self._remote_create(schema, ctx, record)
                    elif (record.get("updated_at") or "") > local["updated_at"]:
                        data = self._sanitize_remote(schema, record["entity"], record.get("data"), ctx)
                        self._conn.execute(
                            "UPDATE records SET data = ?, display_id = ?, parent_id = ?, updated_at = ?, deleted_at = ? WHERE id = ?",
                            (json.dumps(data, ensure_ascii=False), record.get("display_id"), record.get("parent_id"),
                             record["updated_at"], record.get("deleted_at"), record["id"]))
                    elif record.get("deleted_at") and not local["deleted_at"] and record["updated_at"] == local["updated_at"]:
                        self._conn.execute("UPDATE records SET deleted_at = ? WHERE id = ?", (record["deleted_at"], record["id"]))
        finally:
            self._applying_remote = False

    def all_ids(self):
        with self._lock:
            rows = self._conn.execute("SELECT id, entity FROM records").fetchall()
        result = {}
        for r in rows:
            result.setdefault(r["entity"], set()).add(r["id"])
        return result

    def clear(self):
        """Vide le cache local (changement de dossier de synchronisation)."""
        with self.transaction():
            for table in ("records", "counters", "display_aliases", "purged", "sync_processed", "sync_meta"):
                self._conn.execute(f"DELETE FROM {table}")

    # ---------- état de synchronisation local (fichiers déjà appliqués) ----------
    def processed_names(self):
        with self._lock:
            return {r[0] for r in self._conn.execute("SELECT name FROM sync_processed").fetchall()}

    def mark_processed(self, names):
        with self._lock:
            self._conn.executemany("INSERT OR IGNORE INTO sync_processed (name) VALUES (?)", [(n,) for n in names])

    def unmark_processed(self, names):
        with self._lock:
            self._conn.executemany("DELETE FROM sync_processed WHERE name = ?", [(n,) for n in names])

    def meta_get(self, key, default=None):
        with self._lock:
            row = self._conn.execute("SELECT value FROM sync_meta WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def meta_set(self, key, value):
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO sync_meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))
