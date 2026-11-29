# Schema engine

The engine lets an administrator define **what a task (or any record) is made of** without touching the code:
fields, dropdown lists, display identifiers. It lives in `teamtask/schema/` and is independent of the user
interface.

## Records

Everything is a **record**: tasks, activities, people, absences (and any entity you add to the schema).
Core columns are the same for all: `id` (UUID, never changes), `entity`, `parent_id`, `seq`, `display_id`,
`created_at`, `updated_at`, `deleted_at` (trash). The field values live in one JSON column, **keyed by the
field's `key`** — so renaming a label or archiving a field never touches the data.

## Field definitions

```json
{ "key": "status", "label": {"en": "Status", "fr": "Statut"}, "type": "select",
  "required": true, "default": "todo", "optionset": "status",
  "visibility": {"list": true, "create": true, "detail": true}, "editable": true,
  "filterable": true, "searchable": true, "sortable": true,
  "role": "status", "archived": false, "order": 20, "params": {} }
```

| Property | Meaning |
|---|---|
| `key` | Immutable storage key (`^[a-z][a-z0-9_]{0,39}$`). Never shown. |
| `label` | Free text, or one text per language. Change it any time. |
| `type` | One of the registered types (below). |
| `required` | Enforced when a record is **created** and when the value is cleared; never invalidates existing records. |
| `default` | A value, or `"@today"` / `"@now"` for date types. For lists: an option **id**. |
| `visibility` / `editable` | Where the field appears (list, create form, detail) / whether users can change it. |
| `filterable` / `searchable` / `sortable` | Generates the filter widget, full-text search and sorting automatically. |
| `role` | Semantic link to a module: `title`, `status`, `resource`, `start`, `end`, `load`, `active` (one active field per role). |
| `archived` | Hidden but data kept. |

### Built-in types

`short_text`, `long_text`, `integer`, `decimal`, `date`, `datetime`, `checkbox`, `select`, `multiselect`,
`person` (reference to a person record, single or multiple). 

**Adding a type = adding one file** in `teamtask/schema/types/`: a class decorated with `@register_type`
that implements `validate` (plus optional filter/sort/search/display hooks). It is discovered automatically and
immediately usable in schemas, validation, filters and sorting. See `tests/engine/test_fieldtypes_and_validation.py`
(`test_adding_a_new_field_type_needs_only_a_class`).

## Dropdown lists (option sets)

A list is a set of options `{id, label, active, semantic, attrs}`. Records store the **option id**, never the label:

- **rename** an option → only the label changes, data untouched;
- **deactivate** → can no longer be chosen, existing values stay displayed;
- **merge** A into B → every value of A is moved to B atomically, A disappears;
- **remove** → only when unused;
- `semantic: "initial" | "final"` replaces hard-coded status names ("done" = a `final` option);
- `attrs` carry free attributes (colour, standard load, a short `code` usable in identifiers).

Every `select` / `multiselect` / `person` field is **automatically a filter** (and searchable by label) — no code needed.

## Display identifiers

The technical id (UUID) is what relations use. The **displayed** id comes from a template, computed once at creation
and then frozen: `TASK-{seq:5}`, `{year}-{seq:4}`, `{field:category}-{seq:3}`.
Tokens: `{seq}` / `{seq:N}`, `{year}`, `{yy}`, `{field:key}` (a required single-valued field). Counter scope:
`global`, `year`, or `field:<key>` (one counter per value). Changing the template affects only new records; an
explicit admin action regenerates all ids and keeps the old ones searchable (aliases). Shared counters use atomic claim
files in the sync folder (`teamtask/sync/counters.py`): unique across workstations, no 9999 limit.

## Changing the schema without losing data

Use `SchemaEditor` (works on a copy, validates every step, reports the **impact**) then `SchemaStore.commit()`:

1. **Optimistic lock** — refused if someone else saved since you loaded (`revision`); reload and retry.
2. **History** — every previous revision is kept in `config/history/`; `restore()` rolls back (data not touched).
3. **Archive, don't delete** — purging a field's values requires archiving first and exports them to JSON before removal.
4. **Type changes** follow a compatibility matrix (e.g. text→long text, integer→decimal, date→datetime, select→multiselect);
   anything else is refused. A conversion applies to **all** values or **none**, and is dry-run before the commit.
5. **Atomic commit** — data migrations and the schema file succeed or fail together; change events are only published
   after the commit.
6. **Format version** — an application older than the shared data format refuses to write.

## Security

No SQL is built from data: field keys are validated against the schema, values and paths are bound parameters,
`LIKE` wildcards in user text are escaped. See `tests/engine/test_queries.py` (injection attempts).
