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

from __future__ import annotations

__all__ = ("DatabaseRepository",)

import asyncio
import contextlib
import copy
import pathlib
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, Self

from omni.flux.utils.common import EventSubscription
from sqlalchemy.ext.asyncio import AsyncSession

from .extension import close_database, get_database

if TYPE_CHECKING:
    from .database import Database
    from .migration_spec import MigrationSpec

_CLOSED_REPOSITORY_ERROR = "The repository is not open"


class DatabaseRepository:
    """Base class for domain repositories that own a database file and its access patterns.

    A domain subclass supplies the database path and migration specification, then implements its queries.
    ``open()`` migrates and opens the shared database, and ``close()`` releases it. ``async with repository:``
    does both and closes on each exit, also after an error.
    Domain methods use managed sessions unless an active batch supplies one.
    ``batch()`` uses a copy and does not change the shared repository.
    """

    def __init__(self, path: str | pathlib.Path, migration: MigrationSpec) -> None:
        """Create a closed repository for one database file.

        Args:
            path: SQLite database file path. A relative path resolves against the current working directory now.
            migration: Migration specification for this database.
        """
        # Resolve once, so close() releases the file that open() acquired after a working directory change.
        self._path = pathlib.Path(path).resolve()
        self._migration = migration
        self._database: Database | None = None
        # Only the instance that opened the database releases it. Batch copies do not own the reference.
        self._owns_database = False
        self._session: AsyncSession | None = None
        # Batch copies share the lock, so one open or close runs at a time.
        self._lifecycle_lock = asyncio.Lock()

    async def __aenter__(self) -> Self:
        """Open the repository. See ``open()``."""
        await self.open()
        return self

    async def __aexit__(self, *_exc_info) -> None:
        """Close the repository. See ``close()``."""
        await self.close()

    async def open(self) -> None:
        """Open the shared database for the path and upgrade its schema to the head revision.

        Raises:
            RuntimeError: The repository is already open, the call is on a batch copy, the file is incompatible, or
                a migration failed.
        """
        self._raise_if_batch_call()
        async with self._lifecycle_lock:
            if self._database is not None:
                raise RuntimeError("The repository is already open")
            self._database = await get_database(self._path, self._migration)
            self._owns_database = True

    async def close(self) -> None:
        """Release this repository's reference to the shared database. The last release disposes the engines.

        Raises:
            RuntimeError: The call is on a batch copy.
        """
        self._raise_if_batch_call()
        async with self._lifecycle_lock:
            if self._database is None:
                return
            self._database = None
            self._owns_database = False
            await close_database(self._path)

    def _raise_if_batch_call(self) -> None:
        """Reject a lifecycle call on a batch copy.

        Raises:
            RuntimeError: The repository is a batch copy.
        """
        # A batch copy keeps the database and never owns it. The owner clears the database before its final release.
        if self._database is not None and not self._owns_database:
            raise RuntimeError("Open and close the repository that opened the database, not a batch")

    def subscribe_changed(self, callback: Callable[[], None]) -> EventSubscription:
        """Subscribe to change events of the open database. See ``Database.subscribe_changed()``.

        Args:
            callback: Called without arguments after each committed write.

        Returns:
            The subscription. Keep a reference for as long as the callback must receive events.

        Raises:
            RuntimeError: The repository is not open.
        """
        if self._database is None:
            raise RuntimeError(_CLOSED_REPOSITORY_ERROR)
        return self._database.subscribe_changed(callback)

    @contextlib.asynccontextmanager
    async def batch(self) -> AsyncIterator[Self]:
        """Yield a shallow copy that shares one write session.

        All domain calls on the batch commit together when the block exits cleanly.

        After exit, the copy uses managed sessions and can start another batch.
        Do not open or close the repository inside the block: the last close waits for the batch, so it cannot finish.

        Raises:
            RuntimeError: A batch is already active on this repository instance, or
                the repository has no database.
        """
        if self._session is not None:
            raise RuntimeError("A batch is already active on this repository instance")
        if self._database is None:
            raise RuntimeError(_CLOSED_REPOSITORY_ERROR)
        async with self._database.write() as session:
            batch = copy.copy(self)
            # Same-type shallow copy: set the batch session directly (plain assignment trips SLF001).
            object.__setattr__(batch, "_session", session)
            object.__setattr__(batch, "_owns_database", False)
            try:
                yield batch
            finally:
                object.__setattr__(batch, "_session", None)

    @contextlib.asynccontextmanager
    async def _read_session(self) -> AsyncIterator[AsyncSession]:
        """Yield a read session (batch-owned or fresh).

        Raises:
            RuntimeError: The repository has no database and no active batch session.
        """
        if self._session is not None:
            yield self._session
            return
        if self._database is None:
            raise RuntimeError(_CLOSED_REPOSITORY_ERROR)
        async with self._database.read() as session:
            yield session

    @contextlib.asynccontextmanager
    async def _write_session(self) -> AsyncIterator[AsyncSession]:
        """Yield a write session (batch-owned or fresh).

        Raises:
            RuntimeError: The repository has no database and no active batch session.
        """
        if self._session is not None:
            yield self._session
            return
        if self._database is None:
            raise RuntimeError(_CLOSED_REPOSITORY_ERROR)
        async with self._database.write() as session:
            yield session
