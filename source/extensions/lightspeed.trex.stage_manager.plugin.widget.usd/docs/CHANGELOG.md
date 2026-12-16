# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [5.0.1]
### Fixed
- Fixed Stage Manager nickname restoration to remove only the resolved source prim's project-layer nickname with undo support and disable Restore Name when no removable project-layer property exists.

## [5.0.0]
### Added
- Added an end-to-end test for the nickname on a Meshes header row.

### Changed
- Stage Manager nickname actions use `omni.flux.prim_name.core`. Row actions no longer request a tree refresh.
- Removed the nickname toggle icon from Stage Manager rows. In custom schemas, use the nickname dot from `omni.flux.prim_name.widget`.

## [4.1.2]
### Fixed
- Preserved the current selection when creating or removing a particle system through a row action.

## [4.1.1]
### Changed
- Updated the Asset Modifiers E2E test: Revert puts the source reference back on its owner prim and leaves no child prim.

## [4.1.0]
### Fixed

- Fixed the AI Tools action to focus the workflow tab after the layout opens.
- Reported Stage Manager submission counts, skip reasons, and accepted ComfyUI results after cancellation, and modifier results in Last Run.
- Replaced mocked tab focus and notification unit tests with E2E checks in the widget test.
- Cancelled layout callbacks and deferred tab focus on shutdown and tested AI Tools and Asset Modifiers tab focus after layout completion.

## [4.0.0]
### Changed
- Standardized row-action item queries, including Asset Modifiers, simplified Category callbacks, retained explicit Delete/Restore targets, and tightened regression coverage.

## [3.2.1]
### Changed
- Checked in the asset modifier workflow test that the Job Queue Target column shows the selected prim.

## [3.2.0]
### Added
- Added the Asset Modifiers row action and Remix Asset Modifiers context submenu.

### Changed
- Used the shared `ProgressPopup.run_cancellable()` and `TaskTracker` to prepare and track ComfyUI jobs.

## [3.1.8]
### Fixed
- The ComfyUI submission action adds the valid items to the queue without a confirmation. A dialog shows only when no selected item is valid.
- The ComfyUI submission action is disabled when the workflow has no Selected Texture or Selected Mesh input.

## [3.1.7]
### Added
- Added Copy Light and Paste Light actions for mesh asset, descendant, and instance selections to the Stage Manager context menu, separated from the following viewport actions.

## [3.1.6]
### Fixed
- Stopped the delete and restore action classifier from raising when the stage closes during a refresh.
- Named the selected ComfyUI workflow by its display name in the AI Tools action tooltip, as the job queue does.

## [3.1.5]
### Changed
- Sourced hidden-category state labels from the authoritative USD schema.

## [3.1.4]
### Fixed
- Routed Stage Manager focus actions through a context-bound viewport event without loading the Remix viewport renderer.

## [3.1.3]
### Changed
- Migrated actionable Stage Manager row icons to shared gesture ownership and selection validation, preserving multiselection on selected rows, selecting unselected rows before release, and restricting nickname toggles to left-button releases.

## [3.1.2]
### Fixed
- Kept skeleton remap summaries and viewport focus actions working with Stage Manager proxy rows.

## [3.1.1]
### Added
- Added undoable focused-viewport deletion for selected prims represented by a trash action, with warnings for assets that cannot be deleted.

## [3.1.0]
### Changed
- Added context-bound ComfyUI preparation, skipped-input confirmation, and cancellable progress before one atomic queue submission while preserving multi-selection across action clicks.
- Updated AI Tools job submission to consume the explicit-context ComfyUI core singleton directly.

### Removed
- Removed the AI job action that depended on the deleted job-generator contract.

## [2.7.5]
### Fixed
- Skip unnecessary AI Tools validation, duplicate prim name field construction, and repeated replacement-layer scans during Stage Manager row builds.

## [2.7.4]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.7.3]
### Fixed
- Set deleted capture light intensity to zero and restore capture light intensity back to the capture value

## [2.7.2]
### Added
- Added AI Tools job submission action with submenu for submitting selections to the job queue
- Added AI Tools layout opening to the AI Tools action submenu

### Changed
- Improved disabled-state action icons with descriptive tooltips instead of empty spacers

### Fixed
- Guarded AI Tools action tooltips when workflow state changes during UI refresh
- Handled AI Tools workflow selection races when submitting jobs from Stage Manager

## [2.7.1]
### Changed
- Refactored `DeleteRestoreActionWidgetPlugin` to use shared prim detection utilities from `lightspeed.trex.utils.common`
- Updated for Stage Manager Interaction Plugin refactoring

### Fixed
- Fixed stale tooltip assertion in delete/restore e2e tests

## [2.7.0]
### Added
- Added `DELETECAPTURE` action type for deleting capture-originating meshes and lights by removing their capture reference arc
- Added a context menu on the Restore action icon with selective restore options: restore original asset or restore only the captured asset reference

## [2.6.6]
### Fixed
- Fixed `focus_in_viewport` action widget losing multiselection by removing the `_item_clicked` call and injecting pre-computed union paths into the viewport framing payload

## [2.6.5]
### Fixed
- Fixed delete failing on ancestral prims that are defined in replacement sublayers
- Fixed delete and restore not working on instanced prims by resolving to the prototype
- Fixed composition-only prims incorrectly showing an active delete icon instead of a disabled restore icon
- Fixed Stage Manager crash from expired prim access after delete or restore operations

## [2.6.4]
### Changed
- Applied new lint rules

## [2.6.3]
### Added
- Updated the nickname toggle action to be global and have a dynamic splitter

## [2.6.2]
### Changed
- Modernize python style and enable more ruff checks

## [2.6.1]
### Changed
- Switched to ruff for linting and formatting

## [2.6.0]
### Added
- Added a nickname attribute to the stage manager action widget

## [2.5.2]
### Fixed
- Fixed removed redundant get_prototype call in get_selected_by_action

## [2.5.1]
### Fixed
- Fixed console error that printed for object that do not return a prototype

## [2.5.0]
### Changed
- Updated the Stage Manager Action Widget's logic (for Restore/Delete) to correctly handle the Restore, Disable, and Delete states for a wider range of objects ("prims"). The updated logic now properly assesses the object's definition parent layer type and override state, ensuring comprehensive coverage.

## [2.4.1]
### Fixed
- Fixed logic inconstancy around what objects are valid Remix Logic Graph hosts to match logic in the attribute pannel

## [2.4.0]
### Added
- Added new Logic Graph Action Plugin to Stage Manager, which provides OmniGraph integration with right-click menus for Add Graphs, Delete Graphs, and Open Graphs for editing, plus remix logic type filtering

## [2.3.1]
### Changed
- Removed unused import

## [2.3.0]
### Added
- Added new Delete Restore Action Plugin to Stage Manager, which allows users to delete Omni Graph primitives and Restore (in mesh group XForm primitives) primitives to their original capture state

## [2.2.3]
### Changed
- Updated test configuration to exclude render product warnings

## [2.2.2]
### Fixed
- Fixed logic to enable particle system creation on prims

## [2.2.1]
### Fixed
- Fixed a bug on selection of prims compatible with particle systems

## [2.2.0]
### Added
- Added an icon for the particle system action

### Changed
- Added the ability to create particle systems on materials

## [2.1.0]
## Added
- Registering stage manager widgets in the global context menu.

## [2.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.4.5]
## Added
- Added an action for categories

## [1.4.4]
## Changed
- Update to Kit 106.5

## [1.4.3]
## Fixed
- skeleton remapping tool: handle missing skeleton

## [1.4.2]
## Changed
- Changed the hidden category state tooltip

## [1.4.1]
## Added
- Added a check for hidden categories

## [1.4.0]
## Added
- Added an action to open skeleton remapping tool

## [1.3.1]
### Fixed
- Fixed tests flakiness

## [1.3.0]
### Changed
- Use set_context_name()

## [1.2.0]
### Changed
- Use updated item data structure. `item.data` is now the prim itself.

## [1.1.0]
### Added
- Added `FocusInViewportActionWidgetPlugin`
- Added E2E tests

## [1.0.2]
### Changed
- Use renamed `build_icon_ui` function

## [1.0.1]
### Changed
- Use renamed `build_overview_ui` function

## [1.0.0]
### Added
- Created
