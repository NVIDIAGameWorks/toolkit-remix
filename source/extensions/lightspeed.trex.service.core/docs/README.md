# lightspeed.trex.service.core

The single entry point for the Toolkit's REST surface. It defines the Toolkit's REST routes under `routes/`, registers
the top-level route services with `omni.flux.service.factory`, and mounts each configured service's router on the
`omni.services.core` app. `lightspeed.trex.mcp.core` adapts whatever this extension publishes into MCP tools; it
defines no route of its own.

## Responsibilities

- Define the Toolkit's REST routes, one `ServiceBase` per area under `routes/`.
- Register `ROUTE_SERVICES` with the service factory at startup.
- Instantiate each service named in `exts/lightspeed.trex.service.core/services` from the factory and register its
  router, tags and OpenAPI description.
- Install endpoint versioning from `omni.flux.service.factory` once per app. Use the vendor media type from the settings.
- When the extension shuts down, deregister the mounted routers, remove their OpenAPI tags and unregister the route
  services. Disabling then stops serving the REST API, and re-enabling or hot-reloading mounts each route exactly once.

## Non-Responsibilities

- **USD operations.** Routes delegate stage reads and writes to their backing core extensions:
  [lightspeed.layer_manager.core](../../lightspeed.layer_manager.core/docs/README.md)
  for projects and layers, `lightspeed.trex.recent_projects.core` for recent projects,
  [lightspeed.trex.asset_replacements.core.shared](../../lightspeed.trex.asset_replacements.core.shared/docs/README.md)
  for assets, prim transforms and lights,
  [lightspeed.trex.material_replacements.core.shared](../../lightspeed.trex.material_replacements.core.shared/docs/README.md)
  for materials, the material panel's actions and shader inputs, textures included,
  [lightspeed.trex.stage.core.shared](../../lightspeed.trex.stage.core.shared/docs/README.md)
  for the undo history, saving and the stage's units, and `omni.flux.custom_tags.core` for tags.
- **Asset conversion.** `lightspeed.trex.asset_pipeline.core` builds the job graphs and runs the conversion steps.
- **Anything MCP.** `lightspeed.trex.mcp.core` owns the `FastMCP` instance, the transport, and which
  routes become tools. This extension never imports it.
- **Flux services.** `MassValidatorService` registers itself from `omni.flux.validator.mass.service`; the ingestcraft
  routes mount it from the factory.

## Architecture

**`TrexCoreServiceExtension`** (`extension.py`) — owns the startup and shutdown lifecycle. It registers the route
services before constructing `CoreService`, so the configured names resolve, and unregisters them after destroying it.

**`CoreService`** (`service.py`) reads the `services` setting. It gets each named service from the factory and calls
`main.register_router` for each one. `_instantiate_services` logs an error for each unknown name and skips it.
Starlette does not accept new middleware after the app serves its first request. A new `CoreService` instance uses
the app's existing version middleware and vendor media type, and installs the OpenAPI generator again. `destroy`
removes the routers and OpenAPI tags that this instance added.

OpenAPI uses the latest operation for each endpoint. It lists the media types for the latest version first.

**`routes/`** — the route services, one package per area:

| Package | Service | Serves |
|---|---|---|
| `stagecraft/` | `StageCraftService` | `/stagecraft`, including the routers of the areas below |
| `stagecraft/project/` | `ProjectManagerService` | `/stagecraft/project` — open, close and read the loaded project; list recent projects |
| `stagecraft/layers/` | `LayerManagerService` | `/stagecraft/layers` — the layer stack and edit target |
| `stagecraft/assets/` | `AssetReplacementsService` | `/stagecraft/assets` — asset imports, prim paths, prim transforms, asset references, default asset directories, selection, viewport focus, materials and material panel actions |
| `stagecraft/textures/` | `TextureReplacementsService` | `/stagecraft/textures` — texture discovery, and texture overrides (version 1.0 of `set_material_inputs`) |
| `stagecraft/stage/` | `StageService` | `/stagecraft/stage` — undo and redo of the undo history, and the stage's units |
| `stagecraft/tags/` | `TagsService` | `/stagecraft/tags` — tag names, creation, renaming, deletion and prim membership |
| `stagecraft/lights/` | `LightsService` | `/stagecraft/lights` — the lights the game draws: list, change, add and delete them |
| `stagecraft/materials/` | `MaterialsService` | `/stagecraft/materials` — read and set shader inputs, textures included |
| `stagecraft/jobs/` | `JobsService` | `/stagecraft/jobs` — the shared job queue: list, follow, stop, retry, apply or revert, delete and reorder jobs, and start or stop the queue |
| `stagecraft/comfyui/` | `ComfyUIService` | `/stagecraft/comfyui` — list ComfyUI workflows and add a workflow's jobs to the job queue |
| `ingestcraft/` | `IngestCraftService` | `/ingestcraft` — mounts the `MassValidatorService` routes for the IngestCraft window |

Each stagecraft area also has a `data_models/` package for models a route owns. The stage, tags, lights, jobs and ComfyUI
areas hold their own models. The materials area owns its input-write request model and returns the material core's input models.
The assets area holds its import request and response models. The other areas take their models from their core extensions, so their packages are empty.

### Route behavior

- Layer tree, type-filtered and immediate-sublayer listings (`remix_get_layers`, `remix_get_sublayers`) read the
  service's configured USD context and report each layer's explicit `muted` state. After `remix_mute_layer`, query
  either one and check the target layer's `muted` boolean to verify the mute or unmute.
- `get_layers` and layer-membership validation reject a request with a 422 error when the configured USD context has no
  open stage. Open a project in that context before querying its layers or sublayers.
- `set_material_inputs` (`PUT /stagecraft/materials/inputs`) is version 2.0 of `override_textures`
  (`PUT /stagecraft/textures`). The older version stays for REST clients as `override_textures_v1_0`, deprecated, and it
  is not an MCP tool. Agents set textures with the other material inputs and lose `force`, which writes a texture that
  is not ingested when the expected current values match.
- Forced texture replacement requests must include `expected_current_textures` with one unique entry for every
  replacement target. The request succeeds only when those values exactly match the current edit-layer opinions; stale
  requests return HTTP 422 without modifying the layer.
- `PUT /stagecraft/textures`, `PUT /stagecraft/materials/inputs`, `PUT /stagecraft/assets/{prim_path}/xform`, the
  material actions and the light writes refuse with HTTP 422 when the edit target is not the mod layer or one of its
  sublayers. `PUT /stagecraft/textures` and `PUT /stagecraft/materials/inputs` also refuse a path inside a placement.
  An empty `PUT /stagecraft/textures` batch writes nothing and answers 200 on any edit target, unless, with
  `service_auto_save` on, the project save that follows it fails (500, see below).
- `PUT /stagecraft/layers/target/{layer_id}` accepts only the mod layer and its sublayers, excluding layers marked as
  unavailable edit targets.
- `open_project` and `close_project` refuse (403) to replace or close a project that has unsaved changes (layers with
  unsaved edits or Kit's pending-edit flag, which also stands for render settings: `Setup.has_unsaved_changes`)
  unless `force` is set, auto-save on or off. Saving the layers one by one, as `save_layer` and the Remix window's
  per-layer save do, leaves that flag up, so the error asks for a save of the project in the Remix window.
- After it opens a project, `open_project` asks the Remix window to show it (`GlobalEventNames.OPEN_WORKSPACE` with
  `LayoutFiles.WORKSPACE_PAGE`, which `lightspeed.trex.control.stagecraft` answers by loading the Modding tab when the
  Viewport window is not open); the headless app has no window to answer.
- `undo_stage` and `redo_stage` answer 409 while a multi-step edit, such as a code-mode block, holds the undo history
  (`Setup.holding_undo_history`), as the Remix window's Undo and Redo do nothing then.
- Tag routes require an open project and reject unknown tags, invalid names and occupied names with HTTP 422.
  Membership writes take batches and return all paths left in the tag. Adding requires existing prims; taking paths
  out also accepts stale targets whose prims are gone. Tag edits write the project's root layer regardless of the edit
  target. See [omni.flux.custom_tags.core](../../omni.flux.custom_tags.core/docs/README.md#known-limitations)
  for undo and other layers.
- Light routes require an open project. Changes, additions and deletions each take a batch as one undo step; a refused
  batch answers HTTP 422 and writes nothing. `delete_lights` answers with every layer that defined the lights, for a
  client that saves by hand. A light path or parent in an instance acts on the same prim in its model, and the
  responses give the model paths; `create_lights` also gives each new light's `instance_light_path` there.
- `get_prim_paths` with `selection=true` returns the selection extended to related prims. With
  `extended_selection=false` it returns only the selected paths, in selection order, and `prim_types` filters both.
- `set_selection` (`PUT /stagecraft/assets/selection`) replaces the selection with the prims in its body. It is version
  2.0 of `set_selection_in_path` (`PUT /stagecraft/assets/selection/{prim_paths}`, with the prims comma-separated in
  the URL). The older version stays for REST clients as `set_selection_in_path_v1_0`, deprecated, and it is not an MCP
  tool.
- `get_prim_xform` and `set_prim_xform` (`/stagecraft/assets/{prim_path}/xform`) read and set a prim's local
  translate, rotate and scale. `world_space` makes `translate` a world position for the prim's origin. The write
  refuses with HTTP 422 what the viewport gizmo refuses: instance roots, models and captured meshes. A prim inside an
  instance writes its model-side prim, so every instance of the model changes. A failed Kit write answers 500.
- `get_stage_units` returns the meters in one stage unit, read through the capture's scene scale, and the up axis. It
  answers 422 when no project is open.
- `GET /stagecraft/assets/{prim_path}/materials` lists the asset-side materials a prim draws with, each with its
  `source` (`game`, `asset` or `project`) and whether it is translucent, the prim's `own_material` (the one directly
  under it that it is bound to) and `covered_by`, the parent whose direct binding, stronger than its descendants, hides
  a material of the prim's own; a collection binding is not reported. A material gives itself. `POST` and `DELETE` on
  `/stagecraft/assets/{prim_path}/material` give a mod object a new opaque or translucent material of its own or
  delete it, and `PUT /stagecraft/assets/{prim_path}/material-type`
  converts a captured object's materials; they run the material panel's actions and answer 200 with JSON `null`.
  `material-type` converts only the prim's materials of the other type that have a material file (a reference) of
  their own, the ones the panel's conversion changes. They answer 422 for a prim from the capture sent to `material`,
  any other prim sent to `material-type`, or a conversion with no such material.
- `GET /stagecraft/materials/{prim_path}/inputs` returns a material's visible inputs with their values and MDL
  defaults, and answers 422 for a material without a shader. Its `search` keeps the inputs with every word in their
  name, label or texture file name, and `textures` keeps only texture inputs or only the others.
  `PUT /stagecraft/materials/inputs` sets at most 256 inputs as one undo step and answers 200 with JSON `null`, 422 for
  an invalid input path or value (a non-number in a vector, or a value outside the input's MDL hard range or choices),
  and 500 when the command fails.
  [lightspeed.trex.material_replacements.core.shared](../../lightspeed.trex.material_replacements.core.shared/docs/README.md)
  owns these checks and the panel's actions.
- `focus_in_viewport` frames prims in the Remix window's viewport through the event that Stage Manager's Focus in
  Viewport fires, so the window's rules apply: it refuses prims that are not `UsdGeom.Imageable`, such as materials
  (HTTP 422), and it moves off the capture's read-only game camera first. Only the viewport camera moves, as one undo
  step. When no viewport shows the project, it first sends the request `open_project` sends and waits for the window's
  Modding tab; without a viewport, as in the headless app, it answers 422, and 500 when the viewport could not move its
  camera.
- Job routes use the same queue and apply executor as the job queue window (`get_job_queue()`,
  `get_apply_executor()`), and the same stop, retry and delete rules (`omni.flux.job_queue.core` `actions.py`).
  `get_job` with `wait_seconds` (60 or less) answers when the job's state, progress or apply state changes, or when
  the time ends. `apply_job` with `apply=true` applies a job's output, and with `apply=false` declines a pending
  output or reverts an applied one. An apply or revert outside a block is one undo step. Unknown ids answer 404.
  If the job's state does not permit an action, the route answers 409. `apply_job` also answers 409 while an edit
  session holds the undo history. `GET` and `PUT /stagecraft/jobs/scheduler` read and set whether the queue starts
  queued jobs. Jobs in progress continue to run while the queue is stopped.
  Only the job detail route fills `output_files` with the files that a finished asset job published.
  Each UDIM texture output lists its published tile paths in `udim_tiles`. Other outputs use an empty list.
- `POST /stagecraft/assets/import` (`remix_import_assets`) queues one conversion graph per file. One request can mix
  models and textures. Open a local project first. Send absolute file paths in `items`. Set `asset_type` to `model` or
  `texture` on each item. For each texture, specify `texture_type`, such as `DIFFUSE`, `NORMAL_DX` or `SKYBOX`. If a
  file or the output directory is invalid, the request queues nothing. Set `output_directory` to an absolute path in
  the project outside `deps` (default: `assets/ingested`). Model items accept `skip_operations` (default `[]`) and
  `replace_udim_textures_by_empty` (default `true`), and texture items accept UDIM patterns such as `tile.<UDIM>.png`.
  Read each `output_job_id` with `remix_get_job`. Read first without a wait. Use `wait_seconds` only while a change
  is possible. In code mode, call `remix_get_job` directly, not inside `execute`.
  - **Failed:** `state` is `FAILED`, or `state` is `SKIPPED` and `output_files` is empty or null.
    Report `error_message` or, if it is null, `state_reason`. Stop. A skipped job with files can still Apply.
  - **Applied:** `apply_state.disposition` is `applied`. Use only files with `validation_passed: true`.
    Report validation failures. Do not use files that fail validation.
  - **Apply failed:** Report `apply_state.error_message` or `apply_state.reason`. Stop.
- `comfyui_run_workflow` builds the same job graphs as the AI Tools panel and adds them to the shared job queue. It
  does not wait and does not apply. It returns `graph_ids`, `job_ids`, `apply_job_ids`, and `skipped_prims` with exclusion reasons.
  `job_ids` contains every job in graph execution order, with ComfyUI generation first.
  Follow these ids with `remix_get_job`. Generation progress belongs to the ComfyUI job. Stop it with `remix_stop_job`.
  An accepted Run also lets waiting ComfyUI jobs of the same context and server start, for example jobs from before
  a restart. `remix_get_job` reports in `state_reason` why a `QUEUED` job cannot start.
  `apply_job_ids` contains only jobs with an apply binding. Use these ids with `remix_apply_job`.
  Submission does not change the panel's workflow, inputs or preset. Refused inputs answer 422.
  An unavailable ComfyUI server answers 503. A request during another ComfyUI operation answers 409.
- `comfyui_list_workflows` reads the server's workflows again on each call. An input's `description` comes from its
  tooltip, if set. Its `default` contains the active preset's resolver label and all its parameter values.
  Read `resolvers` for each accepted label and its parameter types, choices, and defaults on a new resolver.
  Check `requires` for allowed resolver labels on other input port IDs. Do not select an option with `unavailable_reason`.
  A `stage_wide` option, as default or override, processes every matching prim in the stage and ignores `prim_paths`.
- In `comfyui_run_workflow`, send overrides by port ID or unique input name. Set `resolver` to the selected label.
  Send values by name in `parameters`, for example `{"resolver": "Constant", "parameters": {"value": 2.0}}`.
  Use enum member names such as `DIFFUSE` and absolute paths for files. Omitted inputs keep their preset values.
  If you select the preset resolver, omitted parameters keep their preset values. Other resolvers use their own defaults.
- With `service_auto_save` on, a route that changes the stage (`auto_save_after` in `saving.py`) saves every changed
  layer after it succeeds, a call from a code-mode block included. Each apply or revert of a queue job, automatic ones
  included, also saves (`subscribe_job_auto_save` in `saving.py`). A save that fails answers 500 and says the change
  was applied. The save writes the whole layer, so it overwrites what another program wrote to the same file since the
  project was opened. Code mode saves the project again after it undoes a failed block (`save_stagecraft_project`).
  Both saves first wait until Kit has written each layer's mute into the root layer, which it does an update after the
  mute (`Setup.wait_for_mute_records`), and a cancelled request still gets its save.

## Settings

- `exts/lightspeed.trex.service.core/header`: the vendor media type for endpoint versions. The default is
  `application/lightspeed.remix.service+json`. The first `CoreService` instance sets this value for the app.
  Restart the app to apply a change.
- `exts/lightspeed.trex.service.core/services`: the list of services to mount. Each entry needs
  `name` (the class registered with the service factory), `context`, `title` and `description`.
  An entry naming a class the factory does not hold is skipped, not fatal.
- `exts/lightspeed.trex.service.core/service_auto_save`: save the project after every route that changes the stage
  succeeds, calls from code-mode blocks included, default `false`. The headless app turns it on. It is read for each
  change, so a change to it takes effect without a restart. It is separate from the windowed Toolkit's timed autosave
  (`lightspeed.event.autosave`).
