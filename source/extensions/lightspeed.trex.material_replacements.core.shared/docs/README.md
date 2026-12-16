# lightspeed.trex.material_replacements.core.shared

Shared material logic for RTX Remix applications: material discovery, material overrides and conversions, and
material-input and texture discovery, validation, and undoable USD mutation.

## Responsibilities

- Discover texture shader inputs and their asset paths, missing files included, in an explicit USD context.
- Validate shader input paths, texture assets, texture types, and project-layer filters.
- Read every material input with its property path, USD type, current value and MDL default, or only the inputs
  whose name, label or texture file name has every searched word, or only texture or other inputs.
- Resolve authored shader input types and use canonical material shader metadata for unauthored inputs.
- Set typed material inputs and ingested textures atomically through one Kit command and one undo step.
- Refuse material and texture service writes outside the mod layer tree or inside placements.
- Replace or remove texture opinions on the current or caller-provided edit layer.
- Define the request and response models shared by direct callers and material and texture services.
- Find a prim's materials, as the material panel finds them, each with its source (game, asset or project) and type,
  the prim's own material and the parent whose direct binding, stronger than its descendants, covers it (a collection
  binding is not reported), and the layers that define a material.
- Give an object its own opaque or translucent material, remove that override, and convert shared materials.

## Non-Responsibilities

- Does not expose HTTP endpoints. `lightspeed.trex.service.core` owns REST routing and status mapping.
- Does not ingest or convert source textures. `lightspeed.trex.asset_pipeline.core` owns Remix asset processing and
  produces validated texture outputs.
- Does not communicate with ComfyUI or own queue jobs. `lightspeed.trex.comfyui.core` owns that workflow.
- Does not render material or texture replacement UI.
- Does not refuse material actions on captured or mod prims: callers do, with the capture check of
  `lightspeed.trex.asset_replacements.core.shared`, which also gives a material's source here.

## Architecture

`MaterialReplacementsCore` binds material and texture discovery and mutation to an explicit USD context.
`get_material_inputs()` reads a material's visible inputs with their values, MDL defaults and the annotations the
material panel shows; a texture value is the resolved file path, so it can be sent back unchanged. A value that the
game replaces with its texture once it loads, such as an albedo, roughness, metallic, emissive or subsurface color,
names that texture: a DDS file that resolves, since the game loads no other format.

Writes go through `ReplaceTexturesCommand`: one validated batch, one undo step, rolled back whole on failure. The two
service entry points, `set_material_inputs()` for typed inputs and textures and `replace_texture_with_data_models()`
for textures, validate the whole batch before dispatch; their docstrings list the refusals. Direct `replace_textures()`
callers, such as AI Tools, choose their authoring layer and may force a guarded restore.

`MaterialReplacementsCore` also holds the material panel's actions, moved from the panel unchanged: list a prim's
materials, give an object its own opaque or translucent material, remove that override, and convert shared materials.
Each action is one undo step. The actions check neither the selection nor the edit target; their callers do.

### Key Classes

- `MaterialReplacementsCore` is the context-bound entry point for materials, material inputs, texture discovery, and
  USD mutation.
- `TextureReplacementsValidators` resolves shader input types and validates texture assets and project-layer membership.
- `ReplaceTexturesCommand` authors one typed shader-input batch with rollback, undo and redo.
- `material_values.coerce` and `material_values.to_value` convert between JSON-compatible and USD input values;
  `material_values.require_declared` refuses values outside an input's MDL hard range or declared choices.
- `MaterialInputModel` and `MaterialInputsResponseModel` carry input paths, types, values and defaults using
  `MaterialValue`, with each input's MDL label, description, group, `enable_if` condition and `overridden_by` texture.
- `ReplaceTexturesRequestModel` carries validated replacements and the expected target-layer baseline required by force.
- `MaterialTypeRequestModel` carries the opaque or translucent type a material action creates or converts to.
- `PrimMaterialsResponseModel` carries a prim's materials, its own material and the parent that covers it.
- `TexturesResponseModel`, `PrimPathsResponseModel`, and `TextureTypesResponseModel` define stable service responses.

## Known limitations

- A connected or animated input is still written as a value; neither the Toolkit nor the game shows that value.
- Material discovery follows the Toolkit's bindings, including subsets, and returns asset-side material paths for
  placement selections; it does not compose a separate game view.
- Material actions resolve placement paths to prototype prims: every placement of the asset changes. Conversion
  converts every referenced material bound below the prim, and changes every object sharing those materials.
- A captured placement or asset root remains from the capture after replacement: override its `ref_*` child or a
  mesh below that child instead.
- An Undo of Create Material Override deletes the material, but leaves in the edit target the binding Kit's
  `BindMaterial` undo writes back: the prim's previous material, now authored there.
