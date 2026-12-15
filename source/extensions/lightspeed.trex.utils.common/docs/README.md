# lightspeed.trex.utils.common

Provides shared utility helpers for StageCraft extensions.

## Responsibilities

- Classify Remix prims and resolve shared selection and authoring targets.
- Resolve particle emitters and eligible mesh and material creation targets from composed selections.
- Provide camera authority and inspection-camera helpers.

## Non-Responsibilities

- Build property panels or own UI selection callbacks.
- Create particle systems or apply property edits; callers use the owning USD commands and property models.
- Validate particle playback in game.

## Architecture

`prim_utils` owns Remix prim classification and prototype lookup. `particle_utils` uses those helpers to resolve
particle selection policy for property panels and other consumers without depending on a widget extension.

## Particle emitter selection

`resolve_particle_selection()` returns existing emitters and unconfigured selections using supported authoring paths.
An emitter on the supported mesh authoring target takes precedence over an emitter on its effective bound material.
Particle schemas authored only on instance meshes are unsupported and do not suppress creation on the mesh prototype.

Material bindings are resolved on the original selected mesh so overrides and explicit unbinding remain authoritative.
An instance-path material maps through `get_prototype()` to the material at the same relative path under
`/RootNode/meshes/mesh_HASH`. Editing, creation, pinning, and definition transfer use that canonical material.
Directly selecting an instance-path material uses the same mapping. Global materials keep their existing paths.
A particle schema present only on an instance-path material copy does not suppress creation on its canonical material.
If the canonical counterpart is missing or is not a material, no material target is returned; otherwise eligible mesh
creation is unaffected. Material mapping follows the Remix instance/prototype layout without chasing external reference
arcs.

`get_particle_creation_targets()` returns `ParticleCreationTargets` with named `meshes` and `materials` fields.
Unconfigured selections retain their instance binding context until this call resolves mesh prototypes and canonical
materials for creation. Each field contains eligible, deduplicated prims that callers can pass directly to creation
commands. Material-bind subsets and unbound meshes provide no material target.

For the property panel workflow, see
[lightspeed.trex.properties_pane.particle.widget](../../lightspeed.trex.properties_pane.particle.widget/docs/README.md#emitter-selection-and-creation).

## Property Transfers

`prim_utils.get_transferable_property_specs()` filters authored specs against the eligible source layers.
Pass `additional_stacks` to apply override precedence independently to each composed property and return unique
layer and authored path pairs.

## Camera Authority

Capture game-camera helpers keep `/RootNode/cameras/Camera` and legacy `/RootNode/Camera` as read-only capture data.
Use these helpers to copy capture camera data to `/OmniverseKit_Persp`, clear stronger game-camera opinions, and redirect
navigation/editing to the perspective camera. The perspective copy also authors `omni:kit:centerOfInterest` so Kit's
camera manipulator can initialize zoom/pan gestures immediately after the redirect.
Camera-mutating callers can use the editable-camera guard to cancel the action with a warning if the redirect cannot be
completed, keeping the capture game camera read-only.

The pseudo-orthographic helpers configure `/OmniverseKit_Front`, `/OmniverseKit_Top`, and `/OmniverseKit_Right` as
session-layer perspective cameras aimed at capture geometry. They preserve the familiar inspection-camera paths while
using a narrow field of view that Remix can render, and provide a lock helper to restore each camera's axis orientation
after viewport gestures.
