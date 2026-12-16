# Agentic Remix — Design Overview

How an AI agent drives RTX Remix and where the service implementation lives.

Read this before any other document in this directory.

---

## 1. What it is

An agent — Claude Code, a local model, anything that speaks MCP — connects to a running RTX Remix
Toolkit and edits a mod by calling tools. The Toolkit reads and writes the project's USD through
its existing REST services.

```text
 user  ──▶  agent with modding skill  ──MCP──▶  RTX Remix Toolkit
```

The agent reaches the Toolkit over MCP, which fronts the REST API that writes the mod's USD.
[How a tool comes to exist](#3-how-a-tool-comes-to-exist) has that path in full.

This guide covers the MCP server, REST services, headless launcher and modding skill implemented
in this repository.

---

## 2. The service stack
**RTX Remix serves MCP from the Toolkit.** [`lightspeed.app.trex.base.kit`](../../source/apps/lightspeed.app.trex.base.kit) enables
`lightspeed.trex.service.core` and `lightspeed.trex.mcp.core`. The Toolkit serves MCP
over Streamable HTTP, preferring `127.0.0.1:18014/mcp/` with fallback limited to ports `18014–18019`.
On Windows, it publishes the selected endpoints in a per-user
[discovery manifest](../../source/extensions/lightspeed.trex.mcp.core/docs/README.md#discovery-manifest).
[Finding the MCP server](../../docs/howto/learning-mcp.md#finding-the-mcp-server-information) explains how to find the
selected endpoint. Its tools come from selected `/stagecraft/*` operations —
project lifecycle, layers, asset import, asset references, texture overrides, tags, lights, prim transforms, materials,
stage units, viewport focus, the shared job queue and ComfyUI workflows. Agents import files with
`remix_import_assets`. See [Asset import](#asset-import) for the request body.
`lightspeed.trex.service.core` serves every one of them from its `routes/` package.

`omni.flux.service.factory` owns `ServiceBase` and the service plugin registry. Both app hosts
serve the same routes.

**The tool manifest is narrower than the route list.** `mcp.core` builds tools from filtered OpenAPI operations. The
filter drops, among others, the transport's own health, readiness, status and asyncapi endpoints, OpenAPI metadata
endpoints, and the root-level UI-automation endpoints matched by `_CURATED_ROUTE_MAPS`. Reads become tools too.

The curation is a **deny-list, not an allow-list**: a capability that lands a new route prefix
becomes a tool without also having to edit `mcp.core`.

### It runs in the GUI too

Dependencies propagate from `trex.base`, so the **windowed Toolkit serves MCP and REST as well** —
headless is a second host for the same stack, not the only one. Two consequences:

- **Never write "headless" into anything a model reads.** Tool descriptions and
  the published skill are shared by both hosts.
- **The source app dependencies enable MCP in both hosts.** `trex.base` declares `mcp.core`,
  and `stagecraft.headless.kit` also declares it directly. Wait for the server's readiness log
  before connecting.

---

## 3. How a tool comes to exist

```text
   AGENT  (MCP client)
     │  MCP over Streamable HTTP — 127.0.0.1:18014/mcp/
     ▼
   lightspeed.trex.mcp.core
     FastMCP.from_fastapi(app, route_maps=...)   builds tools from filtered OpenAPI operations
     mcp.mount(rest_api_mcp, namespace="remix")
     │ reflects the active REST schema
     ▼
   lightspeed.trex.service.core
     registers ROUTE_SERVICES (StageCraftService, IngestCraftService) with omni.flux.service.factory
     mounts StageCraftService and IngestCraftService from its `services` setting
     │ route handlers delegate to Toolkit core extensions
     ▼
   Toolkit core extensions / omni.kit.commands
     │
     ▼
   OpenUSD stage and layers  →  save layer to disk
```

`StageCraftService` mounts `ProjectManagerService`, `LayerManagerService`,
`AssetReplacementsService`, `TextureReplacementsService`, `StageService`, `TagsService`, `LightsService`,
`MaterialsService`, `JobsService` and `ComfyUIService`, each from its own package under `routes/stagecraft/`.
`IngestCraftService` mounts `MassValidatorService`, which `omni.flux.validator.mass.service` registers. These services
supply the project, layer, asset, asset import, texture, tag, light, material, undo-history, job-queue and ComfyUI
operations. `AssetReplacementsService` reads an
object's materials, gives an object its own material or takes it off, and converts a material between opaque and
translucent, through the material replacements core's material panel actions; `MaterialsService` reads and sets a
material's inputs through the same core. **`mcp.core` declares no REST route.** It reflects the active
FastAPI app's schema.

**Apart from code mode's tools, nothing in this repository registers an MCP tool by hand.** The transformation is
schema-driven:

```text
 @self.router.get(...)  →  FastAPI  →  /openapi.json  →  FastMCP.from_fastapi
     operation_id  ──────────────────────────────────►  the tool's name
     description=  ──────────────────────────────────►  what the model reads
     Pydantic request/response models  ──────────────►  the JSON schema
```

- **`description=` is a prompt, not a docstring.** It is the only thing telling a model when to
  reach for the tool. Write it for the model.
- **`operation_id` is API surface.** Renaming one is a breaking change for every agent and every
  published skill.

### Code mode

With `/exts/lightspeed.trex.mcp.core/sandboxed_code_mode` on, clients list `search`, `get_schema`, and `execute`.
They also list `remix_undo_stage`, `remix_redo_stage`, `remix_get_job`, and `remix_apply_job` for direct calls.
`execute` runs model-written Python in the Monty sandbox, a separate `monty` worker process that reaches Remix only
through `call_tool("remix_<name>", {...})`: no `pxr`, no `omni`, no files, network or processes.
Every capability an agent uses is therefore a route.

- A block is one step in Kit's undo history, and a block that raises is undone as a whole, along with edits made
  elsewhere while it ran, unless it opened or closed a project; the error says so. Undo
  and Redo, in the Remix window and through the undo tools, are refused while a block runs.
- One block runs at a time, and so do a block's calls; a block sent while another runs fails with nothing run. Each
  block gets 30 s of its own run time, 10 s of sleep, 100 MB and 50 calls.
- How blocks save, switch projects and interact with the undo tools and the Remix window's Undo is described in the
  `lightspeed.trex.mcp.core` README, "Code mode".
- The setting is on by default in every app; set it to `false` to list every `remix_*` tool instead.

### Job queue

The job queue is shared. Asset import and ComfyUI workflows add their work to it, and agents follow and control that
work with the same job tools. `JobsService` exposes the same queue as the AI Tools and Job Queue panels:

- `remix_list_jobs` (`GET /stagecraft/jobs`) lists graphs in queue order and their jobs.
  Each job includes its id, name, state, progress, error and apply state.
- `remix_get_job` (`GET /stagecraft/jobs/{job_id}`) reads one job. Read it first without a wait. While the job or
  automatic Apply can still change, set `wait_seconds` to wait up to 60 seconds for a change.
- `remix_stop_job` and `remix_retry_job` use `POST /stagecraft/jobs/{job_id}/stop` and `/retry`.
- `remix_apply_job` uses `POST /stagecraft/jobs/{job_id}/apply` with `{"apply": true}` to apply or re-apply output.
  `{"apply": false}` declines pending output or reverts applied output. Only stage edits add a stage Undo step.
- `remix_delete_job_graphs` and `remix_reorder_job_graphs` take `{"graph_ids": [...]}`.

For a model import, the job identified by `output_job_id` reports `WAITING_FOR_DEPENDENCIES` while earlier jobs wait.
Do not submit the job again to check its progress.

`auto_apply` is on by default. Call `remix_get_job` and `remix_apply_job` directly, not inside `execute`.
A block holds the Undo group open. A job wait outside the block does not extend that Undo group.
Job routes return 404 for an unknown ID, 409 when the job state forbids the action, and 422 for a bad request.

### Asset import

Open a local project first. Use `remix_import_assets` or version `2.0` of `POST /stagecraft/assets/import`.
Use absolute file paths. One request can contain models and textures:

```json
{
  "items": [
    {"asset_type": "model", "path": "C:/a/rock.fbx"},
    {"asset_type": "texture", "path": "C:/a/rock_d.png", "texture_type": "DIFFUSE"}
  ]
}
```

Each texture requires `texture_type`. If the user did not specify a texture's type, ask the user. Do not guess.

Each request must contain at least one item. If any item fails validation, the route returns 422 and queues nothing.

Use these options only if the user asks for them. Otherwise, omit the optional fields and use literal texture paths.

- `output_directory` applies to the full request. Use an absolute path inside the project, but not in `deps`.
  The default is `assets/ingested`.
- For a model, `skip_operations` accepts `scale_normalization` and `root_wrapping`.
  Skip `scale_normalization` to keep the geometry scale. Skip `root_wrapping` only if the model has a valid default prim.
- For a model, `replace_udim_textures_by_empty` defaults to `true` and writes empty shader inputs for UDIM textures.
  Set it to `false` to reference the published tiles with a `<UDIM>` pattern.
- A texture path can contain `<UDIM>`. The pattern must match at least one readable tile.
  Each output's `udim_tiles` lists all its published tile paths in sequence order. The list is empty for other files.

The route adds one graph to the job queue per file. The response lists `input_path`, `graph_id`, `job_ids`, and
`output_job_id` for each file in request order. Follow each `output_job_id` with `remix_get_job`.
Use only files that passed validation after Apply. An import publishes files and sidecars. It does not edit a stage layer.

### ComfyUI

Use `ComfyUIService` to find and submit exported workflows:

- `remix_comfyui_list_workflows` reads the server's workflows, including `name`, `source_type`, display name,
  description, queue support and its reason, inputs and outputs. Each input lists its port ID, name, type,
  `description`, `default` (resolver and parameters from the active preset), and `resolvers`.
  Each resolver option gives its `label`, `description`, `parameters` (names, types, choices if any, and defaults),
  `requires`, `stage_wide`, and `unavailable_reason` if unavailable. An unavailable server returns `unavailable` and
  a hint.
- `remix_comfyui_run_workflow` takes `name`, `prim_paths`, and `inputs`. Use a port ID or unique input name as each key.
  Set each value to `{"resolver": "<listed label>", "parameters": {"<name>": <value>}}`.
  Use only listed labels and parameter names.
  Use a listed choice if the parameter has choices. Do not select an option with `unavailable_reason`.
  For each `requires` entry, set the named input to one of its labels.
  If a selected or default option is `stage_wide`, the run processes every matching prim in the stage and ignores
  `prim_paths`. For a request about selected objects, override each stage-wide default. For a whole-stage request,
  ask the user to confirm the stage-wide change first.
  Omitted inputs keep the active preset. The preset label keeps preset parameters unless you specify new values.
  Other labels start with the listed parameter defaults. If both sources hold the name, ask the user to choose
  the source. Pass that `source_type`.

Submission adds jobs to the job queue and returns `graph_ids`, `job_ids`, `apply_job_ids`, and `skipped_prims` with exclusion reasons.
It does not wait or apply output itself. `job_ids` contains every job in graph execution order, with ComfyUI generation first.
Follow these ids with `remix_get_job`. Generation progress belongs to the ComfyUI job. Stop that job with `remix_stop_job`.
`apply_job_ids` contains only jobs with an apply binding. Use these ids with `remix_apply_job` to apply, decline, or revert output.
Use the job tools to retry or delete work. Do not submit the workflow again to follow its progress.
See {download}`Driving Remix with the direct tools <../../skills/rtx-remix-modding/references/tool-mode.md>` and
{download}`Driving Remix through code mode <../../skills/rtx-remix-modding/references/code-mode.md>` for scope checks and
verification for each output type.

### Building a route for code mode

A route reaches agents as a tool that blocks call, so:

- Keep `description=` to what the route does and the one constraint a caller must know before calling it, in a sentence
  or two. In code mode a model reads it only through `search` or `get_schema`, which a model may skip; the skill and the
  route's refusal message carry the rest. With code mode off every route is a listed tool, and Claude Code cuts a
  description over 2,048 characters without telling the model.
- Return plain JSON a block can index, and errors that say what to do next.
- Give bulk work a route that takes many items: a block that calls a route once per prim runs into the call limit.
- Add the route's recipe to `skills/rtx-remix-modding/references/code-mode.md` and a case to the skill's evals. A
  test in `mcp.core` fails when the skill names a `remix_*` tool the server does not list, so rename the skill's
  mentions with the route.

---

## 4. Route registration

`TrexCoreServiceExtension` registers the top-level route services in
[`ROUTE_SERVICES`](../../source/extensions/lightspeed.trex.service.core/lightspeed/trex/service/core/routes/__init__.py)
with the service factory, then `CoreService` reads its `services` setting, resolves each class
through the factory and registers its router. The default entries are `StageCraftService` with the
default USD context and `IngestCraftService` with the `ingestcraft` context. An unresolved service
name logs an error and is skipped.

`ROUTE_SERVICES` in `routes/__init__.py` lists `StageCraftService` and `IngestCraftService` and
registers them at every startup. Each route area under `routes/stagecraft/` has a `data_models/`
package for models its routes own; the stage area's holds the undo, redo and stage units models, the tags area's holds
the tag request and response models, the lights area's holds the light request and response models, and the materials
area's holds the material input request model and returns the material replacements core's material input models. The
other areas take their models from their core extensions, so their packages are empty.

[Implementing REST Service Endpoints](../patterns/services.md) documents the service class,
factory registration and router mounting patterns used by this repository.

---

## 5. The published Agent Skill

MCP supplies *tools*. The server also sends short server instructions, set in
[lightspeed.trex.mcp.core](../../source/extensions/lightspeed.trex.mcp.core/docs/README.md#responsibilities), that say
what it drives and how its tools fit together. A skill supplies the behavioural *instructions*. The
{download}`RTX Remix Modding Agent Skill <../../skills/rtx-remix-modding/SKILL.md>` teaches a general
coding agent how to use Remix and holds the behavioural rules. It is written by hand.

[Using the modding skill](../../docs/howto/learning-mcp.md#modding-skill)
describes the installation layout and client discovery requirements.

Agents use skill descriptions to select which skill to load. Repository wrappers point to
the published `SKILL.md`, whose prerequisites apply before any edit. Descriptions select the
skill; they do not load its supporting reference files. A Markdown link alone does not put the
linked content into the agent's context.

`SKILL.md` directs the agent to read the applicable recipes before it uses the tools:

- Code mode: {download}`Driving Remix through code mode <../../skills/rtx-remix-modding/references/code-mode.md>`
- Direct tools: {download}`Driving Remix with the direct tools <../../skills/rtx-remix-modding/references/tool-mode.md>`

These recipes are instructions for the agent. They are not MCP prompts or client slash commands.

Why each behavioural rule is worded the way it is — including the incidents that produced them —
is in the {download}`agent skill rule rationale <../../.agents/rules/agent-skill-rules.md>`.
Read it before trimming `SKILL.md`.

**A skill only reaches agents that load it.** Unsupported operations such as deleting a prim are
refused in `SKILL.md` and routed to the Toolkit GUI, but an agent that answers without opening the
skill never sees that rule, so skill wording cannot cover those runs.

**The skill describes only what actually ships.** A rule about a tool belongs in the merge request
that introduces that tool, together with the test that pins it — not written ahead of time.

---

## 6. What the repo covers

- `mcp.core` exposes the curated REST operations as MCP tools.
- `mcp.core` serves the tools through code mode (`sandboxed_code_mode`, on by default).
- `service.core`'s StageCraft routes expose project lifecycle (open, close and recent projects), layers, asset
  import, asset references, texture overrides, tags, lights, prim transforms, materials, stage units, viewport focus in
  the Remix window, undo and redo of the undo history, the shared job queue, and ComfyUI workflow discovery and
  submission.
- `stagecraft.headless.kit` and its launchers run the service stack without a window.
- The published modding skill includes asset import, model replacement, asset-reference, tagging, light, prim
  transform, material, viewport and ComfyUI recipes, shared queue instructions and an evaluation suite.

---

## Related documents

To drive a running Toolkit, add the endpoint it logs to your MCP client.

- [Headless RTX Remix](headless-remix.md) — running the headless app, and its limitations
- [Using AI Agents with MCP](../../docs/howto/learning-mcp.md) — pointing an MCP
  client at a running server
- [Implementing REST Service Endpoints](../patterns/services.md) — the general `ServiceBase` /
  REST service pattern in this repo
- [`lightspeed.trex.service.core`](../../source/extensions/lightspeed.trex.service.core/docs/README.md)
  — what the extension owns, its `routes/` layout and every setting it reads
