# Security policy

## Supported versions

Only the latest release receives security fixes.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private vulnerability reporting
(*Security → Report a vulnerability* on the repository page). Include the version, the steps to reproduce and the impact.
You can expect an acknowledgement within a few days; we will agree on a disclosure date with you once a fix is ready.

## Security model — what TeamTask does and does not protect

TeamTask has **no server**: workstations exchange JSON files through a shared folder.

- **Access control is the permission set of the shared folder.** Anyone who can write there can add, change or delete
  data, and can change the shared configuration. The administrator list and `TEAMTASK_ADMIN` are a *convenience* (they
  hide destructive actions); they are not a security boundary.
- **Files are untrusted input.** A change file that cannot be read, has an unknown shape or references a missing field is
  moved to `quarantine/` and never blocks the others. Field values are validated against the shared configuration
  before being stored.
- **No secret is stored by TeamTask**: there is no login, token or password. Do not put any in field values.
- The interface escapes everything it displays; SQL is always parameterised and field names are validated against the
  configuration. Reports of an injection, a path traversal or an escaping failure are very welcome.
- CSV imports store cell text as text (a cell beginning with `=` is not a formula in TeamTask). Beware that other tools
  may interpret such cells if you export and reopen them in a spreadsheet.
- Data is stored **unencrypted** in the local cache and in the shared folder. Use disk or folder encryption if your data
  requires it.
