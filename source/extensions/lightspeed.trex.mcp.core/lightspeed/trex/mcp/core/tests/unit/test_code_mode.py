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

__all__ = ("TestCodeMode",)

import asyncio
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import omni.kit.test
import pydantic_monty
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from lightspeed.trex.mcp.core import code_mode
from lightspeed.trex.mcp.core.code_mode import _RemixSandbox, enable_code_mode


class _WorkerThatAnswersAtOnce:
    """A worker that runs the block's one call and answers in the same loop turn."""

    def __init__(self, **_kwargs):
        """Ignore the real worker's configuration; this fixture starts no process."""

    async def __aenter__(self):
        """Enter the pool or checkout context without starting a worker."""
        return self

    async def __aexit__(self, *_exc_info):
        """Exit the pool or checkout context, which owns no resources."""

    def checkout(self, **_kwargs):
        """Return this fixture as the checkout's async context manager."""
        return self

    async def feed_run(self, _code, *, external_lookup, **_kwargs):
        """Ignore the code and run only its one host call, without sandboxing or evaluating Python."""
        return await external_lookup["call_tool"]("remix_change", {})


def _waiting_server(log: list[str]) -> FastMCP:
    """A stand-in tool that takes a moment, logging when each call starts and ends."""
    mcp = FastMCP("test")

    @mcp.tool
    async def remix_wait(name: str) -> dict:
        """Wait a moment."""
        log.append(f"start {name}")
        await asyncio.sleep(0.2)
        log.append(f"end {name}")
        return {"name": name}

    return mcp


class TestCodeMode(omni.kit.test.AsyncTestCase):
    """Code mode with stand-ins the e2e tests cannot use: a tool slow enough for calls to overlap, a tool that records
    what it receives, and a worker that fails, starts slowly or answers at once."""

    async def test_a_call_with_arguments_too_large_to_send_does_not_run(self):
        """Arguments over the JSON cap are refused before the tool runs, so a huge value never reaches a route."""
        # Arrange
        calls = []
        mcp = FastMCP("test")

        @mcp.tool
        def remix_set_value(value: list) -> dict:
            """Store a value."""
            calls.append(value)
            return {}

        stop = enable_code_mode(mcp)
        code = 'x = "a" * 1000\nfor _ in range(12):\n    x = [x, x]\nawait call_tool("remix_set_value", {"value": x})'
        try:
            async with Client(mcp) as client:
                # Act
                with self.assertRaises(ToolError) as caught:
                    await client.call_tool("execute", {"code": code})
        finally:
            await stop()

        # Assert
        self.assertEqual(calls, [])
        self.assertIn("changed nothing in the project", str(caught.exception))

    async def test_a_sandbox_failure_still_says_what_became_of_the_changes(self):
        """A failure of the sandbox itself still says what became of the block's changes."""
        # Arrange
        mcp = _waiting_server([])
        stop = enable_code_mode(mcp)
        broken_pool = MagicMock()
        broken_pool.return_value.__aenter__ = AsyncMock(side_effect=RuntimeError("worker protocol error"))
        try:
            async with Client(mcp) as client:
                # Act
                with patch.object(pydantic_monty, "AsyncMonty", broken_pool), self.assertRaises(ToolError) as caught:
                    await client.call_tool("execute", {"code": "return 1"})
        finally:
            await stop()

        # Assert
        self.assertIn("RuntimeError: worker protocol error", str(caught.exception))
        self.assertIn("changed nothing in the project", str(caught.exception))

    async def test_gathered_calls_run_one_at_a_time(self):
        """Gathered calls run one at a time, so a route that awaits never interleaves with the block's other calls."""
        # Arrange
        log = []
        mcp = _waiting_server(log)
        stop = enable_code_mode(mcp)
        code = (
            "import asyncio\n"
            "await asyncio.gather(call_tool('remix_wait', {'name': 'a'}), call_tool('remix_wait', {'name': 'b'}))"
        )
        try:
            async with Client(mcp) as client:
                # Act
                await client.call_tool("execute", {"code": code})
        finally:
            await stop()

        # Assert
        self.assertIn(log, (["start a", "end a", "start b", "end b"], ["start b", "end b", "start a", "end a"]))

    async def test_a_call_running_when_the_block_fails_finishes_and_a_waiting_one_never_starts(self):
        """A failing block lets a running call finish, so no route stops midway, and never starts a waiting call."""
        # Arrange
        log = []
        started, release = asyncio.Event(), asyncio.Event()

        async def call_tool(_tool_name: str, params: dict) -> dict:
            log.append(f"start {params['name']}")
            started.set()
            await release.wait()
            log.append(f"end {params['name']}")
            return {}

        outlast = code_mode.outlast_cancellation

        async def outlast_then_release(task: asyncio.Future) -> None:
            # The block failed and FastMCP cancelled its pending calls, so the running call can finish now.
            release.set()
            await outlast(task)

        # The block waits for the call to start between sandbox sleeps, which let its pending calls run. Awaiting a host
        # function that blocks until then would deadlock: Monty awaits it in place, before those calls run.
        code = (
            "import asyncio\n"
            "async def fail_once_a_call_runs():\n"
            "    while not await a_call_started():\n"
            "        await asyncio.sleep(0.01)\n"
            "    raise ValueError('stop')\n"
            "await asyncio.gather(call_tool('remix_wait', {'name': 'a'}), call_tool('remix_wait', {'name': 'b'}), "
            "fail_once_a_call_runs())"
        )
        functions = {"call_tool": call_tool, "a_call_started": started.is_set}
        sandbox = _RemixSandbox()
        try:
            # Act
            with (
                patch.object(code_mode, "outlast_cancellation", outlast_then_release),
                self.assertRaises(ToolError) as caught,
            ):
                async with asyncio.timeout(10):
                    await sandbox.run(code, external_functions=functions)
        finally:
            release.set()
            await sandbox.aclose()

        # Assert
        self.assertIn("ValueError: stop", str(caught.exception))
        self.assertIn(log, (["start a", "end a"], ["start b", "end b"]))

    async def test_a_block_cancelled_while_its_worker_starts_stops_that_worker(self):
        """A block cancelled while its worker starts stops the worker once it has started, so none is left running."""
        # Arrange
        events = []
        entered, release = asyncio.Event(), asyncio.Event()

        class SlowStartingPool:
            def __init__(self, **_kwargs):
                pass

            async def __aenter__(self):
                entered.set()
                await release.wait()
                events.append("started")
                return self

            async def __aexit__(self, *_exc_info):
                events.append("stopped")

        sandbox = _RemixSandbox()
        with patch.object(pydantic_monty, "AsyncMonty", SlowStartingPool):
            block = asyncio.ensure_future(sandbox.run("return 1", external_functions={"call_tool": AsyncMock()}))
            try:
                async with asyncio.timeout(5):
                    await entered.wait()

                # Act
                # Cancelled while the worker starts. A request's cancel scope keeps cancelling until the request ends.
                block.cancel()
                release.set()
                async with asyncio.timeout(5):
                    while not block.done():
                        block.cancel()
                        await asyncio.sleep(0)
            finally:
                # Whatever failed above, the block must not keep holding the block lock for the tests after this one.
                release.set()
                block.cancel()
                await asyncio.wait({block}, timeout=5)
            with self.assertRaises(asyncio.CancelledError):
                await block

        # Assert
        self.assertEqual(events, ["started", "stopped"])

    async def test_run_when_a_new_layer_file_cannot_be_removed_reports_its_path(self):
        """A failed block names the layer file it created and could not remove, alongside the original error."""
        with tempfile.TemporaryDirectory() as folder:
            # Arrange
            path = str(Path(folder) / "locked.usda")
            undo_stack = []
            undo_api = MagicMock()
            undo_api.get_undo_stack.return_value = undo_stack
            undo_api.get_redo_stack.return_value = []
            undo_api.begin_group.side_effect = lambda: undo_stack.append(object())
            undo_api.undo.return_value = True
            sandbox = _RemixSandbox()

            class CreateThenFail(_WorkerThatAnswersAtOnce):
                async def feed_run(self, _code, *, external_lookup, **_kwargs):
                    """Create a layer file through the block's call, then fail."""
                    await external_lookup["call_tool"]("remix_create_layer", {"layer_path": path})
                    raise ValueError("block failed")

            async def create_layer(_tool_name: str, params: dict) -> str:
                Path(params["layer_path"]).write_text("#usda 1.0\n", encoding="utf-8")
                undo_stack.append(object())
                return "OK"

            with (
                patch.object(pydantic_monty, "AsyncMonty", CreateThenFail),
                patch.object(code_mode.omni.kit, "undo", undo_api),
                patch.object(code_mode.os, "remove", side_effect=PermissionError("file is locked")),
            ):
                try:
                    # Act
                    with self.assertRaises(ToolError) as caught:
                        await sandbox.run("", external_functions={"call_tool": create_layer})
                finally:
                    await sandbox.aclose()
            error = str(caught.exception)

            # Assert
            self.assertIn("ValueError: block failed", error)
            self.assertIn(f"{path} could not be removed", error)
            self.assertIn("Check the files before running the block again", error)
            self.assertTrue(Path(path).is_file())
