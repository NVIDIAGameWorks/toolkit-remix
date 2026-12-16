# lightspeed.trex.mcp.core

Provides the RTX Remix Toolkit MCP server. It exposes Toolkit REST APIs as tools through a FastMCP HTTP endpoint, along
with runtime tools that ask the running game.

## Responsibilities

- Start the FastMCP server for RTX Remix Toolkit on the configured transport.
- Mount the Toolkit REST API as MCP tools under the `remix` namespace, less the transport's own infrastructure endpoints.
- Serve the runtime tools under the same namespace. They ask the running game through the RTX Remix runtime and have
  no REST route.
- Advertise MCP server instructions (`_INSTRUCTIONS` in `extension.py`): what the server drives, what "project" means,
  how to reach the `remix_*` tools in either mode, and that the game shows only saved changes. Behavioural rules stay
  in the published skill. A test fails when a connecting client receives no instructions or they name a `remix_*` tool
  the server does not list.
- With `sandboxed_code_mode` on, list `search`, `get_schema` and a sandboxed `execute` instead of every `remix_*`
  tool.
- Bind the configured port and, when range fallback is enabled, retry startup within ports `18014–18019` if the initial server bind fails.
- Publish `SERVICE_READY service=mcp` after Uvicorn is accepting connections on the selected endpoint.
- Close active connections through Uvicorn's supported shutdown lifecycle.

## Non-Responsibilities

- Defining REST API routes. `lightspeed.trex.service.core` owns them; this extension adapts whatever that app serves.
- Owning user-facing MCP UI. This extension provides the server core only.
- Managing external MCP clients after they connect to the server endpoint.

## Architecture

- `MCPCore` reads the extension settings, builds the `remix` tools with its `build_remix_tools` (a FastMCP server from the
  active `omni.services.core` FastAPI app, plus the runtime tools), mounts them into the supplied MCP instance, and
  starts the configured transport.
- `_CURATED_ROUTE_MAPS` decides which routes become tools; first match wins. It is a deny-list: three
  patterns drop the transport's health/readiness endpoints, the OpenAPI metadata routes and the root-level
  UI-automation routes, and a trailing catch-all keeps everything else as a `TOOL`. A route prefix added by
  a new capability therefore reaches the manifest without editing this extension. The catch-all keeps that
  true without relying on the default mappings fastmcp appends after these. `build_remix_tools` puts an exclusion for
  every operation the REST app marks deprecated before them (`_deprecated_route_maps`). Deprecated routes do not
  appear as tools, even if no route replaces them.
- `_ServiceReadyServer` publishes the Windows discovery manifest and timestamped readiness marker after Uvicorn startup, rather than after the long-running server exits.
- `discovery` atomically publishes the manifest with current-user-only file permissions and removes it on shutdown only if it still describes this server.
- Each tool's description is the route's authored `description=` text, and its input and output schemas come from the
  route's models. What a tool returns is in its output schema; `get_schema` shows it in code mode.
- `code_mode.enable_code_mode` adds FastMCP's `CodeMode` transform with `_RemixSandbox`, which runs each `execute`
  block in a pydantic-monty worker process (`bin/monty` in the pip prebundle) inside one Kit undo group, and the
  `_RestErrors` middleware. It returns the coroutine function that stops the sandbox's workers, which `MCPCore` calls
  once the server has stopped.

## Migrate from Remix MCP core 3.x

- Replace `remix_ingest_model_asset` and `remix_ingest_material_asset` with `remix_import_assets`. Supply an `items`
  list with absolute paths and an `asset_type` of `model` or `texture`. Supply a `texture_type` for each texture.
  Call `remix_get_job` with each returned `output_job_id` to track completion and read the output files. The old
  IngestCraft queue routes remain available over REST.
- `remix_update_ingestion_schema` has no replacement MCP tool. Use `PUT /ingestcraft/mass-validator/schema` over
  REST if you still need to update an IngestCraft schema.

## Settings

- `/exts/lightspeed.trex.mcp.core/host`: host to bind, default `127.0.0.1`.
- `/exts/lightspeed.trex.mcp.core/port`: preferred port, default `18014`.
- `/exts/lightspeed.trex.mcp.core/allow_port_range`: allow fallback within ports `18014–18019`, default `true`.
- `/exts/lightspeed.trex.mcp.core/log_level`: FastMCP server log level, default `warning`.
- `/exts/lightspeed.trex.mcp.core/transport`: MCP transport, `streamable-http` (default, served at `/mcp`) or
  `sse` (legacy, served at `/sse`). An unsupported value logs a warning and falls back to `streamable-http`.
- `/exts/lightspeed.trex.mcp.core/sandboxed_code_mode`: serve the tools through code mode, default `true`. Set it to
  `false` to list every `remix_*` tool instead.
- `/exts/lightspeed.trex.mcp.core/endpoint`: read-only. The server sets it to the MCP endpoint URL while it listens,
  also after a port fallback, and clears it when it stops. Other extensions read it to show the endpoint of this process.

FastMCP mounts the Streamable HTTP endpoint at `/mcp/`, so requests to `/mcp` answer with a 307 redirect that
preserves the method and body. Clients that do not follow redirects must be pointed at `/mcp/` directly.

Both the windowed Toolkit and the headless app prefer port `18014`. The configured port is tried first,
even if it is outside `18014–18019`. With fallback enabled, the server then tries ports `18014–18019`
in order, skipping the already-tried preferred port. With fallback disabled, only the configured port
is tried. If no candidate is available, MCP startup logs an error and stops.
On Windows, the listener uses exclusive address ownership so another Toolkit instance cannot
share its port and receive connections intended for it.

When fallback occurs, the `MCP_PORT_FALLBACK` warning records the requested port, selected port and
`endpoint=http://...` URL. Update the client's server URL to that endpoint, then wait for
`SERVICE_READY service=mcp` with the matching host and port to confirm it is accepting connections.
Client configuration files are not updated automatically.

The `sse` transport is the protocol's legacy HTTP transport, kept only for clients that cannot yet speak
Streamable HTTP.

## Code mode

`search` and `get_schema` find the `remix_*` tools and their parameters. `execute` runs Python that calls those
tools with `await call_tool("remix_<name>", {...})`.
The server lists `remix_undo_stage`, `remix_redo_stage`, `remix_apply_job`, and `remix_get_job` beside `execute`.
Call these tools directly. A wait in a direct `remix_get_job` call does not hold a block's undo group open.
The server still answers the other `remix_*` tools by name. Clients that call only listed tools, such as Claude Code,
use `execute` for those tools. The `search`
description names every tool a block can call, so a model that never searches still knows what exists. It gives
names only: Claude Code cuts every tool description at 2,048 characters without telling the model, and a one-line
summary per tool would not fit. `search` returns at most ten tools per query, with their descriptions.

- The sandbox runs a subset of Python. File access, through `open()` or `os`, raises `PermissionError`; `socket` and
  `subprocess` do not import, and `__import__` and dunder attributes are absent. `json`, `re`, `math`,
  `collections`, `itertools`, `dataclasses`, `datetime` and `asyncio` import. A block's calls run one at a time, even
  gathered ones, so `asyncio.gather` is no faster than a loop: while a route waits, such as an ingest that keeps Kit's
  undo recording off, another call's edits would go unrecorded.
- Blocks run on a pool of worker processes kept between blocks, including after a block that hits a limit: Monty
  replaces a worker that dies. Each block runs in a session of its own, so nothing a block defines reaches the next
  one.
- Each block gets 30 s of its own run time (waiting on a tool does not count), 10 s of sleep in all, 100 MB and 50
  `call_tool` calls. Sleep has its own cap because a sleeping block holds the block lock and its undo group.
  Printed text comes back under `printed`. The printed text and the block's result are each cut at 20,000 characters,
  with a note saying how much was dropped; the result's note adds that the block ran and its changes stay. A result
  FastMCP cannot send, such as bytes that are not UTF-8, fails the block. A result or a call's arguments over about
  1,000,000 characters as JSON are refused before anything serializes them, since a few lines can build a value of
  shared references that would expand far past Kit's memory: the result comes back as a note, and the call does not
  run. A failed block's error text is cut at 20,000 characters too.
- `call_tool` returns the tool's structured result. MCP structured content must be an object, so a route that returns
  a string, such as a write's `"OK"`, comes back as `{"result": "OK"}`. A route's refusal reaches the block as the
  route's own message, without FastMCP's HTTP status line (`_RestErrors`).
- A block is one undo step. A block that raises is undone, and the error says so; a block cancelled while it runs is
  undone too. Edits made elsewhere while a block runs, such as in the Remix window or by another client, join its
  step, since Kit has one undo group, so a failed block's undo takes them back too, even when the block itself changed
  nothing, and the error says so. After the undo, the layer files the block's `remix_create_layer`
  calls created are removed, since creating a layer refuses a path that holds a file and running the block again
  would fail, and with `service_auto_save` on the project is saved again, so its files lose the changes the block's
  calls saved. With it off, the layer file a new layer was added under is saved again when it changed while the block
  ran: the Toolkit saves the mod layer when a layer is created with a type, so the file would go on listing the
  removed layer. The error names anything that could not be put back. Other files its calls wrote, such as ingested
  assets, stay on disk, and a call that fails can still have written them. A call still running when its block fails,
  such as one in a gather that another branch's error ended, finishes before the block is undone, so its changes are
  undone with the rest; a call still waiting to start never starts. A block that changes nothing leaves no step. Any
  block clears what `remix_redo_stage` can put back, since Kit clears the redo history when a step opens.
- `remix_save_layer` saves at once, inside a block too. With the routes' `service_auto_save` setting on
  (`lightspeed.trex.service.core`), every call that changes the project saves it, inside a block too. With it off, a
  failed block's undo does not take back its saves: the error names the layers it saved. The `execute` description
  says which applies, and with auto-save off tells the model to save in a block of its own once a block's changes
  succeed. It is built for each tool listing, so a client sees a change to the setting in its next tool list, without
  a restart.
- One block runs at a time, whichever client sent it: a block sent while another runs fails with nothing run. A block
  holds the undo history while it runs (`Setup.holding_undo_history`, `lightspeed.trex.stage.core.shared`), since an
  Undo or Redo then would split its step: the Remix window's Undo and Redo do nothing and say why, and
  `remix_undo_stage` and `remix_redo_stage` from another client are refused (409). Code that calls Kit's undo itself
  while a block runs, such as the ComfyUI apply or the property transfer rolling back their own failed change, takes
  back the block's whole open step: the block stops at its next call, and that counts as its failure and rollback,
  files included.
  Opening or closing a project clears the undo history, so a block that fails after a project was opened or closed
  while it ran is not undone, and the error says so. A block does not start while another undo group is open, such
  as an in-process ingest's, since its changes would join that group: it fails with nothing run.
- Known limits. An in-process ingest that another client starts during a block turns undo recording off, so the
  block's later edits are not recorded and a failure cannot undo them. A route that changes a layer without recording
  an undo step, such as one dropping a broken sublayer path before it fails, leaves that change in place. Kit reports
  an undo as done even when one command in it fails to undo, so a failure report can overstate what was taken back.
  `remix_create_layer` writes a layer type into the file at once, and undo does not take the type back, so a failed
  block that gave an existing layer file a type leaves the type in that file. With auto-save on, a failed block that
  unmuted a layer and changed it leaves the change in that layer's file: its undo mutes the layer again, and a project
  save skips muted layers. When code calls Kit's undo itself during a block, an edit made elsewhere after that undo
  and before the block ends is not undone with it, though the error says edits made elsewhere were, and a later Undo
  takes it back with the step before it.

## Runtime tools

`runtime/` holds the tools that ask the running game instead of the Toolkit. `add_runtime_tools` registers them as
plain FastMCP tools, so they have no REST route and are absent from the OpenAPI spec.

- `remix_get_meshes_in_view` asks the running game for one frame and returns the meshes it shows as prims of the open
  project. The game must run with `rtx.visibleSetDump.enable = True`. The tool's schema, built from the parameters
  in `runtime/visible_set.py` and the models in `runtime/models.py`, describes every parameter and response field.
  - `runtime/transport.py` posts the request to the RTX Remix runtime's request window and reads the snapshot file the
    runtime names in its log, as `documentation/AgenticRemix.md` in dxvk-remix describes. With no game, or no answer
    within two seconds, the tool returns `available: false` and a `reason` instead of an error. The runtime writes
    every answer to the same files, so the tool sends one request at a time and checks the snapshot's request id.
  - `runtime/snapshot.py` holds the members of the snapshot that the tool reads, as the runtime's contract gives
    them. The answer is validated against it once, so a snapshot that does not match returns `available: false` and
    the rest of the code reads typed values.
  - `runtime/visible_set.py` counts where the frame drew each mesh, from the surface-index image the runtime saves
    with each snapshot: that is what `where`, `coverage` and `region` answer from, so an answer without the image
    returns `available: false`. It then gives each listed mesh the capture's instance and mesh prims, the material
    it is drawn with, the prim of a replacement the game draws for it, the project tags that hold the instance or
    mesh prim or a prim under them, and the `caveats` that limit acting on it.
  - The capture's instance is the one nearest where the game draws the mesh. A capture holds positions as the
    game has them, or mirrored in x, or in x and y, by the handedness of the game's camera, and nothing in it says
    which, so the tool compares under the one of the three that puts the frame's meshes nearest their instances.

## Discovery manifest

On Windows, every successful MCP listener publishes `%LOCALAPPDATA%\NVIDIA\RTX Remix\mcp.json`,
including after port fallback. For example:

```json
{
  "mcp_endpoint": "http://127.0.0.1:18014/mcp/",
  "rest_endpoint": "http://127.0.0.1:8011",
  "port": 18014,
  "rest_port": 8011,
  "version": "<running Toolkit version>",
  "pid": 12345
}
```

All six values come from the running app. The MCP URL ends in `/mcp/` for Streamable HTTP to
avoid a redirect, or `/sse` for the legacy transport. Publication is atomic and the file's ACL
allows only the current user. The most recent successful publication replaces the previous
instance's record; clean shutdown removes the file only if it still belongs to that instance.
Wildcard bind addresses `0.0.0.0` and `::` are advertised as the local connection addresses
`127.0.0.1` and `[::1]` in the manifest and fallback URLs; the listener's bind address stays unchanged.

A crash can leave a stale record. Check that `pid` is running and confirm the matching
`SERVICE_READY service=mcp` log or endpoint readiness before connecting. If publication fails,
the server logs a warning and continues; use the existing endpoint logs instead. Non-Windows
hosts use those logs without a discovery file. Client configurations are not rewritten.

## Known limitations

- The OpenAPI spec is read once at startup. FastAPI caches `app.openapi()`, so a REST route
  registered by an extension that starts after the MCP server will not appear as a tool until
  the Toolkit restarts.
