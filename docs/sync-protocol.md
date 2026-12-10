# Synchronisation protocol (no server)

TeamTask needs no server: workstations share a folder (network share, synced drive…). The folder is the
**source of truth**; each workstation keeps a rebuildable SQLite cache.

```
<sync folder>/
  config/schema.json            shared schema (fields, lists, id templates) — revisioned, see schema-engine.md
  config/history/               every previous schema revision + exports of purged fields
  v2/events/<time>_<post>_<n>.json   one small file per change
  v2/snapshot.json              compaction snapshot (full state)
  v2/quarantine/                files that were refused (never deleted)
  v2/claims/<entity>/<scope>/   shared counters (one atomic file per number)
```

## Events

Every change made on a workstation becomes one JSON file, written atomically (temporary file + rename):
`create` (full record), `update` (changed fields only, `null` = cleared), `delete` / `restore` (trash),
`purge`, and `batch` (the changes of one operation — a CSV import, a bulk action — grouped in a single file
`{"op": "batch", "events": [...]}`, applied atomically; batches never nest). Names start with the UTC timestamp, so files are applied **in time order** (not by file prefix).
A workstation never re-applies its own files.

## Receiving

Each poll, a workstation applies the files it has not seen. **Folder content is untrusted data**:

- unknown fields are ignored, values must have the right shape (an option that was deactivated or a field that
  was archived since is still accepted — history is never rejected);
- a file that cannot be read or is refused moves to `quarantine/` with a `.reason.txt` and **never blocks** the
  following files (a very recent unreadable file is retried first: it may still be copying);
- if the shared schema changed, it is reloaded and the event retried once before quarantining.

## Compaction

When there are too many files, one workstation (under `compaction.lock`, stale after 5 minutes) first checks it
has applied **all** of them, writes `snapshot.json` (whole state, trash and purge tombstones included, plus the list
of files it covers), then deletes the covered files. Other workstations merge the snapshot (idempotent: unknown
records added, newer records win by `updated_at`, purged records removed) and mark the covered files as applied.
So a workstation that was offline catches up even though the files are gone, and an old file that is still present
can never overwrite a newer value from the snapshot.

## Counters (display identifiers)

A number = one file created with `O_EXCL` in `v2/claims/<entity>/<scope>/`. Two workstations can never get the same
number; no 9999 limit; the folder is only listed on first use.

## Consistency check

`check_sync_integrity` rebuilds the folder state (snapshot + files) in a temporary database and compares record ids
with the local cache: records only in the folder / only in the cache are reported.

The check runs at startup and every 5 minutes. When a discrepancy is found, a toast shows how many records differ and
offers a reset button. After confirmation, `reset_local_cache` deletes the local database file, recreates it empty,
reloads the shared schema and replays the folder (snapshot + files), then runs the check again. This is the same as
closing TeamTask, deleting the local database and starting again. The shared folder is never modified, so changes
that exist only in the local cache are lost.

## Changing the sync folder

A folder is its own data set: the local cache is cleared and replayed from the new folder.

## Limits (by design, no server)

- Ordering relies on workstation clocks (UTC timestamps, strictly increasing per workstation). Concurrent edits to
  the **same field** resolve to the later event; edits to different fields merge.
- Real access control is the permission set of the shared folder. `TEAMTASK_ADMIN` is a convenience only.
