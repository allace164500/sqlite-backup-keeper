# sqlite-backup-keeper

Copy a live SQLite database through the backup API, verify the copy with
`PRAGMA integrity_check`, then prune old files down to a retention count.
The source is opened read-only, so active writers are not blocked.

```
python -m src.sqlitebackup app.db --out backups/ --keep 5
```

Each run writes `backups/backup-<utc-stamp>.db` and refreshes
`backups/manifest.json` with the copies that remain.

```
python -m unittest discover -s tests
```
