# lightspeed.trex.properties_pane.particle.widget

Properties panel for `RemixParticleSystem` prims.

## Responsibilities

- Builds schema-grouped particle rows, seeds selected legacy animated values before Curve editing, and forwards pane
  visibility and selection to the shared USD property widget.
- Declares each logical row's animated attributes and associated legacy companions.
- Configures grouped curve editor outlets and semantic channel styles for particle size, velocity, and rotation speed.
- Presents mesh and material emitter creation actions using shared eligibility results.

## Non-Responsibilities

- Does not own Curve sessions or floating windows; concrete editors and the
  [shared window](../../omni.flux.property_widget_builder.delegates/docs/README.md#floating-property-editors) own them.
- The application stylesheet, `lightspeed.trex.app.style`, owns the channel palette.
- Shared emitter selection and creation eligibility belong to
  [lightspeed.trex.utils.common](../../lightspeed.trex.utils.common/docs/README.md#particle-emitter-selection).

Clipboard handling and undo grouping belong to the shared property helper. USD row models and commands own value
application; this panel does not implement another copy/paste path.

## Architecture

`ParticleSystemPropertyWidget` populates the USD model and delegate from the particle schema and prepares legacy
attributes for the selected Curve targets.

Its `refresh()` method accepts raw selected prim paths and invokes the shared resolver to display supported emitters
or offer eligible creation targets. It rejects unsupported instance-local authoring destinations. Creation callbacks use
the freshly resolved mesh or material prim targets when invoking the undoable creation command.

Legacy companion ownership comes from `PARTICLE_LEGACY_ANIMATION_MAPPINGS`: size and rotation each own four
spawn/target fields, each color gradient owns two, and velocity owns none. Copy/paste transfers both representations
independently without opening editors or seeding animation. See
[logical row editing](../../omni.flux.property_widget_builder.model.usd/docs/README.md#logical-row-editing)
for the shared application contract.

`PARTICLE_EDIT_GROUPS` describes curve IDs, grouping, display names, and leaf `label_style_name` values. The
[USD curve field builder](../../omni.flux.property_widget_builder.model.usd/docs/README.md#curve-layout-styling)
adapts that layout and opens the Curve Editor.

Channel style assignments are Python UI configuration, not USD schema metadata or authored curve payloads.

## Usage

```python
from lightspeed.trex.properties_pane.particle.widget import ParticleSystemPropertyWidget

particle_properties_widget = ParticleSystemPropertyWidget(context_name="")

particle_properties_widget.refresh(paths=selected_prim_paths, valid_target_paths=selected_prim_paths)
particle_properties_widget.show(True)

particle_properties_widget.expand_all_groups()
particle_properties_widget.collapse_all_groups()
```

## Integration

Add the extension as a dependency, construct the widget in your pane, and refresh it when selection changes. Pass the
current raw selections to `paths` and `valid_target_paths` to update both displayed emitters and creation eligibility.
See the [integration example](INTEGRATION_EXAMPLE.md).

## Emitter selection and creation

The shared resolver prefers an existing emitter on the supported mesh target, then one on its effective bound material.
Selecting that mesh therefore edits its material emitter without adding another system to the mesh. Instance bindings
and explicit unbinding are resolved on the selected mesh before mapping authoring targets to supported prototype paths.
Materials composed beneath a Remix instance use their canonical prototype counterpart for display, creation, and editing.

For an unconfigured mesh, **Create Mesh Emitter** applies the particle schema to the mesh; instances use their mesh
prototype. **Create Material Emitter** applies it to the bound material, so all supported meshes sharing that material
can emit particles. Selecting a material directly enables only material creation. Unsupported actions are disabled.

## Known limitations

Material emitter resolution follows the renderer's single-material mesh path. Meshes with material-binding subsets
offer mesh emitter creation only. A missing or explicitly unbound material disables material creation; no replacement
material is invented.

Instance-local mesh particle schemas are unsupported and do not block eligible creation on the canonical mesh prototype.
Instance-path material copies are also unsupported authoring destinations. If their canonical material counterpart is
missing or has the wrong type, material creation is disabled; otherwise eligible mesh creation is unaffected. See the mapping
contract in [lightspeed.trex.utils.common](../../lightspeed.trex.utils.common/docs/README.md#particle-emitter-selection).
