# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [4.1.1]
### Fixed
- A code-mode test now matches whole tool names, so `remix_get_job_scheduler` does not match `get_job`.

## [4.1.0]
### Added
- Added `tags` to each mesh of `remix_get_meshes_in_view`: the project tags that hold its instance or mesh prim, or a prim under them such as the instance's `mesh` prim

## [4.0.0]
### Added
- Listed `remix_apply_job` beside `execute` so agents can apply, decline, or revert queue output after a block ends.
- Call `remix_get_job` directly beside `execute`. A job wait no longer holds a code block's undo group open.

### Removed
- Use `remix_import_assets` instead of `remix_ingest_model_asset` and `remix_ingest_material_asset`.
  Send model or texture entries in `items`. Track each `output_job_id` with `remix_get_job`.
  The legacy queue routes remain available over REST.
- `remix_update_ingestion_schema` has no replacement MCP tool. Clients that still update the IngestCraft schema can use `PUT /ingestcraft/mass-validator/schema` over REST.

## [3.4.0]
### Added
- Added the read-only `endpoint` setting, which holds the MCP endpoint URL while the server listens on it.

## [3.3.1]
### Changed
- Tests: the deprecated `override_textures` is not a tool, and a reference with an invalid file path provides the whole-request refusal

## [3.3.0]
### Changed
- REST routes marked deprecated are no longer tools: agents get the routes that replace them

## [3.2.1]
### Changed
- Used the app term "instance" for capture mesh instances in the runtime tool descriptions

## [3.2.0]
### Added
- Added the `remix_get_meshes_in_view` tool, which tells an agent which meshes the running game's camera sees

## [3.1.0]
### Added
- Added MCP server instructions, which tell a client's model that the server controls the running RTX Remix Toolkit, that "project" means the project loaded there, how to reach the `remix_*` tools and that the game shows only saved changes

## [3.0.1]
### Added
- Added E2E tests that edit tags from code-mode blocks

## [3.0.0]
### Added
- Code mode lists `remix_undo_stage` and `remix_redo_stage` beside `execute`; a block cannot call them

### Changed
- With `service_auto_save` on, a block's calls save the project as they change it, and a failed block's undo is saved too; the `execute` description says whether changes save on their own and follows the setting without a restart
- A block sent while another runs fails with nothing run, instead of waiting for it
- A failed block's undo also takes back edits made elsewhere while it ran, and removes the layer files its calls created, so running the block again can create them
- Undo and Redo, in the Remix window and through the undo tools, are refused while a block runs

## [2.0.0]
### Added
- Added the `sandboxed_code_mode` setting, on by default: `execute` runs model-written Python in the Monty sandbox as one undo step, undone if the block fails

### Changed
- MCP clients list `search`, `get_schema` and `execute` instead of the `remix_*` tools; set `sandboxed_code_mode = false` to list them again
- Upgraded to FastMCP 4.1.3; a missing path parameter or one with a `.` or `..` segment now fails before reaching REST
- Tool descriptions keep only the route's own text; return fields stay in the output schema

## [1.4.3]
### Changed
- Removed agent-plugin tags from code comments.

## [1.4.2]
### Changed
- Use Events 2.0 to observe application readiness before the MCP server starts.

## [1.4.1]
### Changed
- Name `lightspeed.trex.service.core` as the owner of the REST routes this server adapts

## [1.4.0]
### Changed
- Upgrade to FastMCP 4.0.10 and the MCP SDK 2.2.0. Tool schemas inline their definitions, so `Optional[Enum]` parameters no longer reference `#/components/schemas/` definitions the schema omits, which strict clients such as llama.cpp rejected. Tools advertise an output schema, return structured results and carry a title derived from their name; descriptions no longer include FastAPI's generated 422 section. Arguments are no longer checked against the input schema before the REST call: a missing body, a missing path parameter or a wrong type comes back as the REST service's HTTP 422, values the route can convert, such as `"3"` for an integer, are accepted, and unknown arguments are dropped

## [1.3.0]
### Changed
- Changed the preferred port from `8000` to `18014`, with fallback limited to `18014–18019`. Update clients from `http://127.0.0.1:8000/mcp/` to `http://127.0.0.1:18014/mcp/`
- MCP clients now see a smaller, more relevant tool list. The transport's own health, readiness, status and asyncapi endpoints, the OpenAPI metadata routes and the root-level UI-automation routes are dropped from the tool manifest; every other route is still exposed as a tool
- Log the complete connection URL at warning level whenever port fallback selects a different endpoint
- Document the current transports and bundled protocol support without planned upgrade or removal claims
- Remove duplicated input-parameter prose from MCP tool descriptions while preserving authored guidance, response documentation and input schemas
- Allow one second for graceful shutdown so an idle server can close without a spurious timeout error

### Added
- Publish a current-user-only Windows discovery manifest after successful MCP startup, including fallback endpoints, and remove it on clean shutdown without deleting a newer instance's record

### Removed
- MCP workflow prompts; the server exposes Toolkit operations as tools

### Fixed
- Reserve MCP listener addresses exclusively on Windows so another Toolkit instance selects a fallback port.
- Publish loopback connection URLs for wildcard MCP and REST bind addresses.

## [1.2.7]
### Added
- Added a `transport` setting to select the MCP transport, with the legacy `sse` transport still available.

### Changed
- Switched the default MCP transport to Streamable HTTP, moving the endpoint from `/sse` to `/mcp`.

## [1.2.6]
### Added
- Added a `SERVICE_READY service=mcp` milestone after the MCP endpoint begins accepting connections.

### Changed
- Defer MCP server startup until Kit reports app ready
- Replaced the misleading post-shutdown initialization log with the bind-complete readiness milestone.
- Gracefully close active MCP connections during extension shutdown.

## [1.2.5]
### Fixed
- Corrected stale tool names and argument names in the `replace_model_asset` prompt.

## [1.2.4]
### Fixed
- Prevented MCP server port bind failures from aborting Toolkit launch.

## [1.2.3]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.2.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.2.1]
### Changed
- Use Flux Pip Archive instead of LSS Pip Archive

## [1.2.0]
### Changed
- Optimized the MCP server initialization by running it in a separate thread

## [1.1.0]
### Added
- Added settings to modify the MCP server's host, port, and log level

### Fixed
- Fixed the MCP server to use a different port when the default port is already in use

## [1.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.0.0]
### Added
- Created
