# Local database backups

MANISHA Settings includes a user-triggered local SQLite backup action. It uses SQLite's online backup API so an open application database can be copied consistently, then runs `PRAGMA integrity_check` before publishing the backup.

- The live database is never modified.
- The destination must be in an existing folder and must not already exist.
- The verified temporary file is published without replacing an existing destination.
- Restore verifies the selected backup and writes a recovery copy to a new, non-existing path. It never overwrites the active database or an existing file. The app does not hot-swap its live database; use the recovery copy only after closing MANISHA and following a separate recovery procedure.
- Backups may contain private task, mission and memory data. Store them somewhere access-controlled.

- Settings can verify an existing SQLite backup in read-only mode; invalid or corrupt files are rejected.
- Diagnostics runs a read-only integrity check against the live task/mission/memory database.
- Verification does not restore data or alter the selected database.
\n- An incomplete voice-model folder is never automatically deleted or replaced; move it aside manually before retrying a download.\n