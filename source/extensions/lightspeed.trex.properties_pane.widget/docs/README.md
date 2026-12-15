# lightspeed.trex.properties_pane.widget

Provides the RTX Remix asset-replacement Properties pane and composes its selection, layer, object, material,
particle, light, and logic panels.

The Object, Material, Particle, and Logic Properties section header `More` menus expose `Expand All` and `Collapse All`
actions for their property groups. The Particle Properties menu also keeps the particle system definition transfer action
when a transfer target is available.

The Object and Material section menus also offer `Transfer All Property Modifications to Layer...` for the properties
displayed by that panel. Choose a destination in the existing transfer dialog. A property row's `...` transfer action
uses all eligible selected rows when the clicked row is selected; otherwise it transfers that row alone. Transfers
retain the existing layer protections and can be undone or redone as one operation.
Transfer filtering prefers eligible overrides within each composed property stack, including when one row covers several prims.
Header transfers use the current selection even when a section is collapsed. A pinned section uses its pinned targets.
The Material section transfer action stays visible but disabled when no eligible modifications can be transferred.

## Responsibilities

- Select and display the property panels relevant to the current USD selection.
- Preserve collapsible-panel state and coordinate property-panel interactions.
- Keep horizontal scrolling disabled while clipping overflowing content within the pane hierarchy.
- Reveal the working layer when Editor shows its expanded Layers section without changing row selection.

## Non-Responsibilities

- Defining the responsive sizing or component-level clipping of individual property widgets.
- Controlling the minimum width of the viewport/Properties pane splitter.
- Selecting a layer or changing the USD edit target merely because Editor is shown.

## Architecture

- `AssetReplacementsPane` builds the pane, owns the root scrolling frame, and responds to USD selection changes.
- Specialized property-widget extensions supply the editors hosted in each collapsible panel.
- The shared viewport extension owns the surrounding viewport/Properties pane splitter.

`PropertiesWindow` connects layout restoration and dock-tab return to the pane's `update_layer_manager_visibility()`
method, also called when pane visibility or the Layers section's expansion state changes. `AssetReplacementsPane`
uses both states to update the existing layer tree and schedule a reveal task when the Layers section is displayed.
The task calls `LayerTreeWidget.frame_edit_target()` to expand the working layer's ancestors and scroll its row into
view while preserving row selection. Hiding the Layers section or destroying the pane cancels pending framing.
See the [Layer Tree Widget architecture](../../omni.flux.layer_tree.usd.widget/docs/README.md#architecture).

Selection changes close floating Curve and Gradient editors even when the pane is pinned. The pane stays pinned;
reopening edits its original targets. Closing or replacing the owning USD stage clears the Object, Material, Particle,
and Logic pins and property targets, even when the pane is hidden or a section is collapsed. See the
[shared window](../../omni.flux.property_widget_builder.delegates/docs/README.md#floating-property-editors).

Selecting a mesh with a material particle emitter displays that material's particle properties. The same shared resolver
chooses supported mesh and material authoring paths for editing, pinning, and definition transfer without requiring the
Stage Manager Materials tab. Instance selections retain their binding overrides and explicit unbinding while particle
authoring uses their canonical counterparts.
It belongs to [lightspeed.trex.utils.common](../../lightspeed.trex.utils.common/docs/README.md#particle-emitter-selection).
See [lightspeed.trex.properties_pane.particle.widget](../../lightspeed.trex.properties_pane.particle.widget/docs/README.md#emitter-selection-and-creation).
