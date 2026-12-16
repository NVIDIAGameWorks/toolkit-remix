# lightspeed.trex.asset_replacements.core.shared

Shared asset replacement logic for StageCraft: captured prims' asset references, textures and instances, skinned
replacement repair, clipboard light duplication, and the lights the game draws.

## Responsibilities

- Read and change captured prims' asset references, list their instances and textures, set the selection, and frame
  prims in the viewport.
- Read a prim's transform, and set it with the rules of the viewport gizmo.
- Remap a skinned replacement's joints onto the captured skeleton and repair its scale.
- Duplicate lights through the clipboard, resolving mesh, descendant and instance selections to their asset roots, and
  report each copy and paste to the console.
- List, change, add and delete the lights the game draws.

## Non-Responsibilities

- REST routes and request validation: `lightspeed.trex.service.core`.
- The layer stack and which layers form the mod: `lightspeed.layer_manager.core`.
- New-light defaults: `omni.flux.utils.common.lights`.
- Showing a viewport and moving its camera: `lightspeed.trex.service.core`'s focus route asks the window to show the
  Modding tab, which `lightspeed.trex.control.stagecraft` answers, and `lightspeed.trex.viewports.shared.widget` answers
  the frame request.

## Architecture

**`Setup`** (`setup.py`) — captured prims' paths, instances, textures and asset references, the selection, and
clipboard light duplication. `get_prim_paths_with_data_model` returns the selection extended to related prims, or with
`extended_selection=False` only the selected paths, in selection order. `set_prim_xform` sets a prim's local values,
or a world position, through `filter_transformable_prims`, the gate of the gizmo, teleport and the Properties pane. It
refuses instance roots, models, captured meshes, and an edit target outside the mod layer. A prim inside an instance
writes its model-side prim, so every instance of the model changes. `get_xform_with_data_model` and
`set_xform_with_data_model` wrap it for the REST API, and read the local values, the world position, the world box the
viewport frames, and the instance and model of the prim. `frame_prim_paths_with_data_model` frames prims through the
viewport frame request that Focus in Viewport fires.
Instance lookup uses the first complete capture name in the prim path. It uses that name's hash to find
instances and retains the rest of the path under each matching instance.
Layer transfers remove empty source overrides and reserve those ancestors so undo can restore the original hierarchy.

**`SkeletonReplacementBinding`** and **`repair_skinned_replacement_scale`** (`skeleton.py`) — joint remapping and
scale repair for skinned replacements.

**`LightsCore`** (`lights/`) — the lights the game draws: under `/RootNode/lights/light_<HASH>` and inside models that
draw a mesh. Values are read the way the runtime does: `inputs:` names before legacy ones, the capture's value for a
game light the project only overrides, clamped to the runtime's ranges. A batch of changes, additions or deletions is
checked whole before anything is written and is one undo step; only lights the project added can be deleted. A path
in an instance acts on the same prim in its model, and the results give the model paths; `get_instance_light_path`
gives a new light's path in the instance its parent was given in.

## Known limitations

- A batch Kit fails partway through keeps what it did before the failure, in the same undo step.
- Muted layers are outside the stage: a delete leaves a muted layer's copy of a light, which unmuting brings back.
