# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [7.2.2]
### Changed
- The in-process ingestion test runs with no stage in the default USD context, as in the app after a project is closed.

## [7.2.1]
### Changed
- `set_material_inputs` tells agents to report a shared `game` material change instead of asking first.

## [7.2.0]
### Added
- Added `/stagecraft/jobs/scheduler` routes to start or stop the job queue, and `apply_job` answers 409 during an undo-history hold.

## [7.1.0]
### Added
- `get_material_inputs` returns `overridden_by`, the texture input whose DDS file the game uses instead of a material value
- `get_prim_reference_file_paths` takes `include_children`, for the references the children of a prim's model hold as children of the prim, and `absolute_paths`, for each reference's file on disk

## [7.0.0]
### Added
- Added shared job and ComfyUI routes, with project auto-save after manual and automatic queue Apply or Revert.
- Added `POST /stagecraft/assets/import` to queue model and texture file conversion. Each item sets `asset_type`, and each texture requires a `texture_type`. Job details report output files and validation results.
  Import requests can select a project output directory, skip model operations, and control how models refer to UDIM textures. Standalone UDIM textures report their published tiles in job details.

### Changed
- REST API version 1.0 now returns HTTP 406 for `PUT /stagecraft/assets/selection` and `PUT /stagecraft/materials/inputs`.
  Keep the same paths and JSON bodies. Set `Accept` to `application/lightspeed.remix.service+json; version=2.0`.
  Omit the version to use the latest version on the requested path.
  The comma-separated selection path and the texture-only write remain available as deprecated version 1.0 routes.
- `POST /stagecraft/assets/import` is version 2.0 of the IngestCraft model and material queue routes. The legacy queue and `update_ingestion_schema` routes remain available over REST but not as MCP tools.
- `get_valid_texture_types` also returns `SKYBOX`.
- ComfyUI workflow listings describe resolver parameters, preset values, input rules, and stage-wide options. Run requests set resolver values in `parameters`.
- `remix_get_job` reports in `state_reason` why a queued job cannot start, such as a ComfyUI server that is not connected.
- Requires ComfyUI core 6.1.0 and job queue core 5.1.0 or later.

## [6.0.0]
### Added
- Added `GET /stagecraft/materials/{prim_path}/inputs`, which returns each visible input with its value, MDL default, label, description, group and `enable_if`; `search` and `textures` keep only the matching inputs
- Added `PUT /stagecraft/materials/inputs` for at most 256 typed inputs in one undo step. It refuses an edit target outside the mod, inputs inside a placement, values outside the MDL hard range or declared choices, and non-numbers in a vector
- Added the assets routes `GET /{prim_path}/materials`, `POST` and `DELETE /{prim_path}/material`, and `PUT /{prim_path}/material-type`. They refuse an edit target outside the mod, send a capture prim only to conversion and any other prim only to a material of its own, and convert only materials of the other type with a material file of their own, refusing a prim with none. `GET /{prim_path}/materials` gives each material's source and type, the prim's own material and the parent that covers it
- Added `instance_light_path` to the `POST /stagecraft/lights` response: each new light's path in the instance its parent is in

### Changed
- `PUT /stagecraft/textures` refuses inputs inside a placement
- `PUT /stagecraft/layers/target/{layer_id}` refuses edit targets outside the mod
- The texture and material routes use `MaterialReplacementsCore` of the renamed `lightspeed.trex.material_replacements.core.shared`
- Deprecated `PUT /stagecraft/textures`, which writes textures only; REST clients keep it, as the `override_textures` operation, and it is not an MCP tool. Agents set textures with `PUT /stagecraft/materials/inputs` and lose its `force`, which writes a texture that is not ingested

## [5.0.0]
### Added
- Added the `focus_in_viewport` route, which frames prims in the Remix window's viewport as Focus in Viewport does; `open_project` asks the window to show the opened project on its Modding tab

### Changed
- `set_selection`, the `remix_set_selection` MCP tool, is now `PUT /stagecraft/assets/selection` and takes `prim_paths` as a list in its body: a call that passed a path, or paths joined by commas, passes a list of them instead
- Deprecated `PUT /stagecraft/assets/selection/{prim_paths}`, which takes the prims comma-separated in the URL; REST clients keep it, as the `set_selection_in_path` operation, and it is not an MCP tool

## [4.3.0]
### Added
- Added the `get_prim_xform`, `set_prim_xform` and `get_stage_units` routes, and the `extended_selection` parameter of `get_prim_paths`

### Changed
- The `/stagecraft/lights` routes accept a path in an instance and act on the same prim in its model. Responses give the model paths
- `append_prim_reference_file_path`, `replace_prim_reference_file_path` and `override_textures` answer 422 when the edit target is outside the mod layer, such as after the mod layer is muted. Before, they wrote to that layer, which the game does not read

## [4.2.0]
### Added
- Added the `/stagecraft/lights` routes, which list, change, add and delete lights in batches

## [4.1.0]
### Added
- Added the `/stagecraft/tags` routes, which list, create, rename and delete tags, add prims to a tag or take them out in batches, and list a prim's tags

## [4.0.0]
### Added
- Added the `service_auto_save` setting: routes that change the stage save the project after they succeed, calls from code-mode blocks included
- Added `save_stagecraft_project`, which code mode calls to save the project again after it undoes a failed block
- Added `undo_stage` and `redo_stage` routes under `/stagecraft/stage`; they answer 409 while a multi-step edit, such as a code-mode block, holds the undo history
- Added the `get_recent_projects` route under `/stagecraft/project`

### Changed
- `open_project` refuses to replace a project with unsaved changes unless its new `force` parameter is set, as `close_project` does, auto-save on or off
- When `open_project` or `close_project` refuses, the error asks for a save of the project in the Remix window, since saving layers one by one leaves Kit's pending-edit flag up

### Fixed
- `get_layers` answers 422 instead of 500 when no project is open

## [3.0.1]
### Added
- Added an E2E test that a current-process ingest leaves the undo history unchanged

### Changed
- Reference route descriptions explain their result entries: holding prim, layer-relative path and layer

## [3.0.0]
### Changed
- REST requests default to the latest endpoint version and return HTTP 406 for unavailable versions.

## [2.0.2]
### Fixed
- The `remove_layer` and `mute_layer` descriptions now say they act on the whole layer and every edit in it, not just the selected prims, so they are not a substitute for deleting prims

## [2.0.1]
### Added
- Added an E2E test that queues a model ingestion through the REST API with the external process executor

### Changed
- Declared `omni.flux.validator.factory` and `omni.flux.validator.mass.core` as direct dependencies

## [2.0.0]
### Changed
- Moved the Toolkit REST routes here from the `.service` extensions, with no REST API change
- `ROUTE_SERVICES` registers `StageCraftService` and `IngestCraftService` at every startup

### Removed
- Removed the `agentic_enabled` setting

### Fixed
- Fixed the extension failing to restart after a hot reload

## [1.3.0]
### Added
- `routes/` package tree — `ingestcraft/` and `stagecraft/{assets,layers,project,textures}/`, each stagecraft area with a co-located `data_models/`. The packages hold no route
- `agentic_enabled` setting (default `false`) gating registration of `ROUTE_SERVICES` with the service factory

### Changed
- `CoreService` skips a configured service the factory does not hold, with an error log, instead of instantiating `None` and failing startup
- Documented the extension's role, settings and routes architecture in `docs/README.md`
- Clarified that the empty route registry adds no endpoints and existing services are independent of its registration setting

## [1.2.3]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.2.2]
### Changed
- Applied new lint rules

## [1.2.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.2.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.1.3]
## Changed
- Update variables and resource locations for extension testing matrix (ETM) compliance

## [1.1.2]
## Changed
- Update to Kit 106.5

## [1.1.1]
### Fixed
- Fixed tests flakiness

## [1.1.0]
### Changed
- Use generic factory instead of service-specific factory

## [1.0.0] - 2024-03-01
### Added
- Created
