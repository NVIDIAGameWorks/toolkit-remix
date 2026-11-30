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

__all__ = ["TestDatabaseRegistryLifecycle"]

import asyncio
import contextlib
import dataclasses
import pathlib
import sqlite3
import tempfile

from omni.flux.database.core import extension
from omni.flux.database.core.extension import close_database, get_database
from omni.flux.database.core.migration_spec import MigrationSpec
from omni.flux.database.core.migrations import MigrationManager
from omni.flux.database.core.tests.e2e.migration_scaffold import scaffold_versions, write_revision
from omni.kit.test import AsyncTestCase
from sqlalchemy import Integer, MetaData, String, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Define the metadata for these tests."""


class Widget(Base):
    """Store a row that proves the database supports reads and writes."""

    __tablename__ = "widgets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String)


class TestDatabaseRegistryLifecycle(AsyncTestCase):
    """Exercise shared database ownership and real migration failures."""

    async def setUp(self):
        """Create a database path and a real domain versions directory."""
        self._temporary_directory = tempfile.TemporaryDirectory()
        self._root = pathlib.Path(self._temporary_directory.name)
        self._versions_path = scaffold_versions(self._root / "versions")
        self._database_path = (self._root / "registry.sqlite").resolve()
        self._spec = MigrationSpec(Base.metadata, self._versions_path)
        self._paths = [self._database_path]
        self._tasks = []

    async def tearDown(self):
        """Release pending acquisitions, all owners, and temporary files."""
        for task in self._tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        try:
            for path in self._paths:
                while path in extension._cache:
                    await close_database(path)
        finally:
            self._temporary_directory.cleanup()

    async def test_get_database_with_path_variants_shares_instance_until_last_close(self):
        """Keep the shared database usable until its last owner closes it."""
        # Acquire the same path in two forms and expect one shared database instance.
        sibling = self._root / "sibling"
        sibling.mkdir()
        first = await get_database(str(self._database_path), self._spec)
        second = await get_database(sibling / ".." / self._database_path.name, self._spec)
        self.assertIs(first, second)
        # Commit a row through the first owner so the second owner can read it.
        async with first.write() as session:
            session.add(Widget(id=1, name="shared"))
        # Release one owner and expect the shared database to remain usable.
        await close_database(self._database_path)
        async with second.read() as session:
            self.assertEqual((await session.execute(select(Widget.name))).scalar_one(), "shared")
        # Release the final owner and expect cache removal and rejection of new sessions.
        await close_database(self._database_path)
        self.assertNotIn(self._database_path, extension._cache)
        with self.assertRaisesRegex(RuntimeError, "closed"):
            async with second.read():
                pass
        # Rename the file and expect no open handle to prevent the operation.
        self._database_path.rename(self._root / "closed.sqlite")

    async def test_get_database_with_conflicting_spec_raises(self):
        """Reject another migration specification without closing the shared database."""
        # Acquire the database so its migration specification remains active.
        database = await get_database(self._database_path, self._spec)
        # Acquire the same path with different metadata and expect a specification conflict.
        with self.assertRaisesRegex(RuntimeError, "different migration spec"):
            await get_database(self._database_path, dataclasses.replace(self._spec, metadata=MetaData()))
        # Read through the original owner and expect the database to remain usable.
        async with database.read() as session:
            self.assertEqual((await session.execute(select(Widget))).scalars().all(), [])

    async def test_get_database_with_cancelled_caller_preserves_shared_open(self):
        """Let the other caller complete the real open after one caller cancels."""
        # The real migration context keeps the open pending without replacing the open operation.
        with MigrationManager(
            f"sqlite:///{self._database_path.as_posix()}", self._spec.versions_path, metadata=Base.metadata
        ):
            # Start both acquisitions so they share the same pending open.
            cancelled = await self._start_call(get_database(self._database_path, self._spec))
            waiting = await self._start_call(get_database(self._database_path, self._spec))
            # Cancel one caller and expect cancellation to affect only that caller.
            cancelled.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancelled
        # Release the migration context and expect the other caller to receive the open database.
        database = await waiting
        # Commit a row through the remaining owner and expect the database to accept the write.
        async with database.write() as session:
            session.add(Widget(id=1, name="opened"))
        # Read through the remaining owner and expect the committed row.
        async with database.read() as session:
            self.assertEqual((await session.execute(select(Widget.name))).scalar_one(), "opened")

    async def test_get_database_after_sole_caller_cancellation_waits_for_cleanup(self):
        """Wait for the cancelled caller's open and cleanup before the next open."""
        # The real migration context keeps the open pending without replacing the open operation.
        with MigrationManager(
            f"sqlite:///{self._database_path.as_posix()}", self._spec.versions_path, metadata=Base.metadata
        ):
            # Start the sole acquisition so cancellation must clean up its pending open.
            cancelled = await self._start_call(get_database(self._database_path, self._spec))
            original_entry = extension._cache[self._database_path]
            # Cancel the sole caller and expect its acquisition to report cancellation.
            cancelled.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancelled
            # Start another acquisition and expect it to wait on the original entry's cleanup.
            waiting = await self._start_call(get_database(self._database_path, self._spec))
            self.assertFalse(waiting.done())
            self.assertIs(extension._cache[self._database_path], original_entry)
        # Release the migration context and expect a new database only after the original cleanup finishes.
        database = await waiting
        self.assertTrue(original_entry.cleanup_task.done())
        self.assertIsNot(database, original_entry.task.result())
        # Read through the old database and expect it to reject new sessions.
        with self.assertRaisesRegex(RuntimeError, "closed"):
            async with original_entry.task.result().read():
                pass
        # Commit a row through the new database and expect the write to succeed after cleanup.
        async with database.write() as session:
            session.add(Widget(id=1, name="retry"))
        # Read through the new database and expect the committed row.
        async with database.read() as session:
            self.assertEqual((await session.execute(select(Widget.name))).scalar_one(), "retry")

    async def test_close_database_with_cancelled_final_caller_finishes_cleanup(self):
        """Finish cleanup after the last close caller cancels and release the file."""
        # Acquire the database so a real read can retain an active connection.
        database = await get_database(self._database_path, self._spec)
        # Commit a row so the active read has domain data to query.
        async with database.write() as session:
            session.add(Widget(id=1, name="kept"))
        # Keep a read active so the final close must wait for its session to exit.
        async with database.read() as session:
            await session.execute(select(Widget))
            # Start the final close so cleanup begins while the read remains active.
            closing = await self._start_call(close_database(self._database_path))
            entry = extension._cache[self._database_path]
            # Cancel the close caller and expect the cleanup task to remain active.
            closing.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await closing
            self.assertFalse(entry.cleanup_task.cancelled())
        # Release the read and wait for cleanup to remove the cache entry.
        await entry.cleanup_task
        self.assertNotIn(self._database_path, extension._cache)
        # Rename the file and expect cleanup to release all database handles.
        self._database_path.rename(self._root / "released.sqlite")

    async def test_get_database_after_failed_open_evicts_entry_and_retries(self):
        """Open the same path and specification after the missing revisions become available."""
        # Select a missing versions directory so the first open must fail.
        missing = self._root / "missing_versions"
        specification = dataclasses.replace(self._spec, versions_path=missing)
        # Acquire the database and expect failure to remove its cache entry.
        with self.assertRaises(RuntimeError):
            await get_database(self._database_path, specification)
        self.assertNotIn(self._database_path, extension._cache)
        # Create the missing revisions so the same specification can open the database.
        scaffold_versions(missing)
        database = await get_database(self._database_path, specification)
        # Commit a row after recovery and expect the database to accept the write.
        async with database.write() as session:
            session.add(Widget(id=1, name="recovered"))
        # Read after recovery and expect the committed row.
        async with database.read() as session:
            self.assertEqual((await session.execute(select(Widget.name))).scalar_one(), "recovered")

    async def test_get_database_persists_wal_before_first_connections(self):
        """Persist WAL mode before the async engines open their first connections."""
        # Acquire the database so initialization must persist WAL mode before async connections open.
        await get_database(self._database_path, self._spec)
        # Inspect journal mode through a separate connection and expect WAL mode.
        with contextlib.closing(sqlite3.connect(self._database_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone(), ("wal",))

    async def test_get_database_concurrently_for_two_files_migrates_both(self):
        """Migrate two files at once, because Alembic keeps one environment context per process."""
        # Acquire two files concurrently and expect both opens to complete.
        self._paths.append((self._root / "second.sqlite").resolve())
        acquisitions = [asyncio.ensure_future(get_database(path, self._spec)) for path in self._paths]
        self._tasks.extend(acquisitions)
        databases = await asyncio.gather(*acquisitions)
        for identifier, database in enumerate(databases):
            # Commit a distinct value in each file to check that both schemas accept writes.
            async with database.write() as session:
                session.add(Widget(id=1, name=str(identifier)))
            # Read each file and expect its own value at the head revision.
            async with database.read() as session:
                self.assertEqual((await session.execute(select(Widget.name))).scalar_one(), str(identifier))
                revision = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
                self.assertEqual(revision, "initial")

    async def test_get_database_with_untracked_file_raises_and_keeps_file(self):
        """Reject an untracked file without changing its schema or data."""
        # Create an untracked legacy file and record its bytes so rejection must preserve them.
        self._write_foreign_database()
        original = self._database_path.read_bytes()
        # Acquire the incompatible file and expect an error without any file change.
        with self.assertRaisesRegex(RuntimeError, "database is incompatible"):
            await get_database(self._database_path, self._spec)
        self.assertEqual(self._database_path.read_bytes(), original)

    async def test_get_database_with_unknown_revision_raises(self):
        """Reject an unknown revision without changing the file."""
        # Create a file with an unknown revision and record its bytes so rejection must preserve them.
        self._write_foreign_database("unknown_revision")
        original = self._database_path.read_bytes()
        # Acquire the unknown revision and expect an error without any file change.
        with self.assertRaisesRegex(RuntimeError, "database is incompatible"):
            await get_database(self._database_path, self._spec)
        self.assertEqual(self._database_path.read_bytes(), original)

    async def test_get_database_with_reset_incompatible_recreates_untracked_file(self):
        """Replace an untracked file with the current schema before domain writes start."""
        # Create an untracked legacy file so reset must replace its schema.
        self._write_foreign_database()
        # Acquire with reset enabled and expect the current schema to accept domain writes.
        database = await get_database(self._database_path, dataclasses.replace(self._spec, reset_incompatible=True))
        # Commit a row and expect the replacement schema to accept it.
        async with database.write() as session:
            session.add(Widget(id=1, name="fresh"))
        # Read the committed row and expect the legacy table to be absent.
        async with database.read() as session:
            self.assertEqual((await session.execute(select(Widget.name))).scalar_one(), "fresh")
            self.assertEqual(
                (
                    await session.execute(text("SELECT count(*) FROM sqlite_master WHERE name='legacy_rows'"))
                ).scalar_one(),
                0,
            )

    async def test_get_database_with_reset_and_failed_migration_keeps_rows(self):
        """Keep the original rows when reset cannot load or apply the migration scripts."""
        # Create a tracked database with one row that every failed reset must keep.
        database = await get_database(self._database_path, self._spec)
        async with database.write() as session:
            session.add(Widget(id=1, name="kept"))
        await close_database(self._database_path)
        for failure, message in (
            ("missing", "Failed to load the migration scripts"),
            ("replacement", "Replacement upgrade failed"),
        ):
            with self.subTest(failure=failure):
                # Select revisions that are missing, or revisions whose last one fails during replacement.
                versions_path = self._root / failure
                if failure == "replacement":
                    scaffold_versions(versions_path)
                    write_revision(
                        versions_path,
                        "broken",
                        "initial",
                        "failed upgrade",
                        f"raise RuntimeError('{message}')",
                        "pass",
                    )
                specification = dataclasses.replace(self._spec, versions_path=versions_path, reset_incompatible=True)
                # Open with reset enabled and expect the error without a change to the file.
                original = self._database_path.read_bytes()
                with self.assertRaisesRegex(RuntimeError, message):
                    await get_database(self._database_path, specification)
                self.assertEqual(self._database_path.read_bytes(), original)
        # Read the file directly and expect the original row.
        with contextlib.closing(sqlite3.connect(self._database_path)) as connection:
            self.assertEqual(connection.execute("SELECT name FROM widgets").fetchall(), [("kept",)])

    async def _start_call(self, coroutine):
        """Return a task after its public API call reaches its first wait."""
        started = asyncio.Event()

        async def call():
            """Signal the caller before the public API waits."""
            started.set()
            return await coroutine

        task = asyncio.ensure_future(call())
        self._tasks.append(task)
        await started.wait()
        return task

    def _write_foreign_database(self, revision: str | None = None) -> None:
        """Create one legacy row with optional Alembic revision tracking."""
        with contextlib.closing(sqlite3.connect(self._database_path)) as connection, connection:
            connection.execute("CREATE TABLE legacy_rows (id INTEGER PRIMARY KEY)")
            connection.execute("INSERT INTO legacy_rows VALUES (1)")
            if revision is not None:
                connection.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
                connection.execute("INSERT INTO alembic_version VALUES (?)", (revision,))
