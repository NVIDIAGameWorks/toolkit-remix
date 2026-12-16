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

# The real Kit app, the real mounted routers, the real fastmcp conversion. The unit suite checks the
# route maps against synthetic paths; only this file catches one that is internally valid but wrong
# about the app it points at.

import json
import re

import fastmcp
import omni.kit.test
from fastmcp.exceptions import ToolError
from lightspeed.trex.mcp.core import MCPCoreExtension, get_mcp_instance
from lightspeed.trex.mcp.core.mcp import MCPCore
from omni.flux.utils.tests.context_managers import open_test_project
from omni.services.core import main

from .helpers import remix_tools, skills_dir

# Prefixes a capability serves. A new one is expected and fine; what the tests below assert is that
# the manifest matches the spec, not that this tuple is complete.
_CAPABILITY_PREFIXES = ("/stagecraft/", "/ingestcraft/")

# fastmcp names a tool after the route's operationId, and `mount` prepends the namespace.
_TOOL_NAMESPACE = "remix_"

# The tools that ask the running game instead of a route, so the spec does not list them.
_RUNTIME_TOOLS = frozenset({"get_meshes_in_view"})

_HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "options", "head", "trace"})


def _operation_ids(spec: dict, *, under_capability: bool, deprecated: bool | None = None) -> set[str]:
    """Every operationId the live app declares, split by whether it belongs to a capability, and by whether it is
    deprecated when `deprecated` is given."""
    found = set()
    for path, path_item in spec["paths"].items():
        if path.startswith(_CAPABILITY_PREFIXES) is not under_capability:
            continue
        for method, operation in path_item.items():
            if method.lower() not in _HTTP_METHODS or "operationId" not in operation:
                continue
            if deprecated is None or bool(operation.get("deprecated")) is deprecated:
                found.add(operation["operationId"])
    return found


class TestMCPManifest(omni.kit.test.AsyncTestCase):
    async def setUp(self):
        # from_fastapi walks the app's OpenAPI spec, so this is the conversion MCPCore runs at
        # startup, against the routers this test app actually mounted.
        self.spec = main.get_app().openapi()
        self.mcp = remix_tools()

    async def tearDown(self):
        self.mcp = None
        self.spec = None

    async def __tool_operation_ids(self) -> set[str]:
        return {tool.name.removeprefix(_TOOL_NAMESPACE) for tool in await self.mcp.list_tools()}

    async def test_manifest_matches_the_capability_operations_in_the_spec(self):
        # Both directions, derived from the running app: a dropped operation and a leaked one
        # are the same assertion, and neither can be papered over by updating a fixture.
        # Arrange
        expected = _operation_ids(self.spec, under_capability=True, deprecated=False)

        # Act
        served = await self.__tool_operation_ids()

        # Assert
        self.assertTrue(expected, "the test app mounted no capability routes to check against")
        self.assertEqual(served, expected | _RUNTIME_TOOLS)

    async def test_import_tool_advertises_required_items_and_optional_output_directory(self):
        """Expose the import request body as tool arguments."""
        # List the tools through an MCP client and find the asset import operation.
        async with fastmcp.Client(self.mcp) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
        # Clients must supply a list of items, but can use the default destination.
        schema = tools["remix_import_assets"].input_schema
        self.assertEqual(set(schema["required"]), {"items"})
        self.assertIn("output_directory", schema["properties"])

    async def test_get_job_tool_advertises_required_job_id_and_optional_wait_seconds(self):
        """Expose the job ID and wait time to MCP clients that follow jobs."""
        # List the tools through an MCP client and find the job status operation.
        async with fastmcp.Client(self.mcp) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
        # Clients must give the job ID but can omit the wait time for an immediate read.
        schema = tools["remix_get_job"].input_schema
        self.assertEqual(set(schema["required"]), {"job_id"})
        self.assertIn("wait_seconds", schema["properties"])

    async def test_import_tool_without_items_reports_http_422(self):
        """Report the REST validation error when the import list is absent."""
        # Supply a destination but omit items. The request must fail before a job can enter the queue.
        async with fastmcp.Client(self.mcp) as client:
            with self.assertRaisesRegex(ToolError, r"HTTP error 422\b.*'items'"):
                await client.call_tool("remix_import_assets", {"output_directory": "."})

    async def test_every_tool_schema_resolves_its_own_refs(self):
        """Keep every `$ref` inside the tool schema that uses it (GitHub rtx-remix#1097)."""
        # llama.cpp rejects the whole tool list over one unresolvable ref, and the MCP client fails any call to a
        # tool whose output schema has one.
        async with fastmcp.Client(self.mcp) as client:
            tools = await client.list_tools()
        dangling = {
            f"{tool.name}: {ref}"
            for tool in tools
            for schema in (tool.input_schema, tool.output_schema or {})
            for ref in re.findall(r'"\$ref": "([^"]*)"', json.dumps(schema))
            if ref.removeprefix("#/$defs/") not in schema.get("$defs", {})
        }
        self.assertEqual(dangling, set())

    async def test_get_layers_ignores_unknown_arguments_and_matches_the_output_schema(self):
        """Return a real layer stack through a client that checks results against `outputSchema`."""
        # The MCP client fails the call when the result does not match the output schema or the schema has a
        # `$ref` it cannot resolve. Only a non-empty stack reaches the layer schema. The unknown argument must be
        # dropped quietly: a warning goes to stderr, which Kit reports as `[Error]` and fails this run over.
        # Arrange
        async with open_test_project("usd/project_example/combined.usda", ext_name="lightspeed.trex.app.resources"):
            # Act
            async with fastmcp.Client(self.mcp) as client:
                result = await client.call_tool("remix_get_layers", {"unknown_argument": True})

        # Assert
        self.assertTrue(result.structured_content["layers"])

    async def test_no_operation_outside_a_capability_reaches_the_manifest(self):
        # Same guarantee as above, stated so the failure names the leak. These are the transport's
        # health, readiness and asyncapi endpoints: useless to a model, and their arrival is silent.
        # Arrange
        outside = _operation_ids(self.spec, under_capability=False)

        # Act
        served = await self.__tool_operation_ids()

        # Assert
        self.assertEqual(served & outside, set())

    async def test_no_deprecated_operation_reaches_the_manifest(self):
        # A deprecated route stays for REST clients; agents only get the route that replaces it.
        # Arrange
        deprecated = _operation_ids(self.spec, under_capability=True, deprecated=True)

        # Act
        served = await self.__tool_operation_ids()

        # Assert
        self.assertTrue(deprecated, "the test app mounted no deprecated routes to check against")
        # Version 2.0 endpoints replace these; the older versions stay for REST clients, renamed with their version.
        # The IngestCraft schema route has no replacement and stays only for the IngestCraft window.
        self.assertLessEqual(
            {
                "override_textures_v1_0",
                "set_selection_in_path_v1_0",
                "ingest_model_asset_v1_0",
                "ingest_material_asset_v1_0",
                "update_ingestion_schema",
            },
            deprecated,
        )
        self.assertEqual(served & deprecated, set())

    async def test_read_operations_are_tools_rather_than_resources(self):
        # A model cannot call a resource, so every capability GET must be served as a tool.
        # Arrange
        reads = {
            operation["operationId"]
            for path, path_item in self.spec["paths"].items()
            if path.startswith(_CAPABILITY_PREFIXES)
            for method, operation in path_item.items()
            if method.lower() == "get" and "operationId" in operation
        }

        # Act
        served = await self.__tool_operation_ids()

        # Assert
        self.assertTrue(reads, "the test app mounted no GET routes to check against")
        self.assertEqual(reads - served, set(), "GET operations missing from the tool manifest")

    async def test_the_skills_name_only_tools_the_server_lists(self):
        """A model calls the tools a skill names, so a name the server does not list fails its first call."""
        # Arrange
        named = {}
        for skill in sorted(path for path in skills_dir().iterdir() if (path / "SKILL.md").is_file()):
            evals = skill / "evals"
            files = [skill / "SKILL.md", *(skill / "references").glob("*.md"), evals / "EVAL.md", evals / "evals.json"]
            named[skill.name] = {
                name
                for file in files
                if file.is_file()
                for name in re.findall(r"\bremix_\w+", file.read_text(encoding="utf-8"))
            }

        # Act
        listed = {tool.name for tool in await remix_tools().list_tools()}

        # Assert
        self.assertIn("rtx-remix-modding", named, "the build links in no modding skill to check")
        for skill, names in named.items():
            with self.subTest(skill=skill):
                self.assertTrue(names, f"{skill} names no tool to check")
                self.assertEqual(names - listed, set())

    async def test_a_client_receives_server_instructions_that_name_only_tools_the_server_lists(self):
        """A connecting client's model reads the server instructions and calls the tools they name."""
        # Start the extension as Kit does. It keeps the server the app started, or starts one when an earlier test
        # stopped it; only a server started here is stopped afterwards.
        started_here = get_mcp_instance() is None
        extension = MCPCoreExtension()
        extension.on_startup("lightspeed.trex.mcp.core")
        try:
            # A client that connects to that server receives non-empty instructions.
            async with fastmcp.Client(get_mcp_instance()) as client:
                instructions = client.instructions
            self.assertTrue(instructions, "the server sent no instructions")

            # Every `remix_*` tool the instructions name is one the server lists, so a call to it can succeed.
            named = set(re.findall(r"\bremix_\w+", instructions))
            listed = {tool.name for tool in await remix_tools().list_tools()}
            self.assertTrue(named, "the server instructions name no tool to check")
            self.assertEqual(named - listed, set())
        finally:
            if started_here:
                extension.on_shutdown()
                shutdown_task = MCPCore.shutdown()
                if shutdown_task is not None:
                    await shutdown_task
