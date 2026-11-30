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

__all__ = ("TestDatabaseRepositoryEndToEnd",)

import asyncio
import contextlib
import pathlib
import tempfile
from functools import partial

from omni.flux.database.core.migration_spec import MigrationSpec
from omni.flux.database.core.repository import DatabaseRepository
from omni.flux.database.core.tests.e2e.migration_scaffold import scaffold_versions
from omni.flux.database.core.tests.e2e.test_database import Base, Part, Widget
from omni.kit.test import AsyncTestCase
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError


class _WidgetRepository(DatabaseRepository):
    """Exercise domain calls through real repository sessions."""

    async def create_widget(self, widget_id: int, name: str) -> None:
        """Insert a widget with the specified primary key and name."""
        async with self._write_session() as session:
            session.add(Widget(id=widget_id, name=name))
            await session.flush()

    async def create_part(self, part_id: int, widget_id: int, label: str) -> None:
        """Insert a part with the specified primary key, parent, and label."""
        async with self._write_session() as session:
            session.add(Part(id=part_id, widget_id=widget_id, label=label))
            await session.flush()

    async def get_widget_name(self, widget_id: int) -> str | None:
        """Return the widget name, or None if the widget does not exist."""
        async with self._read_session() as session:
            return await session.scalar(select(Widget.name).where(Widget.id == widget_id))

    async def get_parts(self) -> list[tuple[int, str]]:
        """Return the parent and label of each part."""
        async with self._read_session() as session:
            return [tuple(row) for row in await session.execute(select(Part.widget_id, Part.label))]


class TestDatabaseRepositoryEndToEnd(AsyncTestCase):
    """Check the repository lifecycle, transactions, and events with a real database."""

    async def setUp(self):
        """Open a repository on a temporary database file with a real versions directory."""
        self._change_subscription = None
        self._temporary_directory = tempfile.TemporaryDirectory()
        root = pathlib.Path(self._temporary_directory.name)
        self._database_path = root / "repository.sqlite"
        self._spec = MigrationSpec(Base.metadata, scaffold_versions(root / "versions"))
        self._repository = _WidgetRepository(self._database_path, self._spec)
        await self._repository.open()

    async def tearDown(self):
        """Release the subscription and the database before directory removal."""
        self._change_subscription = None
        await self._repository.close()
        self._temporary_directory.cleanup()

    async def test_open_and_close_share_the_database_until_the_last_close(self):
        """Share one database between two repositories, and release the file after the last close."""
        # Create the repository from a relative path, then leave the directory: the path must stay the same file.
        with contextlib.chdir(self._database_path.parent):
            other = _WidgetRepository(self._database_path.name, self._spec)
        # Use a closed repository and expect it to reject domain calls.
        with self.assertRaisesRegex(RuntimeError, "The repository is not open"):
            await other.create_widget(1, "closed")
        # Open the second repository twice at the same time and expect one open and one error.
        results = await asyncio.gather(other.open(), other.open(), return_exceptions=True)
        self.assertEqual(results.count(None), 1)
        self.assertRegex(str(next(result for result in results if result is not None)), "already open")
        # Write through one repository and expect the write to be visible in the other.
        await self._repository.create_widget(1, "shared")
        self.assertEqual(await other.get_widget_name(1), "shared")
        # Close the batch copy inside the batch, and expect an error, because it did not open the database.
        async with other.batch() as batch:
            with self.assertRaisesRegex(RuntimeError, "not a batch"):
                await batch.close()
        # Close the retained copy after the batch, and expect an error, because it did not open the database.
        with self.assertRaisesRegex(RuntimeError, "not a batch"):
            await batch.close()
        # Close one repository and expect the other repository to remain usable.
        await other.close()
        await other.close()
        self.assertEqual(await self._repository.get_widget_name(1), "shared")
        # Close the last repository and expect the file to be released, so a rename succeeds on Windows.
        await self._repository.close()
        self._database_path.rename(self._database_path.with_suffix(".released"))

    async def test_context_manager_closes_after_error(self):
        """Close the repository when the async with block raises."""
        # Raise inside the block and expect the error to propagate.
        with self.assertRaisesRegex(ValueError, "fail inside"):
            async with _WidgetRepository(self._database_path, self._spec) as repository:
                await repository.create_widget(1, "inside")
                raise ValueError("fail inside")
        # Close the setUp repository and expect the file to be released, so the block released its reference.
        await self._repository.close()
        self._database_path.rename(self._database_path.with_suffix(".released"))

    async def test_batch_with_multiple_calls_commits_all_rows_and_emits_one_event(self):
        """Commit both tables together without changing the original repository."""
        # Subscribe before the batch so all its changes must produce one commit event.
        events = []
        self._change_subscription = self._repository.subscribe_changed(partial(events.append, None))
        repository = self._repository
        # Create parent and child rows in one batch so both use the same transaction.
        async with repository.batch() as batch:
            await batch.create_widget(1, "assembled")
            await batch.create_part(1, 1, "component")
            # Read before commit and expect only the batch to see its rows, with no event yet.
            self.assertEqual(await batch.get_widget_name(1), "assembled")
            self.assertIsNone(await repository.get_widget_name(1))
            self.assertEqual(events, [])
            # Start a nested batch and expect the active batch to reject it.
            with self.assertRaisesRegex(RuntimeError, "already active"):
                async with batch.batch():
                    pass
        # Read after commit and expect both rows and exactly one event.
        self.assertEqual(await repository.get_widget_name(1), "assembled")
        self.assertEqual(await repository.get_parts(), [(1, "component")])
        self.assertEqual(events, [None])

    async def test_batch_with_error_rolls_back_all_rows_and_emits_no_event(self):
        """Roll back flushed rows in both tables when the batch fails."""
        # Subscribe before the batch so rollback must leave the event list empty.
        events = []
        self._change_subscription = self._repository.subscribe_changed(partial(events.append, None))
        repository = self._repository
        # Flush both rows and raise an error so the batch must roll back both tables.
        with self.assertRaisesRegex(ValueError, "Rollback both tables"):
            async with repository.batch() as batch:
                await batch.create_widget(1, "rolled back")
                await batch.create_part(1, 1, "rolled back")
                raise ValueError("Rollback both tables")
        # Read after rollback and expect neither row nor a commit event.
        self.assertIsNone(await repository.get_widget_name(1))
        self.assertEqual(await repository.get_parts(), [])
        self.assertEqual(events, [])

    async def test_retained_batch_after_exit_uses_managed_sessions(self):
        """Use managed reads, writes, and another batch after commit or rollback."""
        for rollback, widget_id in ((False, 10), (True, 20)):
            with self.subTest(title="rollback" if rollback else "commit"):
                # Subscribe to this case so later managed writes have separate event counts.
                events = []
                self._change_subscription = self._repository.subscribe_changed(partial(events.append, None))
                repository = self._repository
                # Exit the first batch with commit or rollback so the retained repository loses its batch session.
                with self.assertRaises(ValueError) if rollback else contextlib.nullcontext():
                    async with repository.batch() as retained:
                        await retained.create_widget(widget_id, "batch")
                        if rollback:
                            raise ValueError("Rollback the batch")
                # Read through the retained repository and expect the first batch's commit or rollback result.
                self.assertEqual(await retained.get_widget_name(widget_id), None if rollback else "batch")
                # Clear the first batch's event so only later successful commits count.
                events.clear()
                # Write through the retained repository and expect a managed transaction to commit.
                await retained.create_widget(widget_id + 1, "managed")
                # Repeat the primary key and expect the managed transaction to roll back.
                with self.assertRaises(IntegrityError):
                    await retained.create_widget(widget_id + 1, "duplicate")
                # Start another batch and expect the retained repository to support a new transaction.
                async with retained.batch() as later_batch:
                    await later_batch.create_widget(widget_id + 2, "later")
                # Read both later rows and expect two commit events with no event for the failed write.
                self.assertEqual(await retained.get_widget_name(widget_id + 1), "managed")
                self.assertEqual(await retained.get_widget_name(widget_id + 2), "later")
                self.assertEqual(events, [None, None])
