# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.9.1]

### Fixed

- Fixed intermittent Remix renderer startup failures when opening a project.

## [1.9.0]
### Added
- Frame requests and `SetupUI.frame_viewport_selection` report whether the viewport was framed; a frame request answers None when no viewport shows its USD context
## [1.8.9]
## [1.9.0]
### Fixed
- Kept native Show By Type checkmarks in sync with viewport visibility and restored each USD context's choices after restart.
- Kept preferences for the unnamed USD context separate from those for a context named `default`.

## [1.8.8]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.8.7]

### Fixed

- Canceled stale viewport renderer activation while closing or opening stages to prevent startup timeouts during project loading.

## [1.8.6]
### Fixed
- Deferred renderer initialization until a viewport is visible and active, canceled initialization while hidden or inactive, and restored lazy main viewport construction for standalone applications.

### Changed
- Removed redundant viewport visibility unit tests.

## [1.8.5]
### Fixed
- Routed Stage Manager frame requests to the viewport matching the requested USD context.

## [1.8.4]
### Fixed
- Retried supported viewport initialization once and surfaced terminal renderer or viewport startup failures.

## [1.8.3]
### Added
- Routed unmodified main and numpad Delete key releases from the focused viewport to the selected-asset deletion workflow.

## [1.8.2]
### Fixed
- Kept the Properties pane at least 240 pixels wide when dragging the viewport splitter.

## [1.8.1]
### Fixed
- Improved the Teleport viewport toolbar tooltip to distinguish center-button teleport from mouse-cursor hotkey teleport.
- Allowed embedded viewport panels to request a fresh widget while keeping default context-level viewport reuse.

## [1.8.0]
### Fixed
- Reused the registered viewport instance for an existing context so active viewport lookups and hotkeys do not target a stale viewport.
- Imported the viewport app window dependency at module load instead of through lazy scroll-event imports.
- Kept standalone extension tests from creating Kit's stock viewport windows before the shared viewport instance starts.
- Skipped Kit's stock viewport stats layer and kept Camera Speed popup animations primed so the RTX Remix HUD does not duplicate or disappear on Kit SDK 110.

### Changed
- Selected the HdRemix renderer after the shared viewport has a stable render product, camera, and viewport handle on Kit SDK 110.
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.7.4]
### Fixed
- Kept plain viewport focus on the capture game camera while redirecting mutating navigation, zoom, and frame/focus actions to the perspective camera, canceling safely if the redirect fails

## [1.7.3]
### Fixed
- Fixed scroll-wheel zoom distance not scaling with Camera Speed setting in the viewport
- Added unit tests for scroll-wheel zoom camera-speed scaling in ViewportEventDelegate

## [1.7.2]
### Fixed
- Routed mouse-wheel camera zoom through the local wrapped camera manipulator so interactive USD notice coalescing also covers scroll zoom

## [1.7.1]
### Changed
- Removed unused `query_name` parameter from `viewport_api_request_query_hdremix` call

## [1.7.0]
### Changed
- REMIX-1088: Camera speed entry now uses `ui.FloatDrag` with drag-to-scrub support (step 0.1, min 0.0)

## [1.6.5]
### Changed
- Applied new lint rules

## [1.6.4]
### Changed
- Modernize python style and enable more ruff checks

## [1.6.3]
### Changed
- Switched to ruff for linting and formatting

## [1.6.2]
### Changed
- Updated WorkspaceWidget interface to call super().show() for proper visibility tracking

## [1.6.1]
### Added
- Added WorkspaceWidget interface implementation for lifecycle compatibility

## [1.6.0]
### Added
- Added workspace integration for dockable viewport window

### Changed
- Refactored hotkey subscription to extension level for better lifecycle management
- Updated test configuration to exclude render product warnings

## [1.5.0]
## Changed
- Added particle gizmo layer

## [1.4.1]
## Fixed
- NoneType error when changing viewport camera speed using the mouse scroll wheel

## [1.4.0]
## Changed
- Grab updates from omni.kit.viewport.window changes

## [1.3.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.3.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.2.11]
## Changed
- Update variables and resource locations for extension testing matrix (ETM) compliance

## [1.2.10]
## Changed
- Update to Kit 106.5

## [1.2.9]
### Fixed
- Fixed tests flakiness

## [1.2.8] - 2024-07-17
### Changed
- Updated test file path

## [1.2.7]
### Changed
- Changed repo link

## [1.2.6]
### Added
- Add light manipulator layer

### Fixed
- Expose `get_active_viewport` in modules root
- Fix bug with `find_viewport_layer`

## [1.2.5]
### Changed
- Update to Kit 106

## [1.2.4]
### Fixed
- Fix Teleport tool to act on prototype relative to current instance's world position.

## [1.2.3]
### Changed
- Set Apache 2 license headers

## [1.2.2] - 2024-03-13
### Changed
- Moved e2e test to its own directory

## [1.2.1] - 2024-03-05
### Changed
- Changed the merge config reference for the mdl path for tests
- Now the `.kit` within `trex.app.resources` is referenced

## [1.2.0] - 2023-12-11
### Added
- Expose `get_viewport_api()`
- New "Teleport" Tool (Ctrl+T or Toolbar button)

## [1.1.0] - 2023-12-11
### Changed
- Expose viewport layer instances
- Remove legacy light gizmo

## [1.0.1] - 2023-11-29
### Changed
- Shared viewport will be deactivated until clicked on
- Only one shared viewport will be active at a time in order to be compliant with hydra render delegate (OM-114082)

## [1.0.0]
### Added
- Created
