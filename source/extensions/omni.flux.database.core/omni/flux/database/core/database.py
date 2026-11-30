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

__all__ = ("Database",)

import asyncio
import contextlib
import logging
import pathlib
from collections.abc import AsyncIterator, Callable

from omni.flux.utils.common import Event, EventSubscription
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

_DATABASE_TIMEOUT_SECONDS = 30.0


class Database:
    """Own one SQLite file, its engines, sessions, pragmas, and change events.

    Each ``read()`` and ``write()`` call creates one session.
    An ``AsyncSession`` is not safe for concurrent tasks.

    Each committed ``write()`` emits one change event, also when it changed no row. Rollbacks emit no event.
    """

    def __init__(self, path: pathlib.Path) -> None:
        """Create the read and write engines for this database file.

        Args:
            path: Absolute resolved path to the SQLite database file.
        """
        url = f"sqlite+aiosqlite:///{path.as_posix()}"

        self._read_engine = create_async_engine(url, connect_args={"timeout": _DATABASE_TIMEOUT_SECONDS})
        self._write_engine = create_async_engine(
            url, connect_args={"timeout": _DATABASE_TIMEOUT_SECONDS}, pool_size=1, max_overflow=0
        )
        self._on_changed = Event(copy=True)
        self._active_sessions = 0
        self._sessions_idle = asyncio.Event()
        self._sessions_idle.set()
        self._closing = False

        self._register_pragmas(self._read_engine)
        self._register_pragmas(self._write_engine)
        self._register_begin(self._read_engine, immediate=False)
        self._register_begin(self._write_engine, immediate=True)

        self._read_sessionmaker = async_sessionmaker(bind=self._read_engine, expire_on_commit=False)
        self._write_sessionmaker = async_sessionmaker(bind=self._write_engine, expire_on_commit=False)

    @staticmethod
    def _register_pragmas(engine: AsyncEngine) -> None:
        """Apply WAL journaling and foreign-key pragmas to every new DBAPI connection.

        Args:
            engine: The async engine whose underlying sync engine receives the listener.
        """

        @event.listens_for(engine.sync_engine, "connect")
        def _on_connect(dbapi_connection, _connection_record) -> None:
            """Switch the new DBAPI connection to manual transactions and apply the pragmas.

            Args:
                dbapi_connection: The new ``sqlite3``-compatible connection.
                _connection_record: The pool record of the connection (unused).
            """
            dbapi_connection.isolation_level = None
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    @staticmethod
    def _register_begin(engine: AsyncEngine, *, immediate: bool) -> None:
        """Start every transaction with an explicit BEGIN (or BEGIN IMMEDIATE for writers).

        Args:
            engine: The async engine whose underlying sync engine receives the listener.
            immediate: Use ``BEGIN IMMEDIATE`` to take the write lock at transaction start.
        """
        statement = "BEGIN IMMEDIATE" if immediate else "BEGIN"

        @event.listens_for(engine.sync_engine, "begin")
        def _on_begin(connection) -> None:
            """Send the explicit ``BEGIN`` statement when SQLAlchemy starts a transaction.

            Args:
                connection: The SQLAlchemy connection that starts the transaction.
            """
            connection.exec_driver_sql(statement)

    @contextlib.asynccontextmanager
    async def _track_session(self) -> AsyncIterator[None]:
        """Count one active session so that ``destroy()`` waits for its connection to return.

        Raises:
            RuntimeError: ``destroy()`` started, so a new connection would outlive the engine disposal.
        """
        if self._closing:
            raise RuntimeError("The database is closed")
        self._active_sessions += 1
        self._sessions_idle.clear()
        try:
            yield
        finally:
            self._active_sessions -= 1
            if not self._active_sessions:
                self._sessions_idle.set()

    @contextlib.asynccontextmanager
    async def read(self) -> AsyncIterator[AsyncSession]:
        """Yield a read-only session inside an explicit ``BEGIN`` (no write lock).

        The session closes on exit. Closing detaches the loaded objects before it ends the
        transaction, so returned objects keep their loaded attributes.
        """
        async with self._track_session(), self._read_sessionmaker() as session:
            await session.begin()
            yield session

    @contextlib.asynccontextmanager
    async def write(self) -> AsyncIterator[AsyncSession]:
        """Yield a write session inside ``BEGIN IMMEDIATE`` (write lock at start).

        Commit on clean exit. Roll back on a transaction exception. Emit one no-argument event after a write with a
        root commit, also for ORM statements, for a write that changed no row, and for a write that raises after an
        explicit commit. An explicit rollback without a later commit emits no event. Subscriber errors are logged and
        do not change the committed transaction result.
        """
        committed = False

        def _after_commit(commit_session) -> None:
            """Record a root commit. SQLAlchemy also sends this event when a SAVEPOINT is released."""
            nonlocal committed
            committed = committed or commit_session.get_nested_transaction() is None

        try:
            async with self._track_session(), self._write_sessionmaker() as session:
                event.listen(session.sync_session, "after_commit", _after_commit)
                async with session.begin():
                    yield session
        finally:
            # A commit stays durable when the caller raises or is cancelled later, so subscribers still need the event.
            if committed:
                self._on_changed()

    def subscribe_changed(self, callback: Callable[[], None]) -> EventSubscription:
        """Subscribe to change events after each committed write.

        The callback runs synchronously on the Kit event loop that awaited the commit.
        Subscriber errors are logged. Other subscribers still receive the event.

        Args:
            callback: Called without arguments after each committed write.

        Returns:
            The subscription. Keep a reference for as long as the callback must receive events.
            Release the reference to unsubscribe. A discarded subscription receives no events.
        """

        def isolated_callback() -> None:
            """Report subscriber errors without changing the committed transaction result."""
            try:
                callback()
            except Exception:
                logging.getLogger(__name__).exception("Database change subscriber failed")

        return EventSubscription(self._on_changed, isolated_callback)

    async def destroy(self) -> None:
        """Reject new sessions, wait for active sessions, then dispose of both engines.

        A connection that is checked out during disposal stays open after its session ends, so the file stays locked.
        """
        self._closing = True
        await self._sessions_idle.wait()
        await self._read_engine.dispose()
        await self._write_engine.dispose()
