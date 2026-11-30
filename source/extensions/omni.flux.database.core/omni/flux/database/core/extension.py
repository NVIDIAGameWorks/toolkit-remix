"""
* SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
* SPDX-License-Identifier: Apache-2.0
*
* Licensed under the Apache License, Version 2.0 (the "License");
* you may not use this file except in compliance with the License.
* You may obtain a copy of the License at
*
* https://www.apache.org/licenses/LICENSE-2.0
*
* Unless required by applicable law or agreed to in writing, software
* distributed under the License is distributed on an "AS IS" BASIS,
* WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
* See the License for the specific language governing permissions and
* limitations under the License.
"""

__all__ = ("close_database", "get_database")

import asyncio
import contextlib
import dataclasses
import pathlib
import sqlite3
import tempfile

import carb

from .database import _DATABASE_TIMEOUT_SECONDS, Database
from .migration_spec import MigrationSpec
from .migrations import MigrationManager


@dataclasses.dataclass(slots=True)
class _CacheEntry:
    """A database open, its migration specification, reference count, and owned final cleanup."""

    task: "asyncio.Task[Database]"
    migration: MigrationSpec
    references: int = 0
    cleanup_task: "asyncio.Task[None] | None" = None


_cache: dict[pathlib.Path, _CacheEntry] = {}


async def _open_database_task(path: pathlib.Path, migration: MigrationSpec) -> Database:
    """Run migrations off the event loop, then construct the ``Database`` handle.

    An incompatible file is replaced only after its replacement migrations succeed when reset is permitted.

    Args:
        path: Absolute resolved SQLite database file path.
        migration: Migration specification for this database.

    Returns:
        The open ``Database`` handle.

    Raises:
        RuntimeError: The file is incompatible and ``migration.reset_incompatible`` is not set, or a migration failed.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    def _migration_manager(database_path: pathlib.Path) -> MigrationManager:
        """Create a migration manager for one file and the supplied domain scripts.

        Args:
            database_path: SQLite file to inspect or migrate.
        """
        database_url = f"sqlite:///{database_path.as_posix()}"
        return MigrationManager(database_url, migration.versions_path, metadata=migration.metadata)

    def _migrate() -> None:
        """Apply migrations or replace an incompatible file after its replacement succeeds.

        Migration errors preserve the original incompatible file and its sidecars.

        Raises:
            RuntimeError: A migration fails, or the file is incompatible and reset is not permitted.
        """
        with contextlib.ExitStack() as cleanup:
            with _migration_manager(path) as manager:
                if not manager.is_incompatible():
                    manager.auto_upgrade()
                    return
                if not migration.reset_incompatible:
                    raise RuntimeError(f"The database is incompatible with its migrations: {path}")
                temporary_directory = cleanup.enter_context(tempfile.TemporaryDirectory(dir=path.parent))
                replacement_path = pathlib.Path(temporary_directory) / path.name
                with _migration_manager(replacement_path) as replacement_manager:
                    replacement_manager.auto_upgrade()
            # Both migration engines must release their file handles before replacement on Windows.
            carb.log_warn(f"[omni.flux.database.core] Recreating incompatible database: {path}")
            for suffix in ("-wal", "-shm"):
                pathlib.Path(f"{path}{suffix}").unlink(missing_ok=True)
            replacement_path.replace(path)

    def _enable_wal() -> None:
        """Persist WAL journaling before the engines open concurrent first connections.

        Two first connections that both switch a rollback-journal file to WAL can deadlock, and SQLite then fails one
        of them at once with ``database is locked``. After this switch, the per-connection pragma has no effect.
        """
        with contextlib.closing(sqlite3.connect(path, timeout=_DATABASE_TIMEOUT_SECONDS)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")

    await asyncio.to_thread(_migrate)
    await asyncio.to_thread(_enable_wal)
    return Database(path)


async def get_database(path: str | pathlib.Path, migration: MigrationSpec) -> Database:
    """Return a shared ``Database`` for the path and acquire one reference.

    Concurrent callers share one open task. New callers wait for final cleanup before a new open.
    Pair each successful call with one ``close_database()`` call.

    Args:
        path: SQLite database file path (resolved to absolute).
        migration: Migration specification for this database.

    Returns:
        The open ``Database`` handle.

    Raises:
        RuntimeError: An open database uses a different migration specification.
    """
    resolved = pathlib.Path(path).resolve()

    entry = _cache.get(resolved)
    while entry is not None and entry.cleanup_task is not None:
        await asyncio.shield(entry.cleanup_task)
        entry = _cache.get(resolved)
    if entry is None:
        entry = _CacheEntry(task=asyncio.ensure_future(_open_database_task(resolved, migration)), migration=migration)
        _cache[resolved] = entry
    elif entry.migration != migration:
        raise RuntimeError(f"An open database already exists for {resolved} with a different migration spec")
    entry.references += 1
    try:
        # The open is shared: a cancelled caller must not cancel it for the other owners.
        database = await asyncio.shield(entry.task)
    except asyncio.CancelledError:
        _release(resolved, entry)
        raise
    except Exception:
        if _cache.get(resolved) is entry:
            del _cache[resolved]
        raise
    return database


async def close_database(path: str | pathlib.Path) -> None:
    """Release one reference to the database on ``path``.

    The last release starts owned cleanup. Caller cancellation does not cancel cleanup.
    The entry remains in the registry until cleanup completes.

    Args:
        path: SQLite database file path (resolved to absolute).
    """
    resolved = pathlib.Path(path).resolve()
    entry = _cache.get(resolved)
    if entry is not None:
        cleanup_task = _release(resolved, entry)
        if cleanup_task is not None:
            await asyncio.shield(cleanup_task)


def _release(resolved: pathlib.Path, entry: _CacheEntry) -> "asyncio.Task[None] | None":
    """Release one reference and retain owned cleanup after the last release.

    Args:
        resolved: Canonical path of the registered entry.
        entry: The registry entry to release.

    Returns:
        The owned cleanup task when no references remain, or ``None`` while owners remain.
    """
    entry.references -= 1
    if entry.references == 0:
        entry.cleanup_task = asyncio.ensure_future(_dispose(resolved, entry))
    return entry.cleanup_task


async def _dispose(resolved: pathlib.Path, entry: _CacheEntry) -> None:
    """Wait for an entry's open, dispose its engines, and remove the entry.

    Args:
        resolved: Canonical path of the registered entry.
        entry: A registry entry whose cleanup started.
    """
    await asyncio.wait((entry.task,))
    if not entry.task.cancelled() and entry.task.exception() is None:
        await entry.task.result().destroy()
    if _cache.get(resolved) is entry:
        del _cache[resolved]
