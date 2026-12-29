# Local database backups

MANISHA Settings includes a user-triggered local SQLite backup action. It uses SQLite's online backup API so an open application database can be copied consistently, then runs `PRAGMA integrity_check` before publishing the backup.

- The live database is never modified.
- The destination must be in an existing folder and must not already exist.
- The verified temporary file is published without replacing an existing destination.
- This feature creates backups only; automatic schedules, encryption, retention and restore are not implemented.
- Backups may contain private task, mission and memory data. Store them somewhere access-controlled.

- Settings can verify an existing SQLite backup in read-only mode; invalid or corrupt files are rejected.
- Diagnostics runs a read-only integrity check against the live task/mission/memory database.
- Verification does not restore data or alter the selected database.
