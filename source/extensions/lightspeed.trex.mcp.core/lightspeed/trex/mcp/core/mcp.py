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

__all__ = ["MCPCore"]

import asyncio
import concurrent.futures
import logging
import os
import re
import socket
import subprocess
import sys
from functools import partial
from pathlib import Path

import carb
import fastmcp.server.providers.openapi as fastmcp_openapi
import omni.usd
import uvicorn
from fastapi import FastAPI
from fastmcp import FastMCP
from omni.flux.utils.common.version import get_app_version
from omni.services.core import main

from . import discovery
from .code_mode import enable_code_mode
from .runtime import add_runtime_tools

# fastmcp logs to stderr through its own handler, which Kit stamps `[Error]` and the test harness fails the
# run over. At import, so a caller reaching `from_fastapi` directly is covered.
logging.getLogger("fastmcp").setLevel(logging.WARNING)
# Models often send arguments a route does not define; fastmcp drops them and the call succeeds, so the warning
# it logs for each one is noise.
logging.getLogger("fastmcp.utilities.openapi.director").setLevel(logging.ERROR)
# fastmcp logs every failed tool call, with a traceback for unexpected errors; the client already receives the
# error. Filtered by message because this logger also reports resource and prompt failures.
logging.getLogger("fastmcp.server.server").addFilter(
    lambda record: not record.getMessage().startswith(("Error calling tool", "Invalid arguments for tool"))
)

_FALLBACK_PORT_RANGE = range(18014, 18020)
_PORT_SETTING_PATH = "/exts/lightspeed.trex.mcp.core/port"
# Set to the MCP endpoint while this process listens on it, and empty otherwise.
_ENDPOINT_SETTING_PATH = "/exts/lightspeed.trex.mcp.core/endpoint"
_DEFAULT_TRANSPORT = "streamable-http"
# Mirrors the transports FastMCP's `http_app` accepts. Its other transport, stdio, binds the process's own
# stdin/stdout instead of returning an app to serve, so it cannot reach this Uvicorn path.
_SUPPORTED_HTTP_TRANSPORTS = ("streamable-http", "sse")

_ALL_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]

# Root-level endpoints that answer questions about the process, not the mod. Named explicitly
# because everything unnamed is kept.
_INFRASTRUCTURE_PATTERN = r"^/(health|healthz|livez|ready|readyz|startup|startupz|status|asyncapi)(/.*)?$"
_OPENAPI_METADATA_PATTERN = r"^/(openapi\.json|docs|redoc)/?$"
_UI_AUTOMATION_PATTERN = (
    r"^/(find_element|find_elements|widget_properties|windows|window_dimensions"
    r"|automation_sample_status|click|click_at|send_keys|drag_and_drop|scroll_frame"
    r"|set_color_widget|toggle_checkbox|set_widget_value)/?$"
)

# First match wins. Deny-list so a new route prefix becomes a tool without editing this extension. The
# TOOL catch-all keeps that true without relying on the default mappings fastmcp appends after these.
_CURATED_ROUTE_MAPS = [
    *(
        fastmcp_openapi.RouteMap(
            methods=_ALL_METHODS,
            pattern=pattern,
            mcp_type=fastmcp_openapi.MCPType.EXCLUDE,
        )
        for pattern in (_INFRASTRUCTURE_PATTERN, _OPENAPI_METADATA_PATTERN, _UI_AUTOMATION_PATTERN)
    ),
    # Everything else is a tool.
    fastmcp_openapi.RouteMap(
        methods=_ALL_METHODS,
        pattern=r".*",
        mcp_type=fastmcp_openapi.MCPType.TOOL,
    ),
]


def _deprecated_route_maps(app: FastAPI) -> list[fastmcp_openapi.RouteMap]:
    """Exclude the operations the REST app marks deprecated, so that agents only see the routes that replace them.

    Args:
        app: The Toolkit's REST app.

    Returns:
        One route map per deprecated operation, which excludes it from the tools.
    """
    return [
        fastmcp_openapi.RouteMap(
            methods=[method.upper()],
            pattern=f"^{re.escape(path)}$",
            mcp_type=fastmcp_openapi.MCPType.EXCLUDE,
        )
        for path, path_item in app.openapi()["paths"].items()
        for method, operation in path_item.items()
        if isinstance(operation, dict) and operation.get("deprecated")
    ]


def _format_endpoint_host(host: str) -> str:
    """Format a connectable local URL host for the configured bind address."""
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    return f"[{host}]" if ":" in host else host


class _ServiceReadyServer(uvicorn.Server):
    """Publish the MCP readiness milestone after Uvicorn starts listening."""

    def __init__(self, config: uvicorn.Config, host: str, port: int, transport: str = "streamable-http") -> None:
        """Initialize the server with the endpoint reported at readiness."""
        super().__init__(config)
        self._host = host
        self._port = port
        self._transport = transport
        self._manifest_path: Path | None = None
        self._manifest: dict = {}
        self._endpoint: str | None = None

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        """Start listening and publish the service-ready timestamp."""
        await super().startup(sockets=sockets)
        if self.started and not self.should_exit:
            settings = carb.settings.get_settings()
            rest_host = settings.get("/exts/omni.services.transport.server.http/host") or "127.0.0.1"
            rest_port = settings.get_as_int("/exts/omni.services.transport.server.http/port")
            endpoint_host = _format_endpoint_host(self._host)
            rest_host = _format_endpoint_host(rest_host)
            endpoint_path = "/mcp/" if self._transport == "streamable-http" else "/sse"
            self._manifest = {
                "mcp_endpoint": f"http://{endpoint_host}:{self._port}{endpoint_path}",
                "rest_endpoint": f"http://{rest_host}:{rest_port}",
                "port": self._port,
                "rest_port": rest_port,
                "version": get_app_version(),
                "pid": os.getpid(),
            }
            self._endpoint = self._manifest["mcp_endpoint"]
            settings.set(_ENDPOINT_SETTING_PATH, self._endpoint)
            try:
                self._manifest_path = discovery.publish_manifest(self._manifest)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                carb.log_warn(f"MCP discovery manifest could not be published: {exc}")
            carb.log_info(f"SERVICE_READY service=mcp host={self._host} port={self._port}")

    def remove_discovery_manifest(self) -> None:
        """Clear the endpoint setting and remove this server's discovery record, but not a newer instance's record."""
        # Clear only once: on reload, MCPCore.shutdown() clears it before a new server can publish. The later cleanup
        # in _run_mcp_server() must not clear the endpoint of that new server.
        if self._endpoint is not None:
            self._endpoint = None
            carb.settings.get_settings().set(_ENDPOINT_SETTING_PATH, "")
        if self._manifest_path is None:
            return
        try:
            discovery.remove_manifest(self._manifest_path, self._manifest)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            carb.log_warn(f"MCP discovery manifest could not be removed: {exc}")
        else:
            self._manifest_path = None


class MCPCore:
    """Configure and manage the MCP server."""

    _initialization_task: asyncio.Task[None] | None = None
    _server: _ServiceReadyServer | None = None
    _shutdown_task: asyncio.Task[None] | None = None

    @staticmethod
    def build_remix_tools(app: FastAPI) -> FastMCP:
        """
        Build the server whose tools are mounted under the `remix` namespace.

        Args:
            app: The Toolkit's REST app.

        Returns:
            A server with a tool for each REST route the curated route maps keep, except deprecated ones, plus the tools
            that ask the running game.
        """
        server = FastMCP.from_fastapi(app, route_maps=[*_deprecated_route_maps(app), *_CURATED_ROUTE_MAPS])
        add_runtime_tools(server)
        return server

    @classmethod
    def initialize(cls, mcp: FastMCP) -> None:
        """Schedule MCP server initialization."""
        settings = carb.settings.get_settings()

        # Use the MCP extension's own settings path
        host = settings.get("/exts/lightspeed.trex.mcp.core/host") or "127.0.0.1"
        port = settings.get_as_int("/exts/lightspeed.trex.mcp.core/port") or 18014
        allow_range = settings.get_as_bool("/exts/lightspeed.trex.mcp.core/allow_port_range")
        log_level = settings.get("/exts/lightspeed.trex.mcp.core/log_level") or "warning"
        transport = settings.get("/exts/lightspeed.trex.mcp.core/transport") or _DEFAULT_TRANSPORT
        sandboxed_code_mode = settings.get_as_bool("/exts/lightspeed.trex.mcp.core/sandboxed_code_mode")

        if transport not in _SUPPORTED_HTTP_TRANSPORTS:
            carb.log_warn(
                f"MCP server transport '{transport}' is not supported, starting with '{_DEFAULT_TRANSPORT}' instead"
            )
            transport = _DEFAULT_TRANSPORT

        cls._initialization_task = asyncio.ensure_future(
            cls._initialize_async(
                mcp,
                host,
                port,
                allow_range,
                log_level,
                transport=transport,
                sandboxed_code_mode=sandboxed_code_mode,
            )
        )

    @classmethod
    def shutdown(cls) -> asyncio.Task[None] | None:
        """Schedule MCP server shutdown and return the owned task."""
        if cls._shutdown_task is not None:
            return cls._shutdown_task
        if cls._initialization_task is None:
            return None

        # Kit may stop pumping the event loop before the asynchronous shutdown finishes.
        if cls._server is not None:
            cls._server.should_exit = True
            cls._server.remove_discovery_manifest()
        cls._shutdown_task = asyncio.ensure_future(cls._shutdown_async())
        return cls._shutdown_task

    @classmethod
    async def _shutdown_async(cls) -> None:
        """Stop initialization or let Uvicorn close its active connections."""
        initialization_task = cls._initialization_task
        server = cls._server
        if initialization_task is None:
            return

        if server is None:
            initialization_task.cancel()
        else:
            server.should_exit = True

        try:
            await initialization_task
        except asyncio.CancelledError:
            pass
        finally:
            if cls._initialization_task is initialization_task:
                cls._initialization_task = None
            if cls._server is server:
                cls._server = None
            cls._shutdown_task = None

    @classmethod
    async def _run_mcp_server(cls, mcp: FastMCP, host: str, port: int, log_level: str, transport: str) -> None:
        """Run and retain the Uvicorn server until it shuts down."""
        config = uvicorn.Config(
            # fastmcp defaults to `/mcp`; keep the published `/mcp/` endpoint clients already use.
            mcp.http_app(path="/mcp/" if transport == "streamable-http" else None, transport=transport),
            host=host,
            port=port,
            log_level=log_level,
            lifespan="on",
            timeout_graceful_shutdown=1,
        )
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        server_socket = socket.socket(family=family)
        # Windows SO_REUSEADDR allows another listener to share this endpoint instead of triggering fallback.
        socket_option = socket.SO_EXCLUSIVEADDRUSE if sys.platform == "win32" else socket.SO_REUSEADDR
        server_socket.setsockopt(socket.SOL_SOCKET, socket_option, 1)
        server = _ServiceReadyServer(config, host, port, transport)
        cls._server = server
        try:
            server_socket.bind((host, port))
            await server.serve(sockets=[server_socket])
        finally:
            server.remove_discovery_manifest()
            server_socket.close()
            if cls._server is server:
                cls._server = None

    @classmethod
    @omni.usd.handle_exception
    async def _initialize_async(
        cls,
        mcp: FastMCP,
        host: str,
        port: int,
        allow_range: bool,
        log_level: str,
        transport: str,
        sandboxed_code_mode: bool = False,
    ) -> None:
        """Initialize the configured MCP server asynchronously."""
        loop = asyncio.get_event_loop()
        endpoint_host = _format_endpoint_host(host)
        endpoint_path = "/mcp/" if transport == "streamable-http" else "/sse"
        with concurrent.futures.ThreadPoolExecutor() as pool:
            # Mount the Remix tools: the REST routes and the runtime tools
            remix_mcp = await loop.run_in_executor(pool, partial(cls.build_remix_tools, main.get_app()))
            mcp.mount(remix_mcp, namespace="remix")
            stop_sandbox = None
            if sandboxed_code_mode:
                stop_sandbox = enable_code_mode(mcp)

            ports = [port]
            if allow_range:
                ports.extend(candidate for candidate in _FALLBACK_PORT_RANGE if candidate != port)
            try:
                for attempt, candidate_port in enumerate(ports):
                    try:
                        # Run the MCP server with the configured transport, host, and port
                        await cls._run_mcp_server(mcp, host, candidate_port, log_level, transport)
                        break
                    except (OSError, SystemExit) as exc:
                        if attempt == len(ports) - 1:
                            carb.log_error(f"MCP server failed to start on {host}; exhausted ports {ports}: {exc}")
                            return

                        next_port = ports[attempt + 1]
                        carb.log_warn(
                            f"MCP_PORT_FALLBACK requested_port={candidate_port} selected_port={next_port} "
                            f"endpoint=http://{endpoint_host}:{next_port}{endpoint_path}; retrying after bind failure"
                        )
                        carb.settings.get_settings().set(_PORT_SETTING_PATH, next_port)
            finally:
                if stop_sandbox is not None:
                    await stop_sandbox()
