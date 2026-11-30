# omni.flux.database.core

Shared SQLite lifecycle, sessions, migrations, and change events for domain extensions.

## Responsibilities

- Manage one shared database per canonical file path through owner acquisitions and releases.
- Serialize writes, allow concurrent reads, and enforce SQLite foreign keys.
- Apply domain migrations before opening a database, through one shared Alembic environment (`data/alembic/env.py` and `script.py.mako`).
- Generate Alembic revisions from model changes during development (`generate_revision()`).
- Notify subscribers after committed writes and group repository writes into atomic batches.

## Non-Responsibilities

- Domain extensions own SQLAlchemy models, `MetaData`, and revision files. They ship no Alembic configuration or environment.
- Domain repositories implement queries and mutations.
- This extension creates no UI and has no `omni.ui` dependency.

## Architecture

- `Database` owns separate async read and write engines with WAL journaling.
  One write connection serializes writers. Explicit `BEGIN IMMEDIATE` takes the write lock at transaction start.
  `read()` and `write()` yield an `AsyncSession`. A read session closes on exit, and the objects it loaded stay usable.
  Writes commit on success and roll back on failure.
- `subscribe_changed()` runs a no-argument callback once after each write with a root commit, also for ORM statements
  and for a write that changed no row. A rollback, also an explicit `session.rollback()` without a later commit, emits
  no notification. Subscribers refresh, so an extra notification is harmless.
  Subscriber errors are logged and do not affect committed data or other subscribers.
  `Event(copy=True)` permits unsubscribe during delivery. A subscriber removed during delivery still receives that notification, but not later notifications.
- `MigrationSpec` supplies domain metadata and `versions_path`, the domain directory of revision files.
  By default, opening an incompatible file raises an error.
  A file is incompatible if it has tables without `alembic_version`, or its stored revision is unknown to the revision files.
  `reset_incompatible=True` migrates a temporary replacement before it replaces an incompatible file. Use it only for disposable, application-owned data.
  Inspection failures, invalid migration scripts, or replacement migration failures preserve the original file and rows.
- `MigrationManager` runs Alembic with a programmatic `Config` and no ini file.
  `script_location` is the shared environment, and `version_locations` is the domain `versions_path` (`path_separator = os`).
  `auto_upgrade()` upgrades to `head` and raises if the versions directory has no revisions.
  Models that differ from the schema at `head` produce a warning.
  Each revision runs in one SQLite transaction, so a failed revision leaves the previous schema.
  Its context manager serializes the complete inspection and migration operation with one process-wide `threading.RLock`.
- `generate_revision(spec, message)` is a development command. It upgrades a temporary database to `head`, then
  autogenerates a revision for the model changes that remain. It writes no file when there are no changes.
  Run it from the Script Editor of a development build: the build links `data` to the source tree, so the file goes
  to the repository. Review each file: autogenerate cannot detect renames or data changes.
- `DatabaseRepository(path, spec)` is the domain base class and the public way to open a database. It resolves `path`
  at construction. `open()` migrates and acquires the shared database, and `close()` releases it.
  `async with repository:` does both, and closes on each exit. One `open()` or `close()` runs at a time for each
  instance. `open()` and `close()` raise on a batch copy. `subscribe_changed()` forwards to the open database.
  Domain methods use managed sessions unless a batch supplies one.
- `DatabaseRepository.batch()` yields a shallow copy with one write session for all domain calls.
  The calls commit together on success or roll back together on failure.
  The copy releases its session on exit. Later calls use managed sessions and can start another batch.
  Do not open or close the repository inside its batch: the last close waits for the batch, so it cannot finish.
- The internal registry (`extension.py`) shares one `Database` per canonical path between repositories.
  A long-lived owner and short-lived job handlers can open the same file at once. They share one write connection,
  and the owner's change subscription receives their writes. Migrations run outside the event loop.
  The last close starts final cleanup, which rejects new sessions, waits for active sessions, and disposes both engines.
  Cancelled opens or closes do not cancel shared work. Acquisitions wait while final cleanup runs.

