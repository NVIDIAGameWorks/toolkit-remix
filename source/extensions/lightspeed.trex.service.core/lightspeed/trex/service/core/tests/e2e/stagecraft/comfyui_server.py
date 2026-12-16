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

__all__ = ["ComfyUIServer"]

import contextlib
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from urllib.parse import parse_qs, unquote, urlsplit

from carb.settings import get_settings
from lightspeed.trex.comfyui.core.constants import COMFYUI_SETTINGS_ROOT, COMFYUI_WORKFLOWS_ROUTE
from lightspeed.trex.comfyui.core.enums import ComfyUIProtocol
from omni.flux.utils.widget.resources import get_test_data

_OUTPUT = {"filename": "generated.png", "subfolder": "fixture", "type": "output"}
_WORKFLOW_REPRESENTATIONS = {"api": 0, "full": 1}


class ComfyUIServer:
    """Serve canned output for Remix tests. This server does not execute ComfyUI nodes or interrupt generation."""

    def __init__(self):
        """Keep the served workflows and previous ComfyUI endpoint."""
        self.workflows: dict[tuple[str, str], tuple[dict, dict]] = {}
        self.prompts: list[dict] = []
        self.interrupts: list[str] = []
        self.holding = Event()
        self.resume = Event()
        self._active: set[str] = set()
        self._hold_path: str | None = None
        texture = get_test_data("usd/project_example/assets/textures/16px.png")
        if not texture:
            raise FileNotFoundError("Missing test texture: usd/project_example/assets/textures/16px.png")
        self._texture = Path(texture).read_bytes()
        self._settings = get_settings()
        self._previous: dict[str, object] = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: Thread | None = None

    def start(self) -> None:
        """Start the HTTP endpoint on a free local port."""
        server = self

        class Handler(BaseHTTPRequestHandler):
            """Answer ComfyUI requests without HTTP access logs."""

            def do_GET(self):
                """Answer a workflow, history, or texture request."""
                server._answer(self)

            def do_POST(self):
                """Answer an upload, prompt, or cancellation request."""
                server._answer(self)

            def log_message(self, *_args, **_kwargs):
                """Keep normal HTTP access logs out of the test output."""

        with contextlib.ExitStack() as rollback:
            self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            rollback.callback(self.stop)
            thread = Thread(target=self._server.serve_forever, daemon=True)
            thread.start()
            self._thread = thread
            host, port = self._server.server_address
            for key, value in {"protocol": ComfyUIProtocol.HTTP.scheme, "host": host, "port": port}.items():
                path = f"/persistent{COMFYUI_SETTINGS_ROOT}/{key}"
                self._previous[path] = self._settings.get(path)
                self._settings.set(path, value)
            rollback.pop_all()

    def hold(self, path: str) -> None:
        """Hold the next matching HTTP request until the test releases it."""
        self._hold_path = path
        self.holding.clear()
        self.resume.clear()

    def close(self) -> None:
        """Stop the server and keep its closed port in the ComfyUI settings."""
        self.resume.set()
        if self._server is not None:
            if self._thread is not None:
                self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def stop(self) -> None:
        """Stop the server and restore the previous ComfyUI endpoint."""
        try:
            self.close()
        finally:
            for path, value in self._previous.items():
                if value is None:
                    self._settings.destroy_item(path)
                else:
                    self._settings.set(path, value)
            self._previous.clear()

    def _answer(self, handler: BaseHTTPRequestHandler) -> None:
        """Answer one request unless the client closed its connection."""
        url = urlsplit(handler.path)
        path = unquote(url.path)
        if self._hold_path is not None and path.startswith(self._hold_path) and not self.holding.is_set():
            self.holding.set()
            self.resume.wait()
        body = handler.rfile.read(int(handler.headers.get("Content-Length") or 0))
        payload = self._respond(path, handler.command, body, parse_qs(url.query))
        status = HTTPStatus.OK if payload is not None else HTTPStatus.NOT_FOUND
        data = payload if isinstance(payload, bytes) else json.dumps(payload or {}).encode()
        with contextlib.suppress(OSError):
            handler.send_response(status)
            handler.send_header("Content-Type", "image/png" if isinstance(payload, bytes) else "application/json")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)

    def _respond(self, path: str, method: str, body: bytes, query: dict[str, list[str]]) -> dict | bytes | None:
        """Return a fixture reply, or None for a request the fixture does not recognize."""
        if path == "/upload/image":
            return {"name": "source.png", "type": "input"}
        if path == "/prompt":
            self.prompts.append(json.loads(body)["prompt"])
            prompt_id = f"prompt-{len(self.prompts)}"
            self._active.add(prompt_id)
            return {"prompt_id": prompt_id}
        if path.startswith("/history/"):
            prompt_id = path.removeprefix("/history/")
            if prompt_id not in self._active:
                return {}
            self._active.discard(prompt_id)
            return {
                prompt_id: {
                    "status": {"completed": True},
                    "outputs": {"181": {"images": [_OUTPUT]}},
                }
            }
        if path == "/view":
            return self._texture if query == {key: [value] for key, value in _OUTPUT.items()} else None
        if method == "POST" and path == "/queue":
            # The stand-in has no pending prompts, and ComfyUI's queue delete leaves a running prompt in place.
            return {}
        if path == "/interrupt":
            prompt_id = json.loads(body)["prompt_id"]
            self.interrupts.append(prompt_id)
            self._active.discard(prompt_id)
            return {}
        if path == "/queue":
            return {"queue_running": [[0, prompt_id] for prompt_id in self._active], "queue_pending": []}
        if path == COMFYUI_WORKFLOWS_ROUTE:
            listed = {}
            for source, name in self.workflows:
                listed.setdefault(source, []).append({"name": name})
            return {"workflows": {"api": listed, "full": listed}}
        prefix = f"{COMFYUI_WORKFLOWS_ROUTE}/"
        if path.startswith(prefix):
            segments = path.removeprefix(prefix).split("/", 2)
            if len(segments) == 3:
                category, source, name = segments
                index = _WORKFLOW_REPRESENTATIONS.get(category)
                workflow = self.workflows.get((source, name))
                if index is not None and workflow is not None:
                    return {"data": workflow[index]}
        return None
