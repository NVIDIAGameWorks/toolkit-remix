"""
* SPDX-FileCopyrightText: Copyright (c) 2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

import carb
import omni.ext
import omni.kit.app
from carb.eventdispatcher import Event, ObserverGuard, get_eventdispatcher
from fastmcp import FastMCP

from .mcp import MCPCore

__all__ = ["MCPCoreExtension", "get_mcp_instance"]

_instance: FastMCP | None = None

# What no tool description says: what the server drives, what "project" means and how the tools fit together. It must
# hold whether code mode and the routes' auto-save are on or off, since a client reads it once, when it connects.
_INSTRUCTIONS = """This server controls the running RTX Remix Toolkit, the app for remastering classic DirectX 8 and 9 \
games with RTX. Its tools read and change the Remix project open in the Toolkit, not the files of a working directory \
or a code repository.

Every Remix tool is named `remix_<name>`. When the server lists `search`, `get_schema` and `execute`, most `remix_*` \
tools are not listed: `search` finds them, `get_schema` gives a tool's parameters, and `execute` runs Python that calls \
them.

"The project" means the Remix project loaded in the Toolkit. Before answering about the project or its scene, check \
what is loaded with `remix_get_loaded_project`, which fails when no project is open. `remix_get_recent_projects` lists \
the projects opened recently, and `remix_open_project` opens one by its path.

The running game shows only saved changes. Save them with `remix_save_layer`, unless the `execute` description says \
changes save on their own."""


def get_mcp_instance() -> FastMCP | None:
    """Return the MCP server instance when it has been initialized."""
    return _instance


class MCPCoreExtension(omni.ext.IExt):
    """Manage MCP server initialization during the Kit application lifecycle."""

    def __init__(self) -> None:
        """Initialize the extension lifecycle state."""
        super().__init__()
        self._app_ready_subscription: ObserverGuard | None = None
        self._is_shutdown: bool = False

    def on_startup(self, _ext_id: str) -> None:
        """Start the MCP server when the Kit application is ready."""
        carb.log_info("[lightspeed.trex.mcp.core] Startup")
        self._is_shutdown = False

        app = omni.kit.app.get_app()
        if app.is_app_ready():
            self._start_mcp_server()
            return

        self._app_ready_subscription = get_eventdispatcher().observe_event(
            event_name=omni.kit.app.GLOBAL_EVENT_APP_READY,
            on_event=self._on_app_ready,
            observer_name="lightspeed.trex.mcp.core:MCPCoreExtension._on_app_ready",
        )

    def on_shutdown(self) -> None:
        """Release lifecycle resources as the extension shuts down."""
        carb.log_info("[lightspeed.trex.mcp.core] Shutdown")
        self._is_shutdown = True
        self._app_ready_subscription = None
        MCPCore.shutdown()

        global _instance
        _instance = None

    def _on_app_ready(self, _event: Event) -> None:
        """Initialize the MCP server after Kit dispatches its ready event."""
        self._app_ready_subscription = None
        if self._is_shutdown:
            return
        self._start_mcp_server()

    def _start_mcp_server(self) -> None:
        """Initialize the MCP server once for the active extension instance."""
        global _instance
        if _instance is not None:
            return

        _instance = FastMCP("RTX Remix MCP Server", instructions=_INSTRUCTIONS)
        MCPCore.initialize(_instance)
