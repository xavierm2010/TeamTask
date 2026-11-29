# Configuring TeamTask (administrator guide)

TeamTask adapts to your work without any code change: you define what a task is made of, which lists exist, how
identifiers look. Everything is done in **Settings → Open the configuration**.

## Who can configure?

- **At first, everyone.** While no administrator is defined, any user can open the configuration (an orange notice in
  **Configuration → Administrators** reminds you).
- **Restricting it**: in **Configuration → Administrators**, list the system user names allowed to configure (one per
  line; your own user name is shown there). From then on only those users can configure or delete permanently. You
  cannot save a list that leaves you out.
- **Recovery**: starting TeamTask with the environment variable `TEAMTASK_ADMIN=1` always grants administrator rights
  (for instance if the list contains a wrong name for everyone).
- This is a **convenience, not a security feature**: without a server, the real protection is the permission set of the
  shared folder.

## Safety net

- Every change shows its **impact** first when it touches existing data ("12 records use this option…"). You
  apply it or cancel.
- Nothing is lost by accident: removing a field **archives** it (values kept, restorable); removing a list value
  **deactivates** it (existing records keep it); deleting a record moves it to the **trash**.
- Every saved configuration is kept in the **History** tab; you can restore a previous revision.
- If two administrators work at the same time, the second save is refused with a clear message: reload and retry.

## Fields

Choose the entity (Task, Activity, Person, Absence), then:

| Action | Effect |
|---|---|
| **Add a field** | A permanent *key* (never shown), a label per language, a type, optionally a list, a default value. |
| **Edit** | Label, required, default, where it is shown (list / creation form / detail), editable, filterable, searchable, sortable, role. |
| **↑ ↓** | Display order. |
| **Archive / Restore** | Hide a field without losing its data. |
| **Delete data** | Only for archived fields; the values are exported to a JSON file in `config/history/` first. |
| **Change list** | For a single / multiple choice field, pick another list in the editor. Allowed only if **every value already entered exists in the new list** (same option identifiers), otherwise it is refused with the number of records concerned; nothing changes. A default value missing from the new list is cleared. |
| **Change type** | Allowed conversions only (text → long text, integer → decimal, date → date-time, single → multiple choice…), all values or none. |

Types: short text, long text, integer, decimal, date, date and time, checkbox, single choice, multiple choice, person.
Developers can add a type with one file (see `docs/schema-engine.md`).

**Roles** link a field to a feature: `title` (the record's name), `status`, `resource` (the person in charge, used by the
planning, absences and workload), `start` / `end` (dates of an activity or absence), `load`, `category` (colour and
standard load of an activity), `label`, `active`. If a role is not defined, the feature that needs it is simply
unavailable (for instance, without `start` / `end` on activities there is no planning).

## Lists

Every list value has a permanent identifier: **renaming** only changes the label. You can reorder, **deactivate**,
**merge** two values (all records move to the target) and delete a value only when nothing uses it.
A value can be the **initial** or **final** state (the "done" button and the "Active" filter use it), and carry a colour,
a standard load (%) and a short code.

**Every list or person field is automatically a filter** in the task list, and searchable by label: no extra work.

## Modules

**Configuration → Modules** controls the three optional features. Each can be switched off and its view renamed (leave
the title empty to get the default one back; one title per language).

| Module | Needs these roles | Parameters |
|---|---|---|
| **Planning** | activity: `start`, `end`; task: `title` | title |
| **Absences** | absence: `resource`, `start`, `end` | title; when off, activities are no longer blocked on absences |
| **Workload** | activity: `start` | **working days** (Monday–Sunday), **absence load per day** (empty = automatic: 100 % ÷ working days), **"high load" threshold** (default 70 %), **"full load" threshold** (default 100 %) |

If the fields carrying the required roles are missing (for instance after archiving "end" on activities), the module
is **unavailable** and its view disappears; the tab says which roles are missing. Switching a module off never deletes data.

## Templates

**Configuration → Templates** exports the structure of your configuration (lists, fields, identifiers, modules — never
data or administrators) to a JSON file, and imports a file or a built-in template (`simple-todo`, `bug-tracker`):
**Merge** adds what is missing and never changes what exists; **Replace** is only possible while the workspace holds no
data. See [templates-import-views.md](templates-import-views.md).

## Filters

The filter bar is built from the fields marked *filterable*; the widget follows the type:

| Field type | Filter |
|---|---|
| single / multiple choice, person | multi-select (plus "Active" for a list with a final state, "Unassigned" for people) |
| date, date and time, integer, decimal | from … to … range |
| checkbox | any / yes / no (a box that was never set counts as unchecked) |
| short text | "contains" (case-insensitive) |

Long text is covered by the search box. Too many filters make the bar noisy: untick *filterable* on the fields you do not need.

## Identifiers

The displayed identifier is built **once**, when the record is created, from a template, and never changes afterwards
(the technical identifier, invisible, is what links records together). Tokens: `{seq}` / `{seq:5}`, `{year}`, `{yy}`,
`{field:key}` (a required single-valued field).

| Template | Result |
|---|---|
| `TASK-{seq:5}` | TASK-00042 |
| `{year}-{seq:4}` | 2026-0007 |
| `{field:category}-{seq:3}` | BUG-012 (with a short code on the list values and a counter per category) |

Changing the template only affects new records. "Regenerate all identifiers" recomputes the existing ones (the old
identifiers stay searchable).

## People

The directory used by "person" fields. A deactivated person stays visible on existing records.

## Typical scenarios

- *Add a "Customer" list and a field to filter on it*: Lists → add list + values; Fields → Task → Add a field, type
  *single choice*, pick the list. The filter appears immediately.
- *Rename "High" to "Urgent"*: Lists → Priority → change the label → Save. No record changes.
- *Stop using a field*: Fields → Archive. Restore it later if needed.
