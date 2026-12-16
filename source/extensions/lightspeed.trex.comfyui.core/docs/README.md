# lightspeed.trex.comfyui.core

Core ComfyUI integration for RTX Remix Toolkit. The extension owns server access, workflow contracts, graph creation,
file transfer, persistence, and output Apply behavior.

## Responsibilities

- Connect to an external ComfyUI server and load RTX Remix workflows.
- Parse tagged inputs and outputs from workflow metadata.
- Resolve texture and mesh inputs from a selection, the stage, or a Constant.
- Upload textures and models through the ComfyUI input image endpoint.
- Upload `.usd`, `.usda`, and `.usdc` layers with their file dependencies. Preserve source layers and remap copied asset paths.
- Download image results from the `images` history channel and mesh results from the `3d` history channel through the ComfyUI view endpoint.
- Select the texture or asset pipeline from tagged output metadata.
- Build one typed job graph for each resolved source candidate.
- Register all job, result, resolver, target, receipt, and handler codecs.
- Apply texture and model changes only at one terminal graph job.

## Non-Responsibilities

- Does not render the AI Tools UI. `lightspeed.trex.comfyui.widget` owns that surface.
- Does not execute or store the shared queue. `omni.flux.job_queue.core` owns that work.
- Does not refresh Apply work when a project opens or closes. `ApplyStageWatcher` in
  `lightspeed.trex.asset_pipeline.core` does that for every stage target.
- Does not define Remix model and texture processing steps. `lightspeed.trex.asset_pipeline.core` owns them.
- Does not define general texture or reference mutations.
- Does not implement tagging outputs until the RTX Remix node pack defines their result contract.
- Does not install or manage a ComfyUI process.

## Architecture

```text
ComfyUICore
    |
    +-- texture outputs --> ComfyUIJob --> texture processing (terminal texture Apply)
    |
    +-- one mesh output -> ComfyUIAssetJob --> Prepare --> textures --> mesh (terminal asset Apply)
```

### Key Classes

- `ComfyUICore` resolves candidates and builds output-driven graphs for one USD context.
- `ComfyUICore.prepare_submission(prim_paths)` returns a `ComfyUISubmission` with only valid graphs.
  `skip_reasons` preserves the exact reason from each excluded graph's first job, in preparation order.
  `submit_prepared_submission` adds the valid batch in one queue transaction and returns a `ComfyUISubmissionResult`.
  The first graph job generates the ComfyUI output. UI callers register that job with the shared result notifier.
  UI callers use `post_submission_notification` from `omni.flux.job_queue.widget.notifications` to report accepted graphs and skip reasons.
  `get_retarget_state` returns a `ComfyUIRetargetState` for the Retarget action.
- `ComfyUIAPI` uploads inputs, submits prompts, reads history, downloads declared files, and cancels prompts.
  Cancellation retries requests and queue checks until a valid response confirms removal, without a time limit.
- `WorkflowOutput` stores Apply Behavior and Texture Type.
- `SelectedMeshResolver` stores input Reference Selection: All references of the mesh, or only the Selected one.
- `AllStageMeshesResolver` uses that input choice for every mesh with external references in the stage.
- `ComfyUIJob` returns a texture pipeline request.
- `ComfyUIAssetJob` returns a mesh pipeline request. Standalone texture outputs travel in `extra_textures`.
- The mesh graph has four jobs: ComfyUI generation, Optimization preparation, Texture optimization, and Mesh optimization.
- `MeshOptimizationResult` contains the optimized model and its `texture_result` for asset Apply.
- `ComfyUITextureApplyHandler` replaces only configured texture outputs.
- `ComfyUIAssetApplyHandler` adds or replaces model references through `Setup` and replaces textures in one undo group.
- Constant-only asset graphs use the terminal asset Apply handler for metadata. They do not mutate the stage.

### Request-Owned Workflows

`list_workflows()` reads fresh server workflows with active preset defaults and a reason when the queue cannot run one.
The panel and requests use the same workflow loader and graph builder.

`prepare_submission(prim_paths, workflow=workflow)` uses explicit targets and a request-owned workflow.
It copies the workflow before it resolves inputs. The panel keeps its workflow, resolver instances, inputs, and preset.
`submit_prepared_submission` adds all valid graphs in one queue transaction.
`queue_workflow(name, prim_paths, inputs, source_type=None)` loads the workflow, validates its inputs, and adds jobs to the queue.
Use port IDs or unique input names as keys and `(resolver_label, parameters)` pairs as values.
For example, `{"1.inputs.model": ("Selected Mesh", {"reference_selection": "ALL"})}` uses all
references of a selected mesh. Use enum member names.
For a Constant file, supply its absolute path to authorize the upload. An inherited file value can use a file
that another input in the same run authorizes for the same upload type.
Omit an input to keep its preset. If you use the same resolver label, you keep preset values for parameters you omit.
A different resolver uses its default parameters.

`get_input_options(workflow)` returns `ResolverOption` records by port ID in catalog order. Each `resolver_type` has
a `description`. The `requires` field gives the accepted resolver labels for other inputs by port ID.
The `unavailable_reason` field explains why the workflow cannot use an option.

The request does not change the panel connection or catalog. After the queue accepts a request, jobs of the same
context that are saved for the request's verified server can start, also jobs from before a restart.
A refused request grants nothing. A disconnect clears the permission.
`ComfyUIBusyError` refuses an overlap or a change to the connection, project, or edit layer before enqueue.
Supply `prim_paths` when the inputs need a selection. Stage-wide inputs ignore the selection.
`ComfyUISubmission.skipped_prims` reports excluded selections in request order or excluded stage candidates.
The shared queue controls execution and Apply. The request itself does not write to the stage.

`lightspeed.trex.service.core` exposes this API at `/stagecraft/comfyui/workflows` and `/stagecraft/comfyui/workflows/run`.
Its MCP tools are `remix_comfyui_list_workflows` and `remix_comfyui_run_workflow`.
The run response returns all `job_ids` in the queue's committed order and the subset `apply_job_ids` with an Apply binding.
Follow generation through the first ComfyUI job with `remix_get_job`. Stop that job with `remix_stop_job`.
Use `apply_job_ids` with `remix_apply_job`. The job tools also support decline, retry, reorder, and deletion.

### Input Contract

- `texture_file_path` and `mesh_file_path` inputs use their semantic getters. Selected Texture and Selected Mesh are
  the defaults.
- Every other `remix_type`, for example `prompt`, `auto`, or a value from a newer node pack, has no semantic getter.
  The input offers the getters of its primitive type, and Constant is the default.
- A primitive `type` that the Toolkit does not know uses the JSON type of the workflow value: text, integer, float,
  or boolean. A linked value uses text.
- A workflow value that does not match the input type gives an empty Constant of that type.
- A float input accepts an integer value, for example `1`, because ComfyUI saves a whole float as an integer.
- Only malformed metadata skips an input, for example a `type` or `remix_type` that is not a string.

### Output Contract

- `texture_file_path` outputs use the texture pipeline.
- `mesh_file_path` selects the asset pipeline. A workflow can have only one mesh output.
- A workflow can also have multiple texture outputs.
- The output node ID is the stable processing key. Texture Type remains editable and does not define identity.
- Every tagged file output produces exactly one final file.
- Mesh inputs offer Selected Mesh, All Meshes, and Constant. Replace does not accept a Constant mesh input.
- When a mesh input is present, Selected Texture requires Selected Mesh, All Textures requires All Meshes, and
  Constant texture requires Constant mesh.
- A workflow with only Constant inputs creates one job that is processed but not applied. A workflow without a mesh
  input seeds its owners from the selection, or from every stage mesh when an input is All Textures.
- Reference Selection is a mesh input setting, not an output setting. **All** uses every reference of the mesh.
  **Selected** uses only the reference that composes the picked prim, and rejects a pick that is under none.
  Selected Mesh defaults to **Selected**. All Meshes defaults to **All**.
- Replace (default when the workflow has a mesh input) upscales each selected reference in place. The references of
  a mesh are the ones authored on the `mesh_<hash>` prim plus the ones on its marked `ref_<id>` children, which is
  what the Selection panel lists. Picking any prim under any of them selects the mesh. With Reference Selection
  **All**, a mesh with four references submits four jobs, and each job replaces the reference it was created from.
  A reference on the `mesh_<hash>` prim is replaced by a new marked `ref_<id>` child that composes the result. A
  reference on a `ref_<id>` child is swapped on that child: the child keeps its path, no sibling is created, and
  no empty `ref_<id>` prim remains. Replace requires a mesh input, so a text- or image-to-mesh workflow defaults to
  Append.
- Append adds the result beside the source reference. It does not need a reference choice.
- Do Nothing still processes and publishes the file. It does not change the stage.
- Constant-only sources publish local or remote `.meta` sidecars without stage mutation.
- Metadata sidecars record the pipeline's actual `validation_passed` outcome.
- Asset workflows publish standalone texture outputs beside the optimized model in the same output directory.

### Released Records

Queue records from version 3.0.5 retain their texture input bindings and `ComfyUIJobApplyHandler` identity.
The released handler uses the current texture Apply behavior.
Constant asset graphs use one Apply state for mesh and texture metadata. Revert restores both sets of sidecars together.
These graphs retain the captured project target but do not change stage references or texture fields. That target is
deliberate: a Constant-model job has exactly one Apply, one Revert, and one Apply policy, like every other asset job,
so its sidecars publish only while the submitting project is open and follow the global automatic Apply setting.
Publishing after the project is closed or switched is not supported.

### Apply Safety

Apply captures the project, edit layer, texture fields, and sidecar content before mutation. Reapply accepts only the
original or applied state: every owner has a Remix reference child that composes the generated model (or, for a
`ref_<id>` owner replaced in place, the owner itself composes it and carries this job's marker), or none does.
A failed Apply undoes its undo group and restores the sidecar content. Revert restores the original texture fields
and sidecars.

For Replace on an ordinary owner, Revert deletes the generated child and restores the sources at their saved
positions on the owner. Older jobs without positions restore their sources at the front of the list. On a
`ref_<id>` owner replaced in place, Revert restores the source in the generated reference's slot.

Revert preserves unrelated items in an ordinary owner's explicit reference list. If an edit changes an applied
Replace owner's list type, Revert reports a conflict and leaves the project unchanged.
