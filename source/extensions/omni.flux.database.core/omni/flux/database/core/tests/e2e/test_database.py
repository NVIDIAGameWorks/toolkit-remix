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

__all__ = ("TestDatabaseEvents", "TestDatabaseTransactions")

import asyncio
import logging
import pathlib
import tempfile
from functools import partial

from omni.flux.database.core.database import Database
from omni.flux.database.core.migrations import MigrationManager
from omni.flux.database.core.tests.e2e.migration_scaffold import scaffold_versions
from omni.kit.test import AsyncTestCase
from sqlalchemy import ForeignKey, Integer, String, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declare the tables for real database workflows."""


class Counter(Base):
    """Store a counter that detects lost updates."""

    __tablename__ = "counters"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class Widget(Base):
    """Store a parent row."""

    __tablename__ = "widgets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String)


class Part(Base):
    """Store a child row with a foreign key to a widget."""

    __tablename__ = "parts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    widget_id: Mapped[int] = mapped_column(ForeignKey("widgets.id"))
    label: Mapped[str] = mapped_column(String)


class _MigratedDatabaseTestCase(AsyncTestCase):
    """Provide a real SQLite file with Alembic migrations."""

    async def setUp(self):
        """Apply migrations and open the temporary database."""
        self._change_subscription = self._other_subscription = None
        self._temporary_directory = tempfile.TemporaryDirectory()
        root = pathlib.Path(self._temporary_directory.name)
        versions_path = scaffold_versions(root / "versions")
        self._database_path = root / "test.sqlite"
        with MigrationManager(
            f"sqlite:///{self._database_path.as_posix()}", versions_path, metadata=Base.metadata
        ) as manager:
            manager.auto_upgrade()
        self._database = Database(self._database_path)

    async def tearDown(self):
        """Release subscriptions and database connections before directory removal."""
        self._change_subscription = self._other_subscription = None
        await self._database.destroy()
        self._temporary_directory.cleanup()


class TestDatabaseTransactions(_MigratedDatabaseTestCase):
    """Check serialized writes, concurrent reads, foreign keys, and disposal."""

    async def test_concurrent_writers_with_shared_counter_preserve_all_updates(self):
        """Preserve every increment from concurrent writers."""
        # Commit the initial value so all writers update the same counter.
        async with self._database.write() as session:
            session.add(Counter(id=1, value=0))

        async def increment() -> None:
            """Increment the counter in one write transaction."""
            async with self._database.write() as session:
                counter = await session.get(Counter, 1)
                counter.value += 1

        # Run concurrent increments and wait for every transaction to finish.
        tasks = [asyncio.create_task(increment()) for _ in range(8)]
        try:
            await asyncio.gather(*tasks)
        finally:
            # Release all writer tasks even if an increment fails.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        # Read the final value to check that no increment was lost.
        async with self._database.read() as session:
            self.assertEqual(await session.scalar(select(Counter.value)), 8)

    async def test_read_during_open_write_returns_committed_data(self):
        """Return committed data while a writer holds uncommitted changes."""
        # Commit the first row so readers can see it during the next write.
        async with self._database.write() as session:
            session.add(Widget(id=1, name="committed"))
        # Flush a second row without commit so other readers must not see it.
        async with self._database.write() as writer:
            writer.add(Widget(id=2, name="uncommitted"))
            await writer.flush()
            # Read through a separate session and expect only the committed row.
            async with self._database.read() as reader:
                self.assertEqual((await reader.scalars(select(Widget.name))).all(), ["committed"])
        # Read after commit and expect both rows.
        async with self._database.read() as session:
            self.assertEqual(
                (await session.scalars(select(Widget.name).order_by(Widget.id))).all(), ["committed", "uncommitted"]
            )

    async def test_insert_child_with_missing_parent_raises_integrity_error(self):
        """Reject a child row when its parent does not exist."""
        # Insert an orphan row and expect the foreign key constraint to reject it.
        with self.assertRaises(IntegrityError):
            async with self._database.write() as session:
                session.add(Part(id=1, widget_id=999, label="orphan"))
        # Read after rollback and expect no child rows.
        async with self._database.read() as session:
            self.assertEqual((await session.scalars(select(Part.id))).all(), [])

    async def test_destroy_during_read_rejects_new_sessions_and_releases_file(self):
        """Wait for an active read, reject new sessions, and release the file."""
        destroy_task = None
        try:
            # Keep a read session active so database disposal must wait.
            async with self._database.read() as session:
                await session.execute(select(Widget.name))
                # Start disposal and expect it to wait for the active reader.
                destroy_task = asyncio.create_task(self._database.destroy())
                await asyncio.sleep(0)
                self.assertFalse(destroy_task.done())
                # Try both session types and expect the closed database to reject them.
                for open_session in (self._database.read, self._database.write):
                    with self.assertRaisesRegex(RuntimeError, "closed"):
                        async with open_session():
                            pass
        finally:
            # Release the reader and wait until disposal finishes.
            if destroy_task is not None:
                await destroy_task
        # Windows rejects a rename while SQLite holds the file open.
        self._database_path.rename(self._database_path.with_suffix(".released"))

    async def test_read_returns_objects_that_keep_loaded_attributes(self):
        """Return ORM objects from a read that stay usable after the session ends."""
        # Commit a row so the read can load it as an ORM object.
        async with self._database.write() as session:
            session.add(Widget(id=1, name="loaded"))
        # Load the object, leave the read, and expect its attribute without a new query.
        async with self._database.read() as session:
            widget = await session.scalar(select(Widget))
        self.assertEqual(widget.name, "loaded")


class TestDatabaseEvents(_MigratedDatabaseTestCase):
    """Check no-argument events after committed writes."""

    async def test_commit_with_instance_changes_across_flushes_emits_one_event(self):
        """Emit one event per commit for inserts, updates, and deletes across flushes."""
        for case_id, operation in enumerate(("insert", "update", "delete")):
            with self.subTest(title=operation):
                # Prepare separate rows before subscription so each case has independent input.
                self._change_subscription = None
                widget_ids = (case_id * 2 + 1, case_id * 2 + 2)
                if operation != "insert":
                    async with self._database.write() as session:
                        session.add_all(Widget(id=widget_id, name="original") for widget_id in widget_ids)
                # Subscribe after preparation so the case records only its own commit.
                events = []
                self._change_subscription = self._database.subscribe_changed(partial(events.append, None))
                # Flush each change in one transaction and expect no event before commit.
                async with self._database.write() as session:
                    for widget_id in widget_ids:
                        if operation == "insert":
                            session.add(Widget(id=widget_id, name="original"))
                        else:
                            widget = await session.get(Widget, widget_id)
                            if operation == "update":
                                widget.name = "updated"
                            else:
                                await session.delete(widget)
                        await session.flush()
                    self.assertEqual(events, [])
                # Check that commit emits exactly one event for all flushed changes.
                self.assertEqual(events, [None])
                # Read this case's rows and expect the committed insert, update, or delete result.
                async with self._database.read() as session:
                    names = (await session.scalars(select(Widget.name).where(Widget.id.in_(widget_ids)))).all()
                    expected = [] if operation == "delete" else ["updated" if operation == "update" else "original"] * 2
                    self.assertEqual(names, expected)

    async def test_write_when_failed_emits_no_event(self):
        """Emit no event for a write that fails after a flush."""
        # Commit an existing row so the failed write can cause a primary key conflict.
        async with self._database.write() as session:
            session.add(Widget(id=1, name="existing"))
        events = []
        self._change_subscription = self._database.subscribe_changed(partial(events.append, None))
        # Cause a conflict after a flush and expect a rollback without an event.
        with self.assertRaises(IntegrityError):
            async with self._database.write() as session:
                session.add(Widget(id=2, name="rolled back"))
                await session.flush()
                session.add(Widget(id=1, name="duplicate"))
        self.assertEqual(events, [])
        # Read after the write and expect only the original row.
        async with self._database.read() as session:
            self.assertEqual((await session.scalars(select(Widget.name))).all(), ["existing"])

    async def test_write_with_explicit_rollback_emits_no_event(self):
        """Emit no event when a write rolls back explicitly and exits cleanly, also after a released SAVEPOINT."""
        for widget_id, savepoint in ((1, False), (2, True)):
            with self.subTest(title="savepoint" if savepoint else "flush"):
                events = []
                self._change_subscription = self._database.subscribe_changed(partial(events.append, None))
                # Flush a row, release a SAVEPOINT around it if requested, then roll back the root transaction.
                async with self._database.write() as session:
                    nested = await session.begin_nested() if savepoint else None
                    session.add(Widget(id=widget_id, name="rolled back"))
                    await session.flush()
                    if nested is not None:
                        await nested.commit()
                    await session.rollback()
                # Expect no row and no event.
                async with self._database.read() as session:
                    self.assertIsNone(await session.get(Widget, widget_id))
                self.assertEqual(events, [])

    async def test_write_that_raises_after_commit_emits_event(self):
        """Emit an event for a committed row when the write raises after the commit."""
        events = []
        self._change_subscription = self._database.subscribe_changed(partial(events.append, None))
        # Commit a row explicitly, then raise before the write exits.
        with self.assertRaisesRegex(ValueError, "after commit"):
            async with self._database.write() as session:
                session.add(Widget(id=1, name="committed"))
                await session.commit()
                raise ValueError("after commit")
        # Expect the committed row and one event.
        async with self._database.read() as session:
            self.assertEqual(await session.scalar(select(Widget.name).where(Widget.id == 1)), "committed")
        self.assertEqual(events, [None])

    async def test_write_with_update_statement_commits_and_emits_event(self):
        """Emit an event for a statement-only update, which changes no loaded ORM instance."""
        # Commit a row before subscription so the update statement has a target.
        async with self._database.write() as session:
            session.add(Widget(id=1, name="original"))
        # Subscribe after preparation so the list records only the statement write.
        events = []
        self._change_subscription = self._database.subscribe_changed(partial(events.append, None))
        # Update the row with a statement, not through a loaded instance.
        async with self._database.write() as session:
            await session.execute(update(Widget).where(Widget.id == 1).values(name="updated"))
        # Read the committed value and expect one event.
        async with self._database.read() as session:
            self.assertEqual(await session.scalar(select(Widget.name).where(Widget.id == 1)), "updated")
        self.assertEqual(events, [None])

    async def test_write_with_failing_subscriber_commits_and_notifies_other_subscribers(self):
        """Preserve committed data and other notifications when a subscriber fails."""
        events = []

        def fail() -> None:
            """Raise an error from a real event callback."""
            raise ValueError("subscriber failure")

        # Subscribe both callbacks so one failure must not prevent the other notification.
        self._change_subscription = self._database.subscribe_changed(fail)
        self._other_subscription = self._database.subscribe_changed(lambda: events.append(None))
        # Commit a row and expect the subscriber failure to appear in the error log.
        with self.assertLogs("omni.flux.database.core.database", level=logging.ERROR) as logs:
            async with self._database.write() as session:
                session.add(Widget(id=1, name="committed"))
        # Check that the row persists, the other callback runs, and the failure is logged.
        async with self._database.read() as session:
            self.assertEqual(await session.scalar(select(Widget.name)), "committed")
        self.assertEqual(events, [None])
        self.assertIn("subscriber failure", "\n".join(logs.output))

    async def test_write_callback_releases_own_subscription_without_stopping_delivery(self):
        """Permit a callback to unsubscribe without stopping other notifications."""
        callback_events, other_events = [], []

        def release_subscription() -> None:
            """Release this callback's subscription after its first event."""
            callback_events.append(None)
            self._change_subscription = None

        # Subscribe both callbacks so the first can release itself without interrupting the second.
        self._change_subscription = self._database.subscribe_changed(release_subscription)
        self._other_subscription = self._database.subscribe_changed(lambda: other_events.append(None))
        # Commit two rows so the released callback receives only the first event.
        for widget_id in (1, 2):
            async with self._database.write() as session:
                session.add(Widget(id=widget_id, name="committed"))
        # Check that the other callback receives both commit events.
        self.assertEqual(callback_events, [None])
        self.assertEqual(other_events, [None, None])
