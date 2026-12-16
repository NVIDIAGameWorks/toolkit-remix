# lightspeed.trex.stage_manager.plugin.widget.usd

USD-specific Stage Manager state and action widgets for RTX Remix capture editing and AI Tools submission.

## Responsibilities

- Register the RTX Remix USD widget plugins with the Stage Manager factory.
- Provide context-menu actions for copying added lights and pasting them through mesh asset, descendant, or instance selections.
- Render capture, category, nickname, particle, skeleton, logic-graph, rename, focus, and delete/restore controls.
- Route viewport Delete requests to the matching USD context and publish context-bound frame requests.
- Execute regular and capture deletion as one undoable operation.
- Snapshot explicit selections and pass prepared submissions with valid graphs back to the ComfyUI core.
- Observe and cancel asynchronous ComfyUI submission and AI Tools layout tasks owned by the extension.
- Submit selections to the active asset modifier, with the same row action and submenu pattern as AI Tools.

## Non-Responsibilities

- Building the Stage Manager tree or context-menu payloads; the Flux Stage Manager extensions own those models.
- Owning viewport keyboard focus, input capture, camera navigation, or framing; the shared viewport owns those concerns.
- Creating ComfyUI job graphs or executing queued jobs; the ComfyUI and job-queue core extensions own that work.
- Bridging ComfyUI state events into Stage Manager; the ComfyUI listener plugin owns event integration.

## Architecture

- `LightspeedStageManagerUSDWidgetPluginsExtension` registers all widget classes and coordinates teardown.
- `FocusInViewportActionWidgetPlugin` publishes selected prim paths and their USD context through the shared frame-request
  event; the viewport owner resolves the matching embedded viewport and performs native Kit framing.
- Toolkit embeds its viewport instead of creating a Kit `ViewportWindow`, so Stage Manager must not use Kit's active
  `ViewportWindow` lookup to resolve it.
- `LightspeedStageManagerUSDWidgetPluginsExtension` consumes shared viewport-delete events without requiring the
  Remix viewport implementation.
- `SubmitComfyUIJobActionWidgetPlugin` snapshots the explicit selection and connection readiness, then lets the
  ComfyUI core resolve candidates and leave out items without the workflow inputs. The action is disabled unless the
  workflow has a Selected Texture or Selected Mesh input, because other inputs ignore the selection.
- `DeleteRestoreActionWidgetPlugin` applies undoable capture-reference and light-intensity edits.
- `LightClipboardMenuPlugin` connects Stage Manager context-menu actions to the shared asset-replacement core.
- `PrimRenameNameActionWidgetPlugin` resolves source and instance rows to the same source prim. Restore Name is enabled
  only when that source has a project-layer nickname property, which it removes with undo support while preserving
  nickname opinions in other layers and unrelated properties.
- The remaining action, state, and information plugins each provide one Stage Manager column or context-menu behavior.

### ComfyUI Submission

The ComfyUI row action snapshots prim paths from the shared row-target helper; the context-menu action uses its
explicit selected-path payload. It asks the ComfyUI core to prepare one job per unique material and passes the
prepared immutable submission back to the context-bound core. If preparation finds no valid job, it shows a dialog
and adds nothing. It renders exact returned counts and never mutates the queue directly. It reports
preparation or submission failures through Toolkit notifications, and its menu opens the organized AI Tools layout.

### Row Actions

Row actions use the shared [row action targets](../../../../docs_dev/patterns/stage-manager.md#row-action-targets)
helper. Particle-system and skeleton-remapping controls act only on their own row. Viewport focus acts only on Imageable
prims. Existing row gestures, restore reselection, and category-completion reselection
remain action-specific behavior. Particle-system row actions preserve the current selection on left click while creating
or removing the system on the clicked row, so a selected mesh stays available for subsequent emitter creation in the
Properties pane. Right click retains normal row selection and context-menu behavior.

Use the nickname dot in the prim name or **Nickname... > Toggle Nickname** to toggle one prim's nickname.
In custom schemas, use `UsdPrimNameField` from `omni.flux.prim_name.widget` to show the dot.
Use the nickname icon in the bottom bar, under the Actions column, to toggle nicknames for all prims.

### Delete And Restore

With the viewport focused, the main and numpad Delete keys delete every selected prim represented by a trash action.
If some or all selected assets cannot be deleted, a warning notification explains that the action was limited.
Regular and capture deletions share one undo group, so one undo restores the complete selection change. Protected and
restore-only prims are ignored.

Deleting a capture prim removes its capture reference through undoable Kit commands so the delete can be
restored. Capture lights also author `inputs:intensity = 0` while deleted, which keeps render runtime from
evaluating stale light attributes after the reference is cleared.

Restoring a capture light uses the same reference restore path as other capture prims, then removes only the
delete-authored `inputs:intensity` override from replacement layers so the light resolves back to the capture value.
