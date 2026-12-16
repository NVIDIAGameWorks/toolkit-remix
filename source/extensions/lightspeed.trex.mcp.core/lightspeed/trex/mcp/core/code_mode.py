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

__all__ = ["enable_code_mode"]

import asyncio
import os
from collections.abc import Awaitable, Callable, Iterable, Sequence
from contextvars import ContextVar
from http import HTTPStatus
from types import ModuleType, TracebackType
from typing import Any

import carb
import omni.kit.undo
import pydantic_monty
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.experimental.transforms.code_mode import CodeMode, GetSchemas, MontySandboxProvider, Search
from fastmcp.server.context import Context
from fastmcp.server.middleware import Middleware
from fastmcp.tools.base import Tool, default_serializer
from fastmcp.utilities.exceptions import is_http_status_error
from lightspeed.layer_manager.core import LayerManagerCore
from lightspeed.trex.service.core import auto_saves, save_stagecraft_project
from lightspeed.trex.stage.core.shared import Setup, outlast_cancellation

_RUN_SECONDS = 30
# Sleeping counts toward neither the run time nor tool waits, and a sleeping block keeps the lock and its undo group,
# so sleep has a cap of its own.
_SLEEP_SECONDS = 10
_MEMORY_MB = 100
_MAX_CALLS = 50
# Keeps a printing loop, or a block returning a whole listing, from flooding the reply.
_MAX_CHARS = 20_000
# A block can build a value that is small in the sandbox but huge as JSON, such as lists that each hold the previous one
# twice: Monty hands it over as shared references, and serializing it would exhaust Kit's memory. A result or a call's
# arguments over this size are refused before anything serializes them.
_MAX_JSON_CHARS = 1_000_000
_CHANGES_STAY = (
    "The block ran and its changes stay: do not run them again. To see more, run a block that only reads and returns "
    "a count, a slice or a summary."
)
# Tool names are short; a longer name is refused without being quoted back.
_MAX_NAME_CHARS = 200
_MONTY_PROXIES = (pydantic_monty.MontyClassProxy, pydantic_monty.MontyClassTypeProxy, pydantic_monty.MontyStdTypeProxy)
# How many tools `search` returns unless the call asks for fewer; the reply says how many tools there are in all.
_SEARCH_LIMIT = 10
_SEARCH = "search"
# Keep undo history actions and long job waits outside the block's undo group.
_BESIDE_EXECUTE = ("remix_undo_stage", "remix_redo_stage", "remix_apply_job", "remix_get_job")
# Calls a block tracks: a failed block removes the layer files it created and names the layers it saved.
_CREATE_LAYER = "remix_create_layer"
_SAVE_LAYER = "remix_save_layer"


class _Printed:
    """A block's print output, kept up to a cap that counts what it drops."""

    def __init__(self) -> None:
        """Start with nothing printed."""
        self._parts: list[str] = []
        self._size = 0

    def __call__(self, _stream: str, text: str) -> None:
        """Keep `text` while the cap has room, counting every character; Monty calls this for each print."""
        if self._size < _MAX_CHARS:
            self._parts.append(text[: _MAX_CHARS - self._size])
        self._size += len(text)

    def text(self) -> str:
        """The collected output, noting how much the cap dropped."""
        text = "".join(self._parts)
        if self._size > _MAX_CHARS:
            text += f"\n[{self._size - _MAX_CHARS} more printed characters dropped]"
        return text


# Set around a block; its `call_tool` callbacks run in copies of that context and share the one dict.
_block_catalog: ContextVar[dict[str, Sequence[Tool]] | None] = ContextVar(
    "lightspeed_trex_mcp_core_block_catalog", default=None
)

# Kit has one undo group for the whole app, so one block runs at a time whichever server sent it, and a block sent while
# another runs is refused. Every server runs on Kit's single event loop, so checking the lock cannot race.
_BLOCK_LOCK = asyncio.Lock()

_UNDONE_WHILE_RUNNING = (
    "Something that ran during this block, such as a tool rolling back its own failed change with Kit's undo, took back "
    "the block's undo step, so the block stopped."
)


class _UndoGroupOpenError(Exception):
    """Another undo group was open when a block began, so the block's changes could not be a step of their own."""


class _ScriptUndo:
    """Make everything a block changes one undo step, and take that step back if the block fails.

    Kit has a single undo group, so a change made elsewhere while a block runs, such as an edit in the Remix window or a
    REST call from another client, joins the block's step, and a failed block takes it back too. Undo and Redo are
    refused while a block runs (`Setup.holding_undo_history`), since one would split the step. Code that calls Kit's
    undo itself, such as a tool rolling back its own failed change, takes back the whole open step: the block stops,
    and that counts as its rollback.
    """

    def __init__(self) -> None:
        """Start with nothing recorded; the flags say what became of the block's changes once it ends."""
        self._top_before: object | None = None
        self._step: object | None = None
        self.rolled_back = False
        self.stranded = False

    def __enter__(self) -> "_ScriptUndo":
        """Open the block's undo step.

        Raises:
            _UndoGroupOpenError: Another undo group is open, so the block's changes would join its step.
        """
        stack = omni.kit.undo.get_undo_stack()
        self._top_before = stack[-1] if stack else None
        omni.kit.undo.begin_group()
        if not stack or stack[-1] is self._top_before:
            # Kit opens a step only for the outermost group. Another group is open, such as an in-process ingest's:
            # the block's changes would join it, where the block can neither find nor undo them.
            omni.kit.undo.end_group()
            raise _UndoGroupOpenError
        self._step = stack[-1]
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the block's undo step, and undo it when the block failed after something changed the project.

        A project opened or closed while the block ran leaves no step to undo.
        """
        try:
            # An empty group would make the next undo a no-op, so a block that changed nothing leaves nothing.
            omni.kit.undo.end_group(remove_if_empty=True)
        except ValueError:
            redo = omni.kit.undo.get_redo_stack()
            if self.undone_while_running():
                # Kit cannot redo a step it was still building.
                redo.remove(self._step)
                self.rolled_back = True
            else:
                # Opening or closing a stage clears the undo stack, open group included.
                self.stranded = True
            return
        if exc_type is None or not self._changed():
            return
        self.rolled_back = bool(omni.kit.undo.undo())
        if self.rolled_back:
            # Opening a top-level group clears the redo stack, so redo cannot re-apply half a failed block.
            with omni.kit.undo.group(remove_if_empty=True):
                pass

    def undone_while_running(self) -> bool:
        """Whether something that ran during the block took back its open step with Kit's undo."""
        return any(entry is self._step for entry in omni.kit.undo.get_redo_stack())

    def _changed(self) -> bool:
        """Whether anything was recorded since the block began."""
        stack = omni.kit.undo.get_undo_stack()
        return bool(stack) and stack[-1] is not self._top_before


class _RemixSandbox(MontySandboxProvider):
    """Run each `execute` block in Monty as one undo step that a failure takes back, returning its prints."""

    def __init__(self) -> None:
        """Set the run time, sleep and memory limits of each block; the worker pool starts with the first block."""
        super().__init__(
            limits={
                "max_feed_duration_secs": float(_RUN_SECONDS),
                "max_total_sleep_secs": float(_SLEEP_SECONDS),
                "max_memory": _MEMORY_MB * 1_000_000,
            }
        )
        # Kept between blocks, since starting a worker costs about 85 ms, including after a block that hit a limit:
        # Monty replaces a worker that dies. Every checkout opens a session of its own, so nothing a block defines
        # reaches the next block.
        self._pool: pydantic_monty.AsyncMonty | None = None
        # The running block's print output; blocks run one at a time.
        self._printed = _Printed()

    async def aclose(self) -> None:
        """Stop the sandbox's workers.

        The next block starts new ones.
        """
        pool, self._pool = self._pool, None
        if pool is not None:
            await pool.__aexit__(None, None, None)

    async def run(
        self,
        code: str,
        *,
        inputs: dict[str, Any] | None = None,
        external_functions: dict[str, Callable[..., Any]] | None = None,
    ) -> Any:
        """Run a block and return its result, alongside what it printed when it printed anything.

        Args:
            code: The Python block the model sent to `execute`.
            inputs: Names bound before the block runs.
            external_functions: Host functions in scope; CodeMode supplies `call_tool`.

        Returns:
            The block's return value, or a dict of it under `return` and its printed text under `printed`.

        Raises:
            ToolError: The block failed. The message says what became of its changes.
        """
        functions = dict(external_functions or {})
        backend_call_tool = functions["call_tool"]
        call_lock = asyncio.Lock()
        calls = 0
        undo = _ScriptUndo()
        # What the block's calls left on disk: an undo takes back neither a new layer file nor a save.
        created_files: list[str] = []
        saved_layers: list[str] = []
        # Each layer file a new layer was added under, as it was before the block's first creation there.
        parents: dict[str, tuple[int, int] | None] = {}

        # Named `call_tool` because a block calling it with the wrong arguments sees this function's name.
        async def call_tool(tool_name: str, params: dict[str, Any]) -> Any:
            """Call a Remix tool for the block once its previous call has finished, returning the tool's result."""
            nonlocal calls
            # FastMCP counts only the calls it runs; counted here too, the calls refused below also use up the limit.
            calls += 1
            if calls > _MAX_CALLS:
                raise ToolError(f"Tool call limit exceeded: at most {_MAX_CALLS} call_tool() calls per execute().")
            # Checked before anything formats them into a message, which a value of shared references would expand.
            if not isinstance(tool_name, str) or len(tool_name) > _MAX_NAME_CHARS:
                raise ToolError('call_tool takes a tool name, such as "remix_get_layers", then a dict of arguments.')
            if _too_large(params):
                raise ToolError(
                    f"{tool_name} did not run: its arguments are over {_MAX_JSON_CHARS:,} characters as JSON."
                )
            if tool_name in _BESIDE_EXECUTE:
                raise ToolError(f"{tool_name} runs on its own, not inside a block: call it after this block ends.")
            # One call at a time, gathered or not: while a route waits, such as an ingest that keeps Kit's undo
            # recording off, another call's edits would go unrecorded.
            async with call_lock:
                # Checked once it is this call's turn: whatever ran meanwhile may have undone the block's step.
                if undo.undone_while_running():
                    raise ToolError(_UNDONE_WHILE_RUNNING)
                new_file = _new_layer_file(tool_name, params)
                parent = _new_layer_parent(tool_name, params)
                if parent is not None and parent not in parents:
                    parents[parent] = _file_stamp(parent)
                call = asyncio.ensure_future(backend_call_tool(tool_name, params))
                try:
                    result = await asyncio.shield(call)
                except asyncio.CancelledError:
                    # The block ended while this call ran, and FastMCP cancels it. Let it finish first: stopped midway,
                    # a route can leave work running, such as an ingest, outside the block's undo step.
                    await outlast_cancellation(call)
                    raise
                finally:
                    if new_file is not None and call.done() and _wrote_its_file(call):
                        created_files.append(new_file)
                if tool_name == _SAVE_LAYER:
                    saved_layers.append(str(params.get("layer_id")))
                return result

        functions["call_tool"] = call_tool
        if _BLOCK_LOCK.locked():
            raise ToolError("Another block is running in Remix. Nothing ran: run this block again once it ends.")
        catalog_token = _block_catalog.set({})
        try:
            async with _BLOCK_LOCK:
                self._printed = printed = _Printed()
                try:
                    # Undo and Redo are refused while the block builds its step: one would split it.
                    with Setup.holding_undo_history(), undo:
                        # Sized up inside the undo step, so a result that cannot be sent back undoes the block like any
                        # other error.
                        value = _capped(await super().run(code, inputs=inputs, external_functions=functions))
                    if undo.rolled_back:
                        # The block's step was undone while it ran, after its last call or once the block caught
                        # the error.
                        raise ToolError(_UNDONE_WHILE_RUNNING)
                except _UndoGroupOpenError as exc:
                    raise ToolError(
                        "Remix is in the middle of an edit that spans several steps, such as an ingest running in "
                        "this process, and this block's changes would join its undo step. Nothing ran: run the block "
                        "again once that edit finishes."
                    ) from exc
                except BaseException as exc:
                    # A failed or cancelled block is undone; its files are put back even if the wait is cancelled.
                    put_back = asyncio.ensure_future(_put_back(undo, created_files, parents))
                    await outlast_cancellation(put_back)
                    if not isinstance(exc, Exception):
                        raise
                    # Whatever stopped the block, the error says what became of its changes and of its files.
                    problems = put_back.result()
                    raise ToolError(_failure_report(exc, printed.text(), undo, problems, saved_layers)) from exc
        finally:
            _block_catalog.reset(catalog_token)
        text = printed.text()
        return {"return": value, "printed": text} if text else value

    async def _run_monty(
        self,
        monty: ModuleType,
        *,
        code: str,
        inputs: dict[str, Any] | None,
        external_functions: dict[str, Callable[..., Any]] | None,
    ) -> Any:
        """Run a block in a session of its own on a pooled worker, collecting its prints."""
        if self._pool is None:
            pool = monty.AsyncMonty()
            starting = asyncio.ensure_future(pool.__aenter__())
            try:
                await asyncio.shield(starting)
            except asyncio.CancelledError:
                # Cancelled while it starts, a worker would outlive the server, which never learns of it: let it
                # start, then stop it.
                await outlast_cancellation(asyncio.ensure_future(_stop_once_started(pool, starting)))
                raise
            self._pool = pool
        async with self._pool.checkout(limits=self.limits) as session:
            return await session.feed_run(
                code,
                inputs=inputs,
                external_lookup=external_functions,
                print_callback=self._printed,
            )


class _RemixCodeMode(CodeMode):
    """CodeMode that names every tool a block can call in the `search` description and lists them once per block."""

    async def transform_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        """List the code-mode tools and direct-call tools. Name the block tools in `search`.

        The `execute` description is built for each listing, so a change to the auto-save setting reaches a client's
        next tool list without a restart.
        """
        names = _tool_names(tool for tool in tools if tool.name not in _BESIDE_EXECUTE)
        listed = []
        for tool in await super().transform_tools(tools):
            if tool.name == _SEARCH:
                listed.append(tool.model_copy(update={"description": f"{tool.description}\n\n{names}"}))
            elif tool.name == self.execute_tool_name:
                listed.append(tool.model_copy(update={"description": _execute_description(auto_saves())}))
            else:
                listed.append(tool)
        return [*listed, *(tool for tool in tools if tool.name in _BESIDE_EXECUTE)]

    async def get_tool_catalog(self, ctx: Context, *, run_middleware: bool = True) -> Sequence[Tool]:
        """The tools `search` finds and `call_tool` reaches, listed once per block instead of once per call."""
        cache = _block_catalog.get()
        if cache is None:
            return await super().get_tool_catalog(ctx, run_middleware=run_middleware)
        if "tools" not in cache:
            cache["tools"] = await super().get_tool_catalog(ctx, run_middleware=run_middleware)
        return cache["tools"]


class _RestErrors(Middleware):
    """Report a route's refusal as the route's own message, without FastMCP's HTTP status line."""

    async def on_call_tool(self, context, call_next):
        """Run a tool call, reporting a route's refusal as the route's own message.

        Returns:
            The tool's result.

        Raises:
            ToolError: The route refused the call. A request that fails validation names each invalid field.
        """
        try:
            return await call_next(context)
        except ToolError as exc:
            cause = exc.__cause__
            if cause is None or not is_http_status_error(cause):
                raise
            response = cause.response
            try:
                body = response.json()
            except ValueError:
                body = None
            detail = body.get("detail", response.text) if isinstance(body, dict) else response.text
            if isinstance(detail, list) and all(isinstance(error, dict) for error in detail):
                # FastAPI's request validation: one entry per bad field, located in the request. A check on the
                # whole body has no field to name.
                fields = [".".join(map(str, error.get("loc", [])[1:])) for error in detail]
                detail = "; ".join(
                    f"{field}: {error.get('msg')}" if field else str(error.get("msg"))
                    for field, error in zip(fields, detail)
                )
            raise ToolError(str(detail)) from cause


def enable_code_mode(mcp: FastMCP) -> Callable[[], Awaitable[None]]:
    """Serve code mode and list the tools that must run outside `execute`.

    Args:
        mcp: The server whose tools move behind `execute`. Call after mounting them.

    Returns:
        A coroutine function that stops the sandbox's workers; call it once the server has stopped.
    """
    sandbox = _RemixSandbox()
    mcp.add_middleware(_RestErrors())
    mcp.add_transform(
        _RemixCodeMode(
            sandbox_provider=sandbox,
            discovery_tools=[Search(name=_SEARCH, default_limit=_SEARCH_LIMIT), GetSchemas()],
            max_tool_calls=_MAX_CALLS,
        )
    )
    return sandbox.aclose


def _execute_description(auto_save: bool) -> str:
    """The `execute` description, which says whether changes save the project on their own.

    Every client shows it with the tool, so it carries what a model cannot discover any other way. Like every listed
    description, it must stay under 2,048 characters: Claude Code cuts a tool description there without telling the
    model.

    Args:
        auto_save: Whether the routes' auto-save is on.
    """
    saving = (
        "Each change saves the project as it is made, so the game shows it, and a failed block's undo is saved too."
        if auto_save
        else "The game shows only saved changes, and a failed block's undo does not take back its saves: once a "
        "block's changes succeed, save them in a block of their own with `remix_get_edit_target_layer` then "
        "`remix_save_layer`."
    )
    beside_execute = ", ".join(f"`{name}`" for name in _BESIDE_EXECUTE)
    return f"""Run Python that calls Remix tools with `await call_tool("remix_<name>", {{...}})`, and \
`return` what the answer needs; printed text comes back under "printed". The `search` description names every Remix \
tool, and `get_schema` gives a tool's parameters before its first call. Tools listed beside `execute` ({beside_execute}) \
must run on their own, never from a block.
- A block is one step in the Toolkit's undo history. When a block raises, everything it changed in the project is \
undone unless the error says otherwise, and the layer files it created are removed. Other files that tools wrote, such \
as ingested assets, stay. A failed call raises an exception that `try/except Exception` can catch.
- {saving}
- The sandbox has no file, network or process access, and nothing persists between blocks. A block gets \
{_RUN_SECONDS} s of run time, {_MEMORY_MB} MB and {_MAX_CALLS} calls: prefer a tool that handles many items in one \
call."""


def _capped(value: Any) -> Any:
    """The block's result, or the start of it as JSON text when it is over the cap.

    Raises:
        ToolError: FastMCP cannot send the result, such as bytes that are not UTF-8.
    """
    if _too_large(value):
        return (
            f"[The block's result is over {_MAX_JSON_CHARS:,} characters as JSON, too large to send. {_CHANGES_STAY}]"
        )
    try:
        text = default_serializer(value)
    except ValueError as exc:
        raise ToolError(
            f"The block's result cannot be sent back: {exc}. Return dicts, lists, strings and numbers."
        ) from exc
    if len(text) <= _MAX_CHARS:
        return value
    # The block already ran and its changes stay: a repeat would apply them twice.
    return f"{text[:_MAX_CHARS]}\n[{len(text) - _MAX_CHARS} more result characters dropped. {_CHANGES_STAY}]"


def _too_large(value: Any) -> bool:
    """Whether `value` is over `_MAX_JSON_CHARS` as JSON, counting a shared reference each time it is reached."""
    size, pending, leaf_sizes = 0, [value], {}
    while pending:
        item = pending.pop()
        if isinstance(item, (str, bytes)):
            size += len(item) + 2
        elif isinstance(item, int):
            # About one digit for every 3.3 bits.
            size += item.bit_length() // 3 + 2
        elif isinstance(item, (dict, list, tuple, set, frozenset)):
            size += 2 + 2 * len(item)
            if hasattr(item, "_fields"):
                # A namedtuple in a proxy's attributes is written with its type and field names.
                size += len(type(item).__name__) + sum(len(field) for field in item._fields)
            # Checked before queuing the items, so a long container is refused without walking it.
            if size <= _MAX_JSON_CHARS:
                pending.extend(item.items() if isinstance(item, dict) else item)
        elif isinstance(item, BaseException):
            # Written as its message.
            size += len(type(item).__name__) + 4
            pending.extend(item.args)
        elif isinstance(item, _MONTY_PROXIES):
            # Monty's stand-in for a class, an instance of one or a builtin: written as its name and attributes.
            size += len(item.name) + 4
            attributes = getattr(item, "attributes", None)
            if isinstance(attributes, dict):
                pending.append(attributes)
        else:
            # A float, complex number, date, time zone or type holds no other value, so its text is measured once,
            # however often the value is reached.
            if id(item) not in leaf_sizes:
                try:
                    leaf_sizes[id(item)] = len(default_serializer(item))
                except ValueError:
                    leaf_sizes[id(item)] = 16
            size += leaf_sizes[id(item)]
        if size > _MAX_JSON_CHARS:
            return True
    return False


async def _stop_once_started(pool: Any, starting: asyncio.Future) -> None:
    """Stop a worker pool once its start, which a cancellation interrupted the wait for, has finished.

    A failure to start or to stop propagates, for the caller to report.
    """
    await asyncio.wait({starting})
    if starting.cancelled():
        return
    # A pool that failed to start raises here, and has no worker to stop.
    starting.result()
    await pool.__aexit__(None, None, None)


def _tool_names(tools: Iterable[Tool]) -> str:
    """Every tool a block can call, by name only.

    One-line summaries would push the description past the 2,048 characters Claude Code keeps.
    """
    return "Every Remix tool, called from `execute` as `remix_<name>`: " + ", ".join(
        tool.name.removeprefix("remix_") for tool in tools
    )


def _new_layer_file(tool_name: str, params: Any) -> str | None:
    """The file a `remix_create_layer` call is about to create, or None.

    An undo leaves the file, and creating a layer refuses a path that holds one, so a failed block removes it.
    """
    if tool_name != _CREATE_LAYER or not isinstance(params, dict) or not params.get("create_or_insert", True):
        return None
    path = params.get("layer_path")
    return path if isinstance(path, str) and not os.path.exists(path) else None


def _wrote_its_file(call: asyncio.Future) -> bool:
    """Whether a finished `remix_create_layer` call wrote its file: it succeeded, or failed past the route's checks.

    A refusal (4xx) comes from those checks, before anything is written, and the file it found can be another
    client's. A server error (5xx) can come once the file is written, such as when the save after the creation fails.
    """
    if call.cancelled():
        return False
    error = call.exception()
    if error is None:
        return True
    while error is not None and not is_http_status_error(error):
        error = error.__cause__
    return error is not None and error.response.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR


def _new_layer_parent(tool_name: str, params: Any) -> str | None:
    """The layer file a `remix_create_layer` call adds its layer under, when the call names one that exists."""
    if tool_name != _CREATE_LAYER or not isinstance(params, dict):
        return None
    parent = params.get("parent_layer_id")
    return parent if isinstance(parent, str) and os.path.isfile(parent) else None


def _file_stamp(path: str) -> tuple[int, int] | None:
    """When the file was last written and how big it is, or None when it cannot be read."""
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


async def _put_back(
    undo: _ScriptUndo, created_files: list[str], parents: dict[str, tuple[int, int] | None]
) -> list[str]:
    """Once a failed block was undone, remove the layer files it created and save again what the block wrote.

    With auto-save on, the whole project is saved again. With it off, only a file a new layer was added under is, when
    it changed while the block ran: the Toolkit saves the mod layer when a layer is created with a type, so its file
    would go on listing the removed layer. That save wrote the layer's other unsaved changes already.

    Returns:
        What could not be put back.
    """
    if not undo.rolled_back:
        return []
    problems = []
    for path in created_files:
        if not os.path.exists(path):
            continue
        try:
            os.remove(path)
        except OSError as error:
            problems.append(f"{path} could not be removed: {error}")
    if auto_saves():
        try:
            await save_stagecraft_project()
        except (RuntimeError, ValueError) as error:
            problems.append(f"saving the project again failed: {error}")
    else:
        for parent, stamp in parents.items():
            # A parent whose file is gone, such as one the block created and the loop above removed, has nothing to
            # fix: saving it would write it back.
            if _file_stamp(parent) in (stamp, None):
                continue
            try:
                LayerManagerCore.save_layer(parent)
            # A layer missing from the stage, or USD's Tf.ErrorException (a RuntimeError) for a file it cannot write.
            except (RuntimeError, ValueError) as error:
                problems.append(f"saving {parent} again failed: {error}")
    for problem in problems:
        carb.log_warn(f"A failed code-mode block was undone, but {problem}")
    return problems


def _failure_report(
    exc: Exception, printed: str, undo: _ScriptUndo, problems: list[str], saved_layers: list[str]
) -> str:
    """Describe a failed block: its error, what became of its changes and files, and what it printed."""
    # A traceback names the failing line.
    if isinstance(exc, (pydantic_monty.MontyRuntimeError, pydantic_monty.MontySyntaxError)):
        lines = [exc.display("traceback")]
    elif isinstance(exc, ToolError):
        lines = [str(exc)]
    else:
        lines = [f"{type(exc).__name__}: {exc}"]
    if len(lines[0]) > _MAX_CHARS:
        lines[0] = f"{lines[0][:_MAX_CHARS]}\n[{len(lines[0]) - _MAX_CHARS} more error characters dropped]"
    if undo.stranded:
        lines.append(
            "Opening or closing a project cleared the undo history while the block ran, so it could not be undone: "
            "what it changed before the switch went with the project it closed, and what it changed after stays in "
            "the open project. Open or close a project in a block of its own."
        )
    elif undo.rolled_back and problems:
        lines.append(
            f"The block's project edits were undone, but {'; '.join(problems)}. Check the files before running the "
            "block again."
        )
    elif undo.rolled_back:
        undone = (
            "Everything this block changed in the project was undone, along with any edit made elsewhere while it ran"
        )
        if auto_saves():
            undone += ", and the project was saved again"
        lines.append(f"{undone}. Fix the error and run the whole block again.")
        if saved_layers and not auto_saves():
            lines.append(
                f"The layers it saved keep its changes on disk until they are saved again: {', '.join(saved_layers)}."
            )
    else:
        lines.append("The block changed nothing in the project before it failed.")
    if printed:
        lines.append(f"Printed before the failure:\n{printed}")
    return "\n".join(lines)
