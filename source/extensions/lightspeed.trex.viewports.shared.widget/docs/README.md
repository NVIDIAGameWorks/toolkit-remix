# lightspeed.trex.viewports.shared.widget

Provides the shared RTX Remix viewport UI, including its viewport layers, tools, statistics, and adjacent Properties
pane.

If the active viewport camera is the capture game camera, camera-mutating gestures and frame/focus actions first copy
that view to `/OmniverseKit_Persp` and switch the viewport to perspective. Plain viewport focus keeps looking through
the capture game camera, which remains read-only source data. If the copy to perspective cannot be completed, the
camera-mutating action is canceled and a warning explains that the capture game camera was kept read-only.

## Responsibilities

- Build and manage shared RTX Remix viewport instances.
- Consume context-bound frame requests, route them to the matching viewport instance, and answer whether it framed.
- Host the viewport/Properties pane splitter and keep the Properties pane at least 240 pixels wide.
- Coordinate viewport layers, tools, statistics, activation, and renderer startup behavior.
- Retry viewport initialization once and report terminal startup failures through an Exit-only dialog.
- Remember Show By Type choices for Cameras, Skeletons, Audio, and Meshes separately for each USD context.
- Retry supported viewport initialization once and report terminal startup failures through an Exit-only dialog.
- Protect capture game-camera source data while still allowing mutating camera workflows through perspective copies.

## Non-Responsibilities

- Defining the property editors displayed inside the Properties pane.
- Owning USD property models or property-widget delegates.

## Architecture

- `SetupUI` builds the viewport, Properties pane, and splitter and coordinates their lifecycle. Owners forward effective
  visibility through `show(visible)`, combining containing-window and preview-panel visibility for embedded viewports.
  Hidden or inactive viewports cancel pending renderer initialization; re-enabling updates starts initialization when
  a stage is already open.
  Startup follows the stage lifetime: `SetupUI` cancels its pending activation task when a stage starts closing or
  opening. A stage-opened request replaces any pending activation even if the earlier transition was missed.
  Viewport readiness and activation receive at most two attempts; renderer support polling starts only after an
  accepted activation request. The core support helper grants a fresh polling budget only when a reused in-flight
  check times out; a fresh check timing out or a definitive native error terminates
  initialization.
  opening and starts a fresh attempt once the new stage opens.
  Embedded viewports bypass the stock window's settings setup, so `SetupUI` seeds Kit's live Show By Type settings
  from saved preferences and mirrors live changes to the stock menu's checkmarks. Skeletons start hidden by default.
  Cameras, Audio, and Meshes start visible. Kit applies these choices when stages open in the same USD context.
- `MainViewportWindow` creates its viewport content lazily when the window is shown.
- `TrexViewportSharedExtension` routes frame requests by USD context before delegating camera-safe framing to `SetupUI`,
  and answers with its result, or None when no viewport shows the context.
- `ViewportLayers` owns the registered viewport-layer instances and their ordering.
- The `scene`, `stats`, and `tools` packages provide the viewport overlays and interactions hosted by `SetupUI`.
