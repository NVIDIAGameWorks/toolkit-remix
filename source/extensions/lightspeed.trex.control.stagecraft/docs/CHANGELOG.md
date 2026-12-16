# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.2.2]
### Added
- Covered rendered Search labels, nickname visibility, and query restoration across Stage Manager tabs.

## [2.2.1]
### Added
- Cover a Stage Manager nickname editor that keeps its draft when the nickname of another prim changes.

## [2.2.0]
### Added
- Showed the project's viewport on the Modding tab when the `open_project` and `focus_in_viewport` routes open a project or focus prims and the Viewport window is not open

## [2.1.0]
### Added
- Added a warning when the window's Undo or Redo is refused because a multi-step edit is running.
- Added an E2E test that presses Ctrl+Z and Ctrl+Y in the window while a multi-step edit is running.

## [2.0.0]
### Changed
- Require a valid capture after project loading, reuse the Project Wizard for repair, and return Home when repair is cancelled.
- Preserve dependency-rebuild consent, report storage and closure failures, and enable Modding after capture validation completes.
- Keep dependency-consent test setup portable across symbolic links and Windows junctions.
- Log unsuccessful project closure without showing an additional error dialog.
- Queue capture revalidation after an unsuccessful close so repeated attempts cannot grow the validation stack.

## [1.9.4]
### Changed
- Added workflow coverage for revealing the working layer on layout and Editor dock-tab returns without changing row selection.
- Restored workspace docking after Editor tab tests and waited for outbound layout completion before returning to Modding.
- Covered a row click accepted while the working layer is being revealed on Editor dock-tab return.
- Shared one timeout across Editor reveal and navigation workflow waits.
- Restored Ingestion extension and stage state acquired by the layout navigation test, including on failure.
- Kept Editor dock-return coverage separate from the shared layer widget's layer-deletion framing-race E2E.

## [1.9.3]
### Added
- Cover material emitter removal preserving mesh selection and restoring Properties creation actions.

## [1.9.2]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.9.1]
### Fixed
- Opened the workspace panels before querying lazy viewport content in the capture-swap and viewport hotkey E2E workflows.
- Matched the application startup settings in StageCraft workflow tests so Kit's stock viewport cannot replace the Remix viewport window.

## [1.9.0]
### Added
- Added the Asset Modifiers and Job Queue windows to the StageCraft dependencies.

## [1.8.11]
### Added
- Extended Ctrl+A coverage and corrected viewport ownership in test cleanup.

## [1.8.10]
### Fixed
- Covered first-click Ingestion activation in the isolated StageCraft startup test and declared the direct `omni.usd` dependency.

## [1.8.9]
### Changed
- Verify Stage Manager Ctrl+A selection while the pointer is outside its frame.

## [1.8.8]
### Added
- Added Stage Manager E2E coverage for Ctrl+A selection respecting active tabs, filters, and search-field focus.
- Added end-to-end coverage for exact Stage Manager selection across related tabs.

## [1.8.7]
### Added
- Added shipped-schema regression coverage for Stage Manager context refresh rules and the Skeleton ancestor policy.

## [1.8.6]
### Added
- Added app-level coverage for deleting a selected replacement prim with the focused Remix viewport's Delete key.

## [1.8.5]
### Added
- Route recent-project capture-selection requests through the existing Project Wizard before opening StageCraft.

### Changed
- Resolve project-open, new-project, and shutdown decisions as linear async flows instead of callback chains.

## [1.8.4]
### Added
- Added Stage Manager E2E coverage for action-button selection behavior on selected and unselected rows.

## [1.8.3]
### Added
- Added an isolated E2E check for the normal StageCraft-to-Home startup chain.
- Added an always-enabled Ingestion sidebar action that lazy-loads IngestCraft and opens its layout on demand.

### Changed
- Streamline StageCraft project opening and Ingestion activation by validating requests once, coalescing repeat
  activations, and reporting timeouts.
- Clean up deferred tasks and lifecycle-owned subscriptions during StageCraft teardown.

### Fixed
- Released sidebar subscriptions during teardown so extension reloads cannot retain stale actions.
- Reset the load-workfile subscription under its assigned lifecycle attribute during teardown.

## [1.8.2]
### Added
- Added Stage Manager E2E coverage for keeping a mesh selected while hidden and framing it when search filters restore it.

## [1.8.1]
### Added
- Added Stage Manager E2E coverage for preserving newly created light selection through mesh tab refreshes.
- Added Stage Manager E2E coverage for clearing tree selection after the ESC unselect-all hotkey.

### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

### Fixed
- Reject invalid viewport light rig USD files before authoring their session-layer reference.
- Set the StageCraft context at startup when StageCraft is the default layout so context-scoped undo/redo hotkeys work in the combined Remix app.

## [1.8.0]
### Fixed
- Prevent startup Home layout loading from pulling users out of an already-open StageCraft workspace.

## [1.7.8]
### Fixed
- Reapply preserved viewport light rigs after capture swaps instead of no-oping on stale lighting state.

## [1.7.7]
### Fixed
- Skip the invalid `deps` rebuild prompt for empty `deps` directories during stage open and missing-capture repair, hide the full `deps` path while offering Reveal in Explorer, and defer confirmed repair by one frame so the Project Wizard is centered.
- Fixed missing-capture project repair to avoid preselecting a plain `deps` directory as RTX Remix.

## [1.7.6]
### Fixed
- REMIX-5483: Fix stage-open crash from lingering lighting-undo events firing after their handler is torn down.
- Guard `SwitchCaptureCommand` against dispatching `SetLightingMenuModeCommand` with a blank `lighting_mode`, eliminating the HL2 stage-open GPU crash caused by the empty-value race.

## [1.7.5]
### Changed
- Added Stage Manager coverage for tag assignment refreshes and force-refresh schema rules.

## [1.7.4]
### Changed
- Improved disabled Modding sidebar tooltip copy.

## [1.7.3]
### Changed
- Added Stage Manager E2E coverage for property updates that should refresh after deferred interaction notices

## [1.7.2]
### Fixed
- Make capture-picker swaps a single undoable action with confirmation on undo, while keeping project-open and repair flows non-undoable

## [1.7.1]
### Changed
- Updated Stage Manager e2e property-interaction selectors to target shared `FloatBoundedDrag` widgets after drag widget naming changes

## [1.7.0]
### Added
- REMIX-5202: Automatically open repair wizard when a project is loaded with a missing capture file

## [1.6.7]
### Fixed
- REMIX-5242: Restore async open recent project flow — call `omni.kit.window.file.open_stage()` at the UI call site to show the loading indicator and avoid blocking the main thread

## [1.6.6]
### Changed
- Update call sites to use renamed `LayerManagerCore` API: `get_layer_of_type()` and `get_layers_of_type()` (was `get_layer()` / `get_layers()`)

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
- Updated dependency references for renamed properties pane extensions

### Fixed
- Fixed workspace layout loading race condition on first load

## [1.6.1]
### Added
- Added Remix Logic Graph Editor widget

## [1.6.0]
### Added
- Added support for workspace-based architecture with sidebar and home page widgets
- Added QuickLayout integration for dynamic layout management
- Added global workspace events (OPEN_WORKSPACE, LOAD_PROJECT_PATH, IMPORT_LAYER)

### Changed
- Updated to use centralized event registration via lightspeed.event.events

## [1.5.6]
## Fixed
- Added validation when opening a project with dependencies not in the project directory

## [1.5.5]
## Fixed
- Fixed tests for new vertical tabs layout

## [1.5.4]
## Fixed
- Fixed tests flakiness

## [1.5.3]
## Fixed
- Just opened projects now show in the home page when closed via "Close Project" button without an app restart.

## [1.5.2]
## Fixed
- Tests: Removed exclusion for stdout pattern that should not be triggered anymore

## [1.5.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.5.0]
## Added
- Added missing automodule directives for documentation

## [1.4.3]
## Changed
- Update variables and resource locations for extension testing matrix (ETM) compliance

## [1.4.2]
## Changed
- Added a Stage Manager refresh test

## [1.4.1]
## Changed
- Update to Kit 106.5

## [1.4.0]
## Changed
- Unload Stage now closes the stage instead of creating a new project
- Show the home page after unloading the stage

## [1.3.0]
## Changed
- Added support for multiple wizards (open & create)

## [1.2.5]
## Fixed
- Fixed `should_interrupt_shutdown` crash when no context is available

## [1.2.4]
## Changed
- update to use omni.kit.test public api

## [1.2.3]
### Fixed
- Fixed tests flakiness

## [1.2.2]
### Fixed
- Refactored shutdown event

## [1.2.1]
### Fixed
- Fixed tests

## [1.2.0] - 2024-08-13
### Added
- Added `_previous_root_layer_identifier` and `_on_reload_last_workfile()` for reloading previous stages
- Added `__on_open_menu()` for toggling menu UI grabbed from `lightspeed.trex.menu.workfile`

### Changed
- Configured the existing save prompt to open if the user tries to unload a stage with unsaved changes

## [1.1.5]
### Fixed
- Removed test dependency on lightspeed.event.shutdown_base

## [1.1.4]
### Changed
- Changed repo link

## [1.1.3]
### Changed
- Centralized logic to `lightspeed.layer_manager.core` extension

## [1.1.2]
### Changed
- Use updated `lightspeed.layer_manager.core` extension

## [1.1.1]
### Changed
- Update to Kit 106

## [1.1.0] - 2024-04-12
### Changed
- Now reference global wizard window instance and calls `.show_project_wizard()`

## [1.0.3]
### Changed
- Set Apache 2 license headers

## [1.0.2] - 2024-02-28
### Added
- Added an action and event for creating an empty stage

## [1.0.1] - 2024-03-19
## Added
- Add a save prompt that shows up if the project has been modified when closing the app to prevent lost work

## Changed
- Improved UX for going from an open project to saved one by consolidating 2 dialogs into 1 with Save, Save As, Don't Save, Cancel options.

## [1.0.0] - 2024-02-28
### Added
- Created
