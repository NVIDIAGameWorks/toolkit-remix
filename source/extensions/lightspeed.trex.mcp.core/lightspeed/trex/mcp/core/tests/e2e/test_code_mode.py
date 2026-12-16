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

__all__ = ("TestCodeModeOnRemixTools",)

import asyncio
import contextlib
import os
import re
import stat
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from unittest.mock import patch

import carb.settings
import fastmcp
import omni.kit.app
import omni.kit.commands
import omni.kit.test
import omni.kit.undo
import omni.usd
from fastmcp.exceptions import ToolError
from lightspeed.layer_manager.core.data_models import LayerManagerValidators
from lightspeed.trex.mcp.core.code_mode import _BLOCK_LOCK, enable_code_mode
from lightspeed.trex.service.core import AUTO_SAVE_SETTING
from lightspeed.trex.stage.core.shared import Setup
from omni.flux.utils.common.omni_url import OmniUrl
from omni.flux.utils.tests.context_managers import open_test_project
from pxr import Sdf

from .helpers import exists, remix_tools

_TEST_PROJECT = "usd/project_example/combined.usda"
_TAG_NAME = "crates"
_COORDINATION_TIMEOUT_SECONDS = 10
_POLL_INTERVAL_SECONDS = 0.01
# Two captured models of the test project, each holding a reference to its capture file.
_MODELS = ("/RootNode/meshes/mesh_0AB745B8BEE1F16B/mesh", "/RootNode/meshes/mesh_CED45075A077A49A/mesh")


def _ingested_cube(project_url: OmniUrl) -> str:
    """The ingested cube in the opened copy of the test project."""
    return (OmniUrl(project_url.parent_url) / "assets/ingested/cube.usda").path


def _append_block(prims: list[str], asset: str) -> str:
    """A block that appends `asset` as a reference to each prim and returns the prims that hold the new references.

    The Toolkit puts an appended reference on a new `ref_` child of the asset, and the append returns that child;
    `force` skips the ingestion check.
    """
    calls = [
        f"added.append((await call_tool('remix_append_prim_reference_file_path', "
        f"{{'prim_path': {prim!r}, 'asset_file_path': {asset!r}, 'force': True}}))['reference_paths'][0][0])"
        for prim in prims
    ]
    return "\n".join(["added = []", *calls, "return {'added': added}"])


def _block_then(prims: list[str], asset: str, ending: str) -> str:
    """An append block whose `return` is replaced by `ending`, which can use `added`."""
    return _append_block(prims, asset).replace("return {'added': added}", ending)


_SAVE_THE_EDIT_TARGET = (
    "target = await call_tool('remix_get_edit_target_layer', {})\n"
    "await call_tool('remix_save_layer', {'layer_id': target['layer_id']})\n"
)
_TAG_THE_MODELS = (
    f"await call_tool('remix_create_tag', {{'tag_name': {_TAG_NAME!r}}})\n"
    f"await call_tool('remix_assign_prims_to_tag', "
    f"{{'tag_name': {_TAG_NAME!r}, 'prim_paths': {list(_MODELS)!r}}})\n"
)
_LIST_TAGS = "return await call_tool('remix_list_tags', {})"
_LIST_TAG_PRIMS = f"return await call_tool('remix_list_prims_for_tag', {{'tag_name': {_TAG_NAME!r}}})"
_HOLD = "await call_tool('hold', {})\n"


def _replacement_layer(project_url: OmniUrl) -> Sdf.Layer:
    """Make the test project's replacement layer the edit target, so blocks write there, and return it."""
    layer = Sdf.Layer.FindOrOpen((OmniUrl(project_url.parent_url) / "replacements.usda").path)
    omni.usd.get_context().get_stage().SetEditTarget(layer)
    return layer


def _on_disk(layer: Sdf.Layer, prim_path: str) -> bool:
    """Whether the layer's file has the prim."""
    return Sdf.Layer.OpenAsAnonymous(layer.realPath).GetPrimAtPath(prim_path) is not None


@contextlib.contextmanager
def _auto_save(enabled: bool) -> Iterator[None]:
    """Turn the routes' auto-save on or off, then back to what it was."""
    settings = carb.settings.get_settings()
    before = settings.get_as_bool(AUTO_SAVE_SETTING)
    settings.set_bool(AUTO_SAVE_SETTING, enabled)
    try:
        yield
    finally:
        settings.set_bool(AUTO_SAVE_SETTING, before)


def _add_hold_tool(mcp: fastmcp.FastMCP) -> tuple[asyncio.Event, asyncio.Event]:
    """Add a `hold` tool, which keeps the block that calls it running until the test sets `release`.

    Returns:
        `entered`, set once a block calls the tool, and `release`.
    """
    entered, release = asyncio.Event(), asyncio.Event()

    @mcp.tool
    async def hold() -> None:
        """Wait until the test lets the block go on."""
        entered.set()
        await release.wait()

    return entered, release


@contextlib.asynccontextmanager
async def _held_block(
    client: fastmcp.Client, block: str, entered: asyncio.Event, release: asyncio.Event
) -> AsyncIterator[asyncio.Future]:
    """Run a block that calls `hold`, yielding the running block once it holds.

    The block goes on when the test sets `release`, at the latest on exit, which waits for the block to end.
    """
    running = asyncio.ensure_future(client.call_tool("execute", {"code": block}))
    try:
        async with asyncio.timeout(_COORDINATION_TIMEOUT_SECONDS):
            while not entered.is_set():
                if running.done():
                    raise AssertionError(f"The block ended before it held: {running.exception() or running.result()}")
                await asyncio.sleep(_POLL_INTERVAL_SECONDS)
        yield running
    finally:
        release.set()
        with contextlib.suppress(asyncio.CancelledError, ToolError):
            async with asyncio.timeout(_COORDINATION_TIMEOUT_SECONDS):
                await running


def _add_tool_that_undoes_its_own_change(mcp: fastmcp.FastMCP) -> None:
    """Add a `rolls_itself_back` tool, which changes the stage, undoes that with Kit's undo and fails, as a tool rolling
    back its own failed change does, such as the ComfyUI apply."""

    # Async, so FastMCP runs it on Kit's loop: it runs a plain function on a worker thread, where Kit's undo hangs.
    @mcp.tool
    async def rolls_itself_back() -> None:
        """Change the stage, undo the change with Kit's undo, then fail."""
        with omni.kit.undo.group():
            omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path="/RolledBackByTheTool")
        omni.kit.undo.undo()
        raise ValueError("the tool rolled back its change")


async def _until_no_block_runs() -> None:
    """Return once no block runs, such as after a cancelled block's undo."""
    async with asyncio.timeout(_COORDINATION_TIMEOUT_SECONDS):
        while _BLOCK_LOCK.locked():
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)


class TestCodeModeOnRemixTools(omni.kit.test.AsyncTestCase):
    """Code mode over the tools this test app serves, with the shared test project where a test edits it."""

    async def setUp(self):
        """Serve this app's tools through code mode."""
        self.mcp = remix_tools()
        self.stop_sandbox = enable_code_mode(self.mcp)

    async def tearDown(self):
        """Stop the sandbox's workers."""
        await self.stop_sandbox()
        self.mcp = None

    async def test_undo_stage_after_a_block_takes_back_all_calls_in_one_step(self):
        """`remix_undo_stage`, listed beside `execute`, takes back all of one block's changes in one step."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _append_block(list(_MODELS), _ingested_cube(project_url))

            # Act
            added = (await client.call_tool("execute", {"code": block})).data["added"]
            after_block = [await exists(client, prim) for prim in added]
            undone = (await client.call_tool("remix_undo_stage", {})).structured_content
            after_undo = [await exists(client, prim) for prim in added]

        # Assert
        self.assertEqual(after_block, [True, True])
        self.assertEqual(after_undo, [False, False])
        self.assertEqual(undone["steps_applied"], 1)

    async def test_a_block_that_tags_prims_is_one_undo_step(self):
        """One undo takes back a block's tag creation and prim assignments."""
        async with open_test_project(_TEST_PROJECT), fastmcp.Client(self.mcp) as client:
            # Arrange
            # Prepare one block that creates a tag, tags both models and reads the tag's members back.
            block = _TAG_THE_MODELS + _LIST_TAG_PRIMS

            # Act
            # Run the block; both models should be tagged.
            tagged = (await client.call_tool("execute", {"code": block})).data["prim_paths"]
            # Undo once: the whole block should be one step.
            undone = (await client.call_tool("remix_undo_stage", {})).structured_content
            # Read the tags again; the created tag should be gone.
            tags_after_undo = (await client.call_tool("execute", {"code": _LIST_TAGS})).data["tag_names"]

        # Assert
        # Both models were assigned, and one undo removed the tag and its assignments.
        self.assertCountEqual(tagged, _MODELS)
        self.assertEqual(undone["steps_applied"], 1)
        self.assertNotIn(_TAG_NAME, tags_after_undo)

    async def test_unassign_prims_from_tag_in_code_mode_returns_and_keeps_the_other_prim(self):
        """Taking one model out through the reflected DELETE tool returns and preserves the other member."""
        async with open_test_project(_TEST_PROJECT), fastmcp.Client(self.mcp) as client:
            # Arrange
            # Create a tag and tag both models through code mode.
            await client.call_tool("execute", {"code": _TAG_THE_MODELS})
            # Request only the first model for removal; the second should remain tagged.
            block = (
                "return await call_tool('remix_unassign_prims_from_tag', "
                f"{{'tag_name': {_TAG_NAME!r}, 'prim_paths': {[_MODELS[0]]!r}}})"
            )

            # Act
            # Send the removal through MCP, whose reflected DELETE route needs the prim_paths JSON body.
            unassigned = (await client.call_tool("execute", {"code": block})).data

        # Assert
        # The removal answers with only the second model, so the DELETE body reached the route.
        self.assertEqual(unassigned, {"prim_paths": [_MODELS[1]]})

    async def test_a_failed_block_takes_back_what_it_changed(self):
        """A block that raises is undone, so the model can fix the error and run the whole block again."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _append_block([_MODELS[0]], _ingested_cube(project_url)).replace(
                "return {'added': added}", "raise ValueError(f'stop after adding {added[0]}')"
            )

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            added = re.search(r"ValueError: stop after adding (\S+)", str(caught.exception)).group(1)
            exists_after = await exists(client, added)

        # Assert
        self.assertIn("was undone", str(caught.exception))
        self.assertFalse(exists_after)

    async def test_a_failed_block_is_undone_with_the_edits_made_outside_it(self):
        """A failed block's undo step takes in edits made elsewhere while it ran, and the error says they were undone."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _block_then([_MODELS[0]], _ingested_cube(project_url), f"{_HOLD}raise ValueError('stop here')")
            async with _held_block(client, block, entered, release) as running:
                # The block's own edit is in its step: edit the stage outside it while the block holds.
                omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path="/OutsideTheBlock")

                # Act
                release.set()
                with self.assertRaises(ToolError) as caught:
                    await running
            outside_kept = omni.usd.get_context().get_stage().GetPrimAtPath("/OutsideTheBlock").IsValid()

        # Assert
        self.assertFalse(outside_kept)
        self.assertIn("was undone, along with any edit made elsewhere while it ran", str(caught.exception))

    async def test_a_failed_block_that_changed_nothing_still_undoes_the_edits_made_outside_it(self):
        """A failed block's undo takes back its whole step, so an edit made elsewhere while it ran, which joined the
        step, is undone even when the block changed nothing itself."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT), fastmcp.Client(self.mcp) as client:
            # Arrange
            async with _held_block(client, f"{_HOLD}raise ValueError('stop')", entered, release) as running:
                omni.kit.commands.execute("CreatePrim", prim_type="Xform", prim_path="/OutsideTheBlock")

                # Act
                release.set()
                with self.assertRaises(ToolError) as caught:
                    await running
            outside_kept = omni.usd.get_context().get_stage().GetPrimAtPath("/OutsideTheBlock").IsValid()

        # Assert
        self.assertFalse(outside_kept)
        self.assertIn("was undone, along with any edit made elsewhere while it ran", str(caught.exception))

    async def test_a_block_whose_result_cannot_be_sent_back_is_undone(self):
        """A block whose result cannot be sent back fails like any other error, and is undone."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _append_block([_MODELS[0]], _ingested_cube(project_url)).replace(
                "return {'added': added}", "print(added[0])\nreturn {'raw': b'\\xff'}"
            )

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            added = str(caught.exception).split("Printed before the failure:\n")[1].strip()
            exists_after = await exists(client, added)

        # Assert
        self.assertIn("cannot be sent back", str(caught.exception))
        self.assertIn("was undone", str(caught.exception))
        self.assertFalse(exists_after)

    async def test_a_route_refusal_reaches_the_block_as_the_route_s_message(self):
        """A route's refusal reaches the block as the route's own message, without FastMCP's HTTP status line."""
        # Arrange
        missing = "/RootNode/meshes/mesh_0123456789ABCDEF/mesh"
        refusals = {
            f"does not exist in the current stage: {missing}": (
                f"return await call_tool('remix_get_prim_reference_file_paths', {{'prim_path': {missing!r}}})"
            ),
            # A check on the whole request names no field, so its message follows the failed call directly.
            "failed: Value error, The file path is invalid: missing.usda": (
                "return await call_tool('remix_append_prim_reference_file_path', "
                f"{{'prim_path': {_MODELS[0]!r}, 'asset_file_path': 'missing.usda'}})"
            ),
        }
        async with open_test_project(_TEST_PROJECT), fastmcp.Client(self.mcp) as client:
            for message, block in refusals.items():
                with self.subTest(message=message):
                    # Act
                    with self.assertRaises(ToolError) as caught:
                        await client.call_tool("execute", {"code": block})

                    # Assert
                    self.assertIn(message, str(caught.exception))
                    self.assertNotIn("HTTP error", str(caught.exception))

    async def test_code_mode_lists_direct_tools_and_describes_where_to_call_them(self):
        """List the direct tools and tell clients which tools a block can call."""
        # Arrange
        async with fastmcp.Client(remix_tools()) as flat:
            remix_names = [tool.name for tool in await flat.list_tools()]
        beside_execute = {"remix_undo_stage", "remix_redo_stage", "remix_apply_job", "remix_get_job"}

        async with fastmcp.Client(self.mcp) as client:
            # Act
            tools = {tool.name: tool for tool in await client.list_tools()}

        # Assert
        self.assertEqual(set(tools), {"search", "get_schema", "execute", *beside_execute})
        for name in remix_names:
            with self.subTest(tool=name):
                if name in beside_execute:
                    self.assertIn(f"`{name}`", tools["execute"].description)
                    # `get_job` is a prefix of `get_job_scheduler`, so match whole names only.
                    self.assertNotRegex(tools["search"].description, rf"\b{name.removeprefix('remix_')}\b")
                else:
                    self.assertIn(name.removeprefix("remix_"), tools["search"].description)

    async def test_a_tool_found_with_search_and_get_schema_runs_in_a_block(self):
        """A model finds a tool with `search`, reads its parameters with `get_schema`, then calls it in a block."""
        async with open_test_project(_TEST_PROJECT), fastmcp.Client(self.mcp) as client:
            # Act
            found = await client.call_tool("search", {"query": "ingested assets"})
            schema = await client.call_tool("get_schema", {"tools": ["remix_get_available_ingested_assets"]})
            listed = await client.call_tool(
                "execute",
                {"code": "return await call_tool('remix_get_available_ingested_assets', {'asset_type': 'models'})"},
            )

        # Assert
        self.assertIn("remix_get_available_ingested_assets", found.content[0].text)
        self.assertIn("asset_type", schema.content[0].text)
        self.assertTrue(any(path.endswith("cube.usda") for path in listed.data["file_paths"]))

    async def test_every_listed_description_fits_what_claude_code_keeps(self):
        """Every listed description fits in the 2,048 characters Claude Code keeps of a tool description."""
        # Arrange
        async with fastmcp.Client(self.mcp) as client:
            # Act
            tools = await client.list_tools()

        # Assert
        for tool in tools:
            with self.subTest(tool=tool.name):
                self.assertLessEqual(len(tool.description or ""), 2048)

    async def test_a_block_the_sandbox_stops_says_why_and_that_it_changed_nothing(self):
        """A block that fails before changing anything, sandbox stops included, says why and that nothing changed."""
        # Arrange
        blocks = {
            "PermissionError": 'return open("C:/Windows/win.ini").read()',
            "sleep limit exceeded": "import asyncio\nawait asyncio.gather(asyncio.sleep(6), asyncio.sleep(6))",
            "ValueError": 'value = int(\n    "abc"\n)\nreturn value',
        }

        async with fastmcp.Client(self.mcp) as client:
            for reason, code in blocks.items():
                with self.subTest(reason=reason):
                    # Act
                    with self.assertRaises(ToolError) as caught:
                        await client.call_tool("execute", {"code": code})

                    # Assert
                    self.assertIn(reason, str(caught.exception))
                    self.assertIn("changed nothing in the project", str(caught.exception))

    async def test_a_block_does_not_see_names_an_earlier_block_defined(self):
        """Each block runs in a fresh session, so names never carry over from an earlier block."""
        async with fastmcp.Client(self.mcp) as client:
            # Arrange
            await client.call_tool("execute", {"code": "leftover = 1\nreturn leftover"})

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": "return leftover"})

        # Assert
        self.assertIn("NameError", str(caught.exception))

    async def test_a_block_runs_after_a_block_hits_the_memory_limit(self):
        """A block that hits the memory limit leaves a worker the next block can run on."""
        async with fastmcp.Client(self.mcp) as client:
            # Arrange
            with self.assertRaises(ToolError) as caught:
                await client.call_tool(
                    "execute", {"code": "chunks = []\nwhile True:\n    chunks.append('x' * 1_000_000)"}
                )

            # Act
            result = await client.call_tool("execute", {"code": 'return await call_tool("remix_get_layer_types", {})'})

        # Assert
        self.assertIn("MemoryError", str(caught.exception))
        self.assertTrue(result.data["layer_types"])

    async def test_a_long_error_is_cut_and_still_says_what_became_of_the_changes(self):
        """An error over the cap is cut, and the report still says what became of the block's changes."""
        async with fastmcp.Client(self.mcp) as client:
            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": 'raise ValueError("x" * 50_000)'})

        # Assert
        self.assertLess(len(str(caught.exception)), 25_000)
        self.assertIn("changed nothing in the project", str(caught.exception))

    async def test_a_result_too_large_to_send_comes_back_without_any_of_it(self):
        """A result that is huge as JSON is refused before serializing, so none of it comes back."""
        # Arrange
        # Each is small in the sandbox and millions of characters as JSON: values reached many times, Monty hands over
        # as shared references.
        blocks = {
            "doubled lists": 'x = "a" * 1000\nfor _ in range(12):\n    x = [x, x]\nreturn x',
            "an exception": 'error = ValueError("a" * 100_000)\nreturn [error] * 64',
            "a time zone": (
                'import datetime\nzone = datetime.timezone(datetime.timedelta(0), "a" * 100_000)\nreturn [zone] * 64'
            ),
            "an instance holding namedtuples": (
                "from collections import namedtuple\n"
                'Row = namedtuple("a" * 100_000, "b")\n'
                "class Holder:\n"
                "    pass\n"
                "holder = Holder()\n"
                "holder.rows = [Row(1)] * 64\n"
                "return holder"
            ),
            "a large integer": "return [int('9' * 4_000)] * 8_192",
        }

        async with fastmcp.Client(self.mcp) as client:
            for name, code in blocks.items():
                with self.subTest(value=name):
                    # Act
                    result = await client.call_tool("execute", {"code": code})

                    # Assert
                    text = result.content[0].text
                    self.assertLess(len(text), 1_000)
                    self.assertNotIn("aaaa", text)
                    self.assertNotIn("9999", text)

    async def test_a_block_whose_output_is_cut_keeps_its_changes(self):
        """A block whose result and prints run over the cap keeps its changes, and the reply says not to rerun it."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _append_block([_MODELS[0]], _ingested_cube(project_url)).replace(
                "return {'added': added}", "print('p' * 30_000)\nreturn [added[0], 'r' * 30_000]"
            )

            # Act
            reply = (await client.call_tool("execute", {"code": block})).data
            kept_result, _, result_note = reply["return"].partition("\n[")
            kept_printed, _, printed_note = reply["printed"].partition("\n[")
            added = re.search(r"/RootNode/meshes/mesh_\w+/ref_[0-9a-f]{32}", kept_result).group(0)
            exists_after = await exists(client, added)

        # Assert
        self.assertEqual(len(kept_result), 20_000)
        self.assertIn("more result characters dropped", result_note)
        self.assertIn("do not run them again", result_note)
        self.assertEqual(kept_printed, "p" * 20_000)
        self.assertIn("more printed characters dropped", printed_note)
        self.assertTrue(exists_after)

    async def test_a_tool_name_that_is_not_short_text_is_refused_without_quoting_it(self):
        """A tool name that is not short text is refused without being quoted back."""
        # Arrange
        blocks = {
            "doubled lists": 'x = "a" * 1000\nfor _ in range(12):\n    x = [x, x]\nawait call_tool(x, {})',
            "a long string": 'await call_tool("a" * 100_000, {})',
        }

        async with fastmcp.Client(self.mcp) as client:
            for name, code in blocks.items():
                with self.subTest(name=name):
                    # Act
                    with self.assertRaises(ToolError) as caught:
                        await client.call_tool("execute", {"code": code})

                    # Assert
                    self.assertNotIn("aaaa", str(caught.exception))
                    self.assertIn("changed nothing in the project", str(caught.exception))

    async def test_refused_calls_use_up_the_call_limit(self):
        """Calls refused before they run still count toward the call limit."""
        # Arrange
        code = (
            'x = "a" * 1000\nfor _ in range(12):\n    x = [x, x]\n'
            "for _ in range(50):\n"
            "    try:\n"
            '        await call_tool("remix_get_layer_types", {"value": x})\n'
            "    except Exception:\n"
            "        pass\n"
            'return await call_tool("remix_get_layer_types", {})'
        )

        async with fastmcp.Client(self.mcp) as client:
            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": code})

        # Assert
        self.assertIn("call limit exceeded", str(caught.exception))

    async def test_a_block_does_not_run_inside_an_undo_group_opened_elsewhere(self):
        """A block refuses to run inside an undo group opened elsewhere, then runs once that group closes."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _append_block([_MODELS[0]], _ingested_cube(project_url))
            stack = omni.kit.undo.get_undo_stack()
            omni.kit.undo.begin_group()
            try:
                recorded_before = len(stack)

                # Act
                with self.assertRaises(ToolError) as caught:
                    await client.call_tool("execute", {"code": block})
                recorded_after = len(stack)
            finally:
                omni.kit.undo.end_group(remove_if_empty=True)
            added = (await client.call_tool("execute", {"code": block})).data["added"]
            added_after_the_group = await exists(client, added[0])

        # Assert
        self.assertIn("Nothing ran", str(caught.exception))
        self.assertEqual(recorded_after, recorded_before)
        self.assertTrue(added_after_the_group)

    async def test_execute_with_auto_save_on_saves_the_block_s_changes(self):
        """With auto-save on, a block's changes are saved, and the project's other dirty layers with them."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            root = omni.usd.get_context().get_stage().GetRootLayer()
            Sdf.CreatePrimInLayer(root, "/SavedAlongsideTheBlock")
            dirty_before = Setup("").has_dirty_layers()
            block = _append_block(list(_MODELS), _ingested_cube(project_url))

            # Act
            with _auto_save(True):
                added = (await client.call_tool("execute", {"code": block})).data["added"]

            # Assert
            self.assertTrue(dirty_before)
            self.assertEqual([_on_disk(layer, prim) for prim in added], [True, True])
            self.assertTrue(_on_disk(root, "/SavedAlongsideTheBlock"))
            self.assertFalse(Setup("").has_dirty_layers())

    async def test_execute_with_auto_save_on_that_changes_a_sublayer_also_writes_the_mod_layer(self):
        """With auto-save on, a block that changes only a sublayer of the mod layer also writes the mod layer, whose
        save the game watches to reload the mod."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            mod = _replacement_layer(project_url)
            sublayer = Sdf.Layer.FindOrOpen(mod.ComputeAbsolutePath(mod.subLayerPaths[0]))
            omni.usd.get_context().get_stage().SetEditTarget(sublayer)
            written_before = Path(mod.realPath).stat().st_mtime_ns
            block = _append_block([_MODELS[0]], _ingested_cube(project_url))

            # Act
            with _auto_save(True):
                added = (await client.call_tool("execute", {"code": block})).data["added"]
            for _ in range(5):
                await omni.kit.app.get_app().next_update_async()

            # Assert
            self.assertTrue(_on_disk(sublayer, added[0]))
            self.assertFalse(_on_disk(mod, added[0]))
            self.assertGreater(Path(mod.realPath).stat().st_mtime_ns, written_before)

    async def test_execute_with_auto_save_on_that_fails_saves_its_undo_too(self):
        """With auto-save on, each change a block makes is saved as it is made, and a block that then fails is undone
        and saved again, so the file loses its changes."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            written_before = Path(layer.realPath).stat().st_mtime_ns
            block = _block_then(
                [_MODELS[0]], _ingested_cube(project_url), f"print(added[0])\n{_HOLD}raise ValueError('stop')"
            )
            with _auto_save(True):
                async with _held_block(client, block, entered, release) as running:
                    written_while_running = Path(layer.realPath).stat().st_mtime_ns != written_before

                    # Act
                    release.set()
                    with self.assertRaises(ToolError) as caught:
                        await running
            added = str(caught.exception).split("Printed before the failure:\n")[1].strip()

            # Assert
            self.assertTrue(written_while_running)
            self.assertIn("and the project was saved again", str(caught.exception))
            self.assertFalse(_on_disk(layer, added))

    async def test_a_failed_block_s_tag_edits_are_undone_in_the_project_file_too(self):
        """A failed block's root-layer tag edits are undone and saved with another layer as the edit target."""
        # Hold after tagging so the saved tag can be inspected before the block fails.
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            # Use replacements as the edit target; tags should still be saved in the project's root layer.
            _replacement_layer(project_url)
            root = omni.usd.get_context().get_stage().GetRootLayer()
            block = f"{_TAG_THE_MODELS}{_HOLD}raise ValueError('stop after tagging')"

            # Run with auto-save on; the tag must reach the project file before testing its rollback.
            with _auto_save(True):
                async with _held_block(client, block, entered, release) as running:
                    saved_while_held = _on_disk(root, "/CustomTags")

                    # Act
                    # Let the block fail; its tag edits should be undone and the project saved again.
                    release.set()
                    with self.assertRaises(ToolError) as caught:
                        await running
            # Read tags through code mode; the failed block's tag should no longer exist.
            tags_after_failure = (await client.call_tool("execute", {"code": _LIST_TAGS})).data["tag_names"]

            # Assert
            self.assertTrue(saved_while_held)
            # The error reports rollback, and the tag is absent both from the stage and from the project file.
            self.assertIn("ValueError: stop after tagging", str(caught.exception))
            self.assertIn("was undone", str(caught.exception))
            self.assertNotIn(_TAG_NAME, tags_after_failure)
            self.assertFalse(_on_disk(root, "/CustomTags"))

    async def test_execute_that_creates_a_layer_then_fails_removes_its_file_so_the_block_can_run_again(self):
        """A failed block's undo also removes the layer file it created, even once the block saved changes to it, so
        running the block again creates it."""
        for saved in (False, True):
            with self.subTest(title=f"saved={saved}"):
                async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
                    # Arrange
                    layer = _replacement_layer(project_url)
                    path = Path(layer.realPath).parent / "new_layer.usda"
                    request = {"layer_path": str(path), "parent_layer_id": layer.realPath, "set_edit_target": True}
                    create = f"await call_tool('remix_create_layer', {request!r})\n"
                    # The block's own save rewrites the file it created.
                    save_the_new_layer = f"await call_tool('remix_save_layer', {{'layer_id': {str(path)!r}}})\n"
                    edit_and_save = (
                        _block_then([_MODELS[0]], _ingested_cube(project_url), save_the_new_layer) if saved else ""
                    )

                    # Act
                    with self.assertRaises(ToolError):
                        await client.call_tool("execute", {"code": f"{create}{edit_and_save}raise ValueError('stop')"})
                    left_after_the_failure = path.exists()
                    await client.call_tool("execute", {"code": f"{create}return 1"})

                    # Assert
                    self.assertFalse(left_after_the_failure)
                    self.assertIn("./new_layer.usda", list(layer.subLayerPaths))

    async def test_execute_that_creates_a_layer_inside_its_own_new_layer_then_fails_removes_both_files(self):
        """With auto-save off, a failed block that created a layer and then one inside it removes both files: the first
        is not saved back as a changed parent, even while something still holds it, as the Remix window's layer tree
        does."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            outer = Path(layer.realPath).parent / "outer.usda"
            inner = Path(layer.realPath).parent / "inner.usda"
            create_outer = {"layer_path": str(outer), "parent_layer_id": layer.realPath}
            create_inner = {"layer_path": str(inner), "parent_layer_id": str(outer)}
            block = (
                f"await call_tool('remix_create_layer', {create_outer!r})\n"
                f"await call_tool('remix_create_layer', {create_inner!r})\n"
                f"{_HOLD}raise ValueError('stop')"
            )

            # Act
            with _auto_save(False):
                async with _held_block(client, block, entered, release) as running:
                    held = Sdf.Layer.Find(str(outer))
                    release.set()
                    with self.assertRaises(ToolError) as caught:
                        await running
            left = sorted(path.name for path in (outer, inner) if path.exists())

        # Assert
        self.assertIsNotNone(held)
        self.assertEqual(left, [])
        self.assertNotIn("again failed", str(caught.exception))

    async def test_execute_whose_new_layer_cannot_be_saved_removes_its_file_so_the_block_can_run_again(self):
        """With auto-save on, a block whose layer creation succeeds but whose save then fails is undone and removes
        the new file, so running the block again creates it."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            path = Path(layer.realPath).parent / "new_layer.usda"
            request = {"layer_path": str(path), "parent_layer_id": layer.realPath}
            block = f"await call_tool('remix_create_layer', {request!r})\nreturn 1"
            root = omni.usd.get_context().get_stage().GetRootLayer()
            # An unsaved change in a file that cannot be written fails the save that follows the creation.
            root.customLayerData = {**root.customLayerData, "unsaved_change": True}
            os.chmod(root.realPath, stat.S_IREAD)
            try:
                with _auto_save(True):
                    # Act
                    with self.assertRaises(ToolError) as caught:
                        await client.call_tool("execute", {"code": block})
                    left_after_the_failure = path.exists()
                    os.chmod(root.realPath, stat.S_IREAD | stat.S_IWRITE)
                    await client.call_tool("execute", {"code": block})
            finally:
                os.chmod(root.realPath, stat.S_IREAD | stat.S_IWRITE)

            # Assert
            self.assertIn("The change was applied, but saving the project failed", str(caught.exception))
            self.assertFalse(left_after_the_failure)
            self.assertIn("./new_layer.usda", list(layer.subLayerPaths))

    async def test_execute_whose_layer_creation_is_refused_keeps_the_file_another_client_wrote(self):
        """A layer creation refused because another client wrote the file after the block looked for it leaves that
        file in place when the block is undone."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            path = Path(layer.realPath).parent / "new_layer.usda"
            request = {"layer_path": str(path), "parent_layer_id": layer.realPath}
            # The append gives the block a step to undo: a failed block removes the files it created once it is undone.
            block = _block_then(
                [_MODELS[0]],
                _ingested_cube(project_url),
                f"await call_tool('remix_create_layer', {request!r})\nreturn 1",
            )
            check_the_path = LayerManagerValidators.can_create_layer

            def another_client_writes_it(layer_path, create_or_insert):
                path.write_text("#usda 1.0\n", encoding="utf-8")
                return check_the_path(layer_path, create_or_insert)

            # Act
            with (
                patch.object(LayerManagerValidators, "can_create_layer", side_effect=another_client_writes_it),
                self.assertRaises(ToolError) as caught,
            ):
                await client.call_tool("execute", {"code": block})

            # Assert
            self.assertIn("A file already exists", str(caught.exception))
            self.assertIn("was undone", str(caught.exception))
            self.assertTrue(path.exists())

    async def test_execute_save_reaches_the_file_before_the_block_ends(self):
        """`remix_save_layer` writes the layer at once, while the block still runs, with auto-save off too."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            written_before = Path(layer.realPath).stat().st_mtime_ns
            block = _block_then(
                [_MODELS[0]], _ingested_cube(project_url), f"{_SAVE_THE_EDIT_TARGET}{_HOLD}return {{'added': added}}"
            )
            with _auto_save(False):
                async with _held_block(client, block, entered, release) as running:
                    # Act
                    written_while_running = Path(layer.realPath).stat().st_mtime_ns != written_before
                    release.set()
                    added = (await running).data["added"]

            # Assert
            self.assertTrue(written_while_running)
            self.assertTrue(_on_disk(layer, added[0]))

    async def test_execute_that_fails_after_creating_a_typed_layer_saves_the_mod_layer_again(self):
        """Creating a layer with a type writes it into the mod layer's sublayers on disk, auto-save on or off: the
        Toolkit saves the mod layer then. A block that then fails removes the new file and saves the mod layer again
        without it."""
        entered, release = _add_hold_tool(self.mcp)
        for auto_save in (True, False):
            with self.subTest(title=f"auto_save={auto_save}"):
                entered.clear()
                release.clear()
                async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
                    # Arrange
                    mod = _replacement_layer(project_url)
                    path = Path(mod.realPath).parent / "typed_layer.usda"
                    request = {"layer_path": str(path), "layer_type": "replacement", "parent_layer_id": mod.realPath}
                    block = f"await call_tool('remix_create_layer', {request!r})\n{_HOLD}raise ValueError('stop')"
                    with _auto_save(auto_save):
                        async with _held_block(client, block, entered, release) as running:
                            for _ in range(5):
                                await omni.kit.app.get_app().next_update_async()
                            on_disk_while_running = Sdf.Layer.OpenAsAnonymous(mod.realPath)
                            listed_while_running = "./typed_layer.usda" in list(on_disk_while_running.subLayerPaths)

                            # Act
                            release.set()
                            with self.assertRaises(ToolError) as caught:
                                await running
                    on_disk = Sdf.Layer.OpenAsAnonymous(mod.realPath)

                    # Assert
                    self.assertTrue(listed_while_running)
                    self.assertIn("was undone", str(caught.exception))
                    self.assertNotIn("./typed_layer.usda", list(on_disk.subLayerPaths))
                    self.assertFalse(path.exists())

    async def test_execute_with_auto_save_off_saves_only_the_layer_a_block_saves(self):
        """With auto-save off, a block writes only the layer it asks to save."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            root = omni.usd.get_context().get_stage().GetRootLayer()
            Sdf.CreatePrimInLayer(root, "/UnrelatedUnsaved")
            dirty_before = Setup("").has_dirty_layers()
            block = _block_then(
                [_MODELS[0]], _ingested_cube(project_url), f"{_SAVE_THE_EDIT_TARGET}return {{'added': added}}"
            )

            # Act
            with _auto_save(False):
                added = (await client.call_tool("execute", {"code": block})).data["added"]

            # Assert
            self.assertTrue(dirty_before)
            self.assertTrue(_on_disk(layer, added[0]))
            self.assertFalse(_on_disk(root, "/UnrelatedUnsaved"))

    async def test_execute_with_auto_save_off_that_fails_after_a_save_names_the_layer_it_saved(self):
        """With auto-save off, a block that saves and then fails is undone in the project, and the error names the
        layer it saved, whose file keeps the change until it is saved again."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            block = _block_then(
                [_MODELS[0]],
                _ingested_cube(project_url),
                f"{_SAVE_THE_EDIT_TARGET}print(added[0])\nraise ValueError('stop after saving')",
            )

            # Act
            with _auto_save(False), self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            added = str(caught.exception).split("Printed before the failure:\n")[1].strip()
            kept_in_the_project = await exists(client, added)

            # Assert
            self.assertIn("keep its changes on disk until they are saved again", str(caught.exception))
            self.assertIn(Path(layer.realPath).name, str(caught.exception))
            self.assertFalse(kept_in_the_project)
            self.assertTrue(_on_disk(layer, added))

    async def test_execute_whose_save_fails_is_undone_and_says_the_save_failed(self):
        """With auto-save on, a call whose save fails fails the block, which is undone, and the error says the project
        could not be saved again either."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            stage = omni.usd.get_context().get_stage()
            # The block writes to a sublayer of the mod layer, whose file cannot be written. The mod layer stays writable
            # for its resave, which a save of another layer sets off.
            mod = _replacement_layer(project_url)
            sublayer = Sdf.Layer.FindOrOpen(mod.ComputeAbsolutePath(mod.subLayerPaths[0]))
            stage.SetEditTarget(sublayer)
            # The append puts the reference on a new child of the model's parent.
            model = stage.GetPrimAtPath(_MODELS[0]).GetParent()
            children_before = list(model.GetChildrenNames())
            block = _append_block([_MODELS[0]], _ingested_cube(project_url))
            os.chmod(sublayer.realPath, stat.S_IREAD)
            try:
                # Act
                with _auto_save(True), self.assertRaises(ToolError) as caught:
                    await client.call_tool("execute", {"code": block})
            finally:
                os.chmod(sublayer.realPath, stat.S_IREAD | stat.S_IWRITE)
            children_after = list(model.GetChildrenNames())

        # Assert
        self.assertIn("The change was applied, but saving the project failed", str(caught.exception))
        self.assertIn("saving the project again failed", str(caught.exception))
        self.assertEqual(children_after, children_before)

    async def test_execute_description_follows_the_auto_save_setting_without_a_restart(self):
        """The `execute` description says whether changes save on their own, within the 2,048 cap, and a change to the
        setting reaches the next tool list while code mode runs."""
        sentences = {
            True: "Each change saves the project as it is made",
            False: "a failed block's undo does not take back its saves",
        }
        descriptions = {}
        mcp = remix_tools()
        stop_sandbox = enable_code_mode(mcp)
        try:
            async with fastmcp.Client(mcp) as client:
                for auto_save in (False, True):
                    # Act
                    with _auto_save(auto_save):
                        tools = await client.list_tools()
                    descriptions[auto_save] = next(tool for tool in tools if tool.name == "execute").description
        finally:
            await stop_sandbox()

        # Assert
        for auto_save, description in descriptions.items():
            with self.subTest(title=f"auto_save={auto_save}"):
                self.assertIn(sentences[auto_save], description)
                self.assertNotIn(sentences[not auto_save], description)
                self.assertLessEqual(len(description), 2048)

    async def test_undo_stage_called_from_a_block_is_refused_and_the_block_is_undone(self):
        """A block cannot call `remix_undo_stage`: the call fails, and the failed block is undone as a whole."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _block_then(
                [_MODELS[0]], _ingested_cube(project_url), "print(added[0])\nawait call_tool('remix_undo_stage', {})"
            )

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            added = str(caught.exception).split("Printed before the failure:\n")[1].strip()
            exists_after = await exists(client, added)

        # Assert
        self.assertIn("runs on its own", str(caught.exception))
        self.assertIn("was undone", str(caught.exception))
        self.assertFalse(exists_after)

    async def test_get_job_from_a_block_requires_a_direct_call(self):
        """Refuse a job wait inside `execute` before it reaches the queue."""
        # Use a valid job ID format and a wait time the job route accepts.
        block = (
            "return await call_tool('remix_get_job', "
            "{'job_id': '00000000-0000-0000-0000-000000000000', 'wait_seconds': 60})"
        )
        # Check that code mode refuses the call rather than returning a job lookup error.
        async with fastmcp.Client(self.mcp) as client:
            with self.assertRaisesRegex(ToolError, "remix_get_job runs on its own, not inside a block"):
                await client.call_tool("execute", {"code": block})

    async def test_undo_stage_sent_while_a_block_runs_is_refused_and_keeps_the_block_s_step(self):
        """An undo another client sends while a block runs is refused, as the Remix window's Ctrl+Z is, so it cannot
        take back part of the block."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            block = _block_then([_MODELS[0]], _ingested_cube(project_url), f"{_HOLD}return {{'added': added}}")
            async with _held_block(client, block, entered, release) as running:
                # Act
                with self.assertRaises(ToolError) as caught:
                    await client.call_tool("remix_undo_stage", {})
                release.set()
                added = (await running).data["added"]
            kept = await exists(client, added[0])

        # Assert
        self.assertIn("A multi-step edit is running", str(caught.exception))
        self.assertTrue(kept)

    async def test_a_block_whose_step_a_tool_undid_stops_at_its_next_call_and_says_it_was_undone(self):
        """A tool that rolls back its own failed change with Kit's undo takes back the block's whole open step: the
        block stops at its next call, even when it caught the tool's error, says it was undone, and leaves nothing for
        redo to put back half of."""
        _add_tool_that_undoes_its_own_change(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            asset = _ingested_cube(project_url)
            # The append puts the reference on a new child of the model's parent.
            second_model = omni.usd.get_context().get_stage().GetPrimAtPath(_MODELS[1]).GetParent()
            children_before = list(second_model.GetChildrenNames())
            ending = (
                "print(added[0])\n"
                "try:\n    await call_tool('rolls_itself_back', {})\nexcept Exception:\n    pass\n"
                "await call_tool('remix_append_prim_reference_file_path', "
                f"{{'prim_path': {_MODELS[1]!r}, 'asset_file_path': {asset!r}, 'force': True}})\n"
                "return 1"
            )
            block = _block_then([_MODELS[0]], asset, ending)

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            added = str(caught.exception).split("Printed before the failure:\n")[1].strip()
            first_kept = await exists(client, added)
            children_after = list(second_model.GetChildrenNames())
            redo_after = len(omni.kit.undo.get_redo_stack())

        # Assert
        self.assertIn("took back the block's undo step, so the block stopped", str(caught.exception))
        self.assertIn("was undone", str(caught.exception))
        self.assertFalse(first_kept)
        self.assertEqual(children_after, children_before)
        self.assertEqual(redo_after, 0)

    async def test_a_block_whose_step_a_tool_undid_after_its_last_call_fails_and_removes_its_new_layer_file(self):
        """A block that catches a tool's own rollback in its last call and returns still fails: its step was taken
        back, so it says it was undone, and the layer file it created is removed so that it can run again."""
        _add_tool_that_undoes_its_own_change(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            path = Path(layer.realPath).parent / "new_layer.usda"
            request = {"layer_path": str(path), "parent_layer_id": layer.realPath}
            block = (
                f"await call_tool('remix_create_layer', {request!r})\n"
                "try:\n    await call_tool('rolls_itself_back', {})\nexcept Exception:\n    pass\n"
                "return 1"
            )

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            left_after_the_failure = path.exists()

        # Assert
        self.assertIn("took back the block's undo step, so the block stopped", str(caught.exception))
        self.assertIn("was undone", str(caught.exception))
        self.assertFalse(left_after_the_failure)

    async def test_a_failed_block_that_closed_the_project_says_it_could_not_be_undone(self):
        """Closing a project clears the undo history, so a block that closed one and then failed says it could not be
        undone, instead of claiming an undo."""
        async with open_test_project(_TEST_PROJECT), fastmcp.Client(self.mcp) as client:
            # Arrange
            block = "await call_tool('remix_close_project', {'force': True})\nraise ValueError('stop')"

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})

        # Assert
        self.assertIn("so it could not be undone", str(caught.exception))
        self.assertNotIn("was undone", str(caught.exception))

    async def test_execute_while_another_block_runs_is_refused_with_nothing_run(self):
        """A block sent while another runs fails at once, with nothing of it run."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            _replacement_layer(project_url)
            # The append puts the reference on a new child of the model's parent.
            model = omni.usd.get_context().get_stage().GetPrimAtPath(_MODELS[1]).GetParent()
            children_before = list(model.GetChildrenNames())
            block = _append_block([_MODELS[1]], _ingested_cube(project_url))
            async with _held_block(client, f"{_HOLD}return 1", entered, release):
                # Act
                with self.assertRaises(ToolError) as caught:
                    await client.call_tool("execute", {"code": block})
            children_after = list(model.GetChildrenNames())

        # Assert
        self.assertIn("Another block is running", str(caught.exception))
        self.assertEqual(children_after, children_before)

    async def test_a_cancelled_block_is_undone_and_its_new_layer_file_removed(self):
        """A block cancelled after creating a layer is undone, and the layer's file is removed with it."""
        entered, release = _add_hold_tool(self.mcp)
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            layer = _replacement_layer(project_url)
            path = Path(layer.realPath).parent / "cancelled_layer.usda"
            request = {"layer_path": str(path), "parent_layer_id": layer.realPath}
            block = f"await call_tool('remix_create_layer', {request!r})\n{_HOLD}return 1"
            async with _held_block(client, block, entered, release) as running:
                created_while_held = path.exists()

                # Act
                running.cancel()
                release.set()
                await _until_no_block_runs()
            file_left = path.exists()
            sublayers_left = list(layer.subLayerPaths)

        # Assert
        self.assertTrue(created_while_held)
        self.assertFalse(file_left)
        self.assertNotIn("./cancelled_layer.usda", sublayers_left)

    async def test_execute_that_fails_after_giving_its_new_layer_a_type_still_removes_its_file(self):
        """A layer file a block created and then wrote again, by inserting it elsewhere with a type, is still the
        block's: a failed block's undo removes it, so running the block again works."""
        async with open_test_project(_TEST_PROJECT) as project_url, fastmcp.Client(self.mcp) as client:
            # Arrange
            mod = _replacement_layer(project_url)
            path = Path(mod.realPath).parent / "retyped_layer.usda"
            create = {"layer_path": str(path), "parent_layer_id": mod.realPath}
            insert_with_a_type = {
                "layer_path": str(path),
                "parent_layer_id": mod.ComputeAbsolutePath(mod.subLayerPaths[0]),
                "create_or_insert": False,
                "layer_type": "replacement",
            }
            block = (
                f"await call_tool('remix_create_layer', {create!r})\n"
                f"await call_tool('remix_create_layer', {insert_with_a_type!r})\n"
                "raise ValueError('stop after inserting it again')"
            )

            # Act
            with self.assertRaises(ToolError) as caught:
                await client.call_tool("execute", {"code": block})
            file_left = path.exists()

        # Assert
        self.assertIn("stop after inserting it again", str(caught.exception))
        self.assertFalse(file_left)
