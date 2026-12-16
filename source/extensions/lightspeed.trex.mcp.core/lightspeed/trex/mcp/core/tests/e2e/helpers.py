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

__all__ = ["exists", "remix_tools", "skills_dir"]

from pathlib import Path

import carb.tokens
import fastmcp
from fastmcp.exceptions import ToolError
from lightspeed.trex.mcp.core.mcp import MCPCore
from omni.services.core import main


def skills_dir() -> Path:
    """The folder of the agent skills, which the build links in beside the Kit folder."""
    return Path(carb.tokens.get_tokens_interface().resolve("${kit}")).parent / "skills"


def remix_tools() -> fastmcp.FastMCP:
    """A server with the tools `MCPCore` mounts: one per route this test app serves, plus the runtime tools."""
    mcp = fastmcp.FastMCP("test")
    mcp.mount(MCPCore.build_remix_tools(main.get_app()), namespace="remix")
    return mcp


async def exists(client: fastmcp.Client, prim: str) -> bool:
    """Whether `prim` is on the stage: the reference route refuses a path the stage does not have."""
    try:
        await client.call_tool("remix_get_prim_reference_file_paths", {"prim_path": prim})
    except ToolError as error:
        if "does not exist" in str(error):
            return False
        raise
    return True
