# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [3.0.1]

### Fixed

- Clamp edited gradient color channels and typed keyframe positions to their bounds and display the clamped values.

## [3.0.0]
### Removed
- Removed `UsdPrimNameField`. Use `omni.flux.prim_name.widget`.

## [2.3.0]

### Added

- Added `OpenGLSceneViewRefresher`, which keeps an OpenGL scene view drawing after Kit recreates its render target on resize.

## [2.2.1]

### Changed

- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [2.2.0]

### Added

- Report bounded numeric fields' clamps and invalid-input reasons through the existing setter callback, refreshed with limit changes and cleared on field destruction.

## [2.1.0]

### Fixed

- Preserve square checkerboard cells when resizing the Gradient editor while keeping the full gradient range visible.

## [2.0.0]

### Changed

- Separated Gradient previews from editor controls, grouped editing gestures for undo, and added `PropertyCollapsableFrame.reset_pin()` for silent pin reset.

## [1.31.2]
### Added
- Added scrolling-tree select-all support that notifies subscribers without changing expansion or scroll state.

## [1.31.1]
### Fixed
- Fell back to the default UI font when a custom Prim-name font is unavailable.

## [1.31.0]
### Changed
- Improved scrolling-tree lifecycle, child-state semantics, and selection and expansion synchronization when publishing or replacing item generations.

## [1.30.6]
### Fixed
- Select highlighted directories in file pickers without requiring navigation into them.

## [1.30.5]
### Added
- Added an optional tooltip to each sectioned combo box item, which the whole option row shows on hover.

### Changed
- Changed the section header of the sectioned combo box into a divider row: the name in small faded text, then a
  thin line beside it. Every section carries the divider, the first one included.

## [1.30.4]
### Added
- Added per-tree horizontal scrollbar visibility control.
- Added a sectioned combo box helper and collapsible frame header action hook for upcoming UI panels.

### Fixed
- Kept alternating-row backgrounds stable when a retained tree item updates without changing visible row membership.
- Kept interactive scrolling trees and their native drag indicators above decorative alternating-row backgrounds.
- Added explicit scrolling-tree teardown for tasks, subscriptions, and owned widgets.
- Stopped a destroyed scrolling tree from scheduling further content-size updates.
- Stopped `TreeWidget` teardown from destroying the model and the delegate that its caller owns.

## [1.30.3]
### Changed
- Expanded `PropertyCollapsableFrame` header hit targets so section titles, header empty space, and arrows toggle collapse while pin and action icons stay independent.
- Aligned `PropertyCollapsableFrame` expander, pin, and action icon slots.
### Fixed
- Synced `TreeWidget` delegate selection when child auto-selection is disabled.

## [1.30.2]
### Fixed
- Converted pathlib current-file paths to strings before opening Kit's file picker.

## [1.30.1]
### Added
- Added `ScrollingTreeWidget.refresh_model()` for prepare/publish model refreshes with preserved expansion state and access to the published result.
- Added `set_selection_async()` and explicit `destroy()` lifecycle APIs for cancelling frame-based selection and refresh work safely.

### Changed
- Resolve Stage Manager expansion from model identity indexes in a cancellable widget worker without recursively traversing cached rows on the main thread.
- Keep generic expansion restoration in the widget while skipping full-tree rediscovery for empty caches and item-specific notifications.
- Updated extension metadata for Kit SDK 110 compatibility.

### Fixed
- Prevent pending content-size scroll restoration from overriding explicit item framing.
- Stop asynchronous selection framing when its tree widget is destroyed.
- Publish rebuilt rows, expansion state, and path caches as one serialized widget commit.

## [1.30.0]
### Added
- Added shared `GroupedKeysModel` and `InMemoryGroupedKeysModel` storage for curve and gradient grouped-key payload editing.

### Changed
- `ColorGradientWidget` now persists gradient payloads through `GroupedKeysModel` instead of constructor keyframe/change callbacks.

## [1.29.1]
### Removed
- Removed custom numeric expression editing from bounded drag widgets so they use native `omni.ui` drag/edit behavior while preserving hard-bound clamping for numeric values

## [1.29.0]
### Added
- Added optional right-aligned actions to `PropertyCollapsableFrame`.

## [1.28.5]
### Fixed
- Fixed bounded numeric drag text-entry fallback and drag batch grouping when Kit skips widget mouse or double-click callbacks
- Fixed bounded numeric drag retargeting across active vector rows when mouse events report incomplete click positions

## [1.28.4]
### Changed
- Updated bounded numeric drag text-edit handling so only one active field owns keyboard commands, typed text follows the tracked caret position, and outside clicks commit the active edit

## [1.28.3]
### Added
- Added safe math expression evaluation, keyboard step handling, and reusable text editing to shared bounded numeric drag widgets

## [1.28.2]
### Fixed
- Fixed bounded drag widgets using matching hard bounds as drag bounds when soft bounds are omitted.

## [1.28.1]
### Fixed
- Deferred font resolution in `UsdPrimNameField` read-only styles to avoid import-time font directory access.

## [1.28.0]
### Added
- Added shared `FloatBoundedDrag` and `IntBoundedDrag` widgets with `_HardLimitDragMixin` for typed hard-limit clamping and batch-edit-aware drag lifecycle handling

## [1.27.1]
### Changed
- Simplified `ColorGradientWidget` marker layout and drag handling
- Improved outside-click dismissal reliability for gradient popup

## [1.27.0]
### Added
- New `ColorGradientWidget` with gradient editor popup, draggable keyframe markers, colour picker, and gradient presets
- Marker drag area expands dynamically when the popup window is resized taller, giving a larger grab target without overlapping the edit row

## [1.26.2]
### Changed
- Updated internal import paths for prim utilities

## [1.26.1]
### Changed
- Applied new lint rules

## [1.26.0]
### Fixed
- Fixed stage manager expansion states being lost when lights are created or deleted

## [1.25.1]
### Changed
- Sorted `__all__` exports alphabetically

## [1.25.0]
### Added
- Added NicknameField to handle nickname attribute changes

## [1.24.1]
### Changed
- Modernize python style and enable more ruff checks

## [1.24.0]
### Added
- Added `expand_to_items()` async method to `ScrollingTreeWidget` for expanding parent items to reveal specified items
- Added `frame_selection` parameter to `ScrollingTreeWidget` for automatic expansion and scrolling when selection changes
- Added `height` and `visible` properties to `ScrollingTreeWidget` for external control
- Added automatic header height handling when `header_visible=False`
- Added `parent` property to `TreeItemBase` with automatic bidirectional parent-child relationship management
- Added `clear_children()` method to `TreeItemBase`
- Added `_build_item()` factory method to `TreeModelBase` for subclass item creation

### Changed
- Changed `TreeItemBase.children` internal storage from list to dict for O(1) lookup performance
- `TreeItemBase.children` now returns a copy of the children list to prevent accidental mutation
- `ScrollingTreeWidget` now auto-subscribes to model item changes to keep alternating rows in sync

## [1.23.1]
### Changed
- Switched to ruff for linting and formatting

## [1.23.0]
### Added
- Added `ScrollingTreeWidget` - a reusable widget that encapsulates `TreeWidget` with `ScrollingFrame` and optional alternating row backgrounds
- Added `iter_visible_items()` method to `ScrollingTreeWidget` using iterative BFS to yield items in correct visual display order
- Added `scroll_to_items()` async method to `ScrollingTreeWidget` for scrolling to specific items with proper frame synchronization
- Added `get_children_count()` method to `TreeModelBase` for efficient item counting without creating intermediate lists

## [1.22.0]
### Added
- Added 'visible_descendant_count' to TreeWidget

## [1.21.1]
### Fixed
- Fixed resource functions to handle uninitialized Carb gracefully during docs build

## [1.21.0]
### Added
- Added get_quicklayout_config() function for accessing QuickLayout JSON files
- Added get_menubar_ignore_file() function for accessing menubar filter configuration

## [1.20.3]
### Changed
- Use Flux Pip Archive instead of Kit Pip Archive

## [1.20.2]
### Changed
- Modernize typing and minor cleanup

## [1.20.1]
### Fixed
- Fixed Test assets to large to work without LFS

## [1.20.0]
### Changed
- Update the documentation for Pydantic V2 compatbility

## [1.19.3]
### Changed
- Update to Kit 106.5

## [1.19.2]
### Fixed
- typing fix

## [1.19.1]
### Fixed
- Fixed crash when item is none in `TreeModelBase`'s `can_item_have_children`

## [1.19.0]
### Added
- Added `AlternateRowWidget` and related widgets to allow easy implementation of alternating row colors in `TreeWidget`

## [1.18.3]
### Fixed
- Fixed tests flakiness

## [1.18.2]
### Added
- Added `iter_visible_children` method to `TreeWidget`

## [1.18.1]
### Fixed
- Fixed an issue in `TreeWidget` where `subscribe_selection_changed` is not triggered if `select_all_children` is False

## [1.18.0]
### Changed
- Added `subscribe_selection_changed` function to the `TreeWidget`

## [1.17.1]
### Changed
- Improved branch building function for `TreeDelegateBase`

## [1.17.0]
### Changed
- Changed the `TreeModelBase` to be generic

## [1.16.1] - 2024-07-19
### Fixed
- Adding a trailing slash to end of dirname when double-clicking on file in dialog

## [1.16.0]
### Added
- Added centralized LayerTree widget

## [1.15.3] - 2024-06-26
### Changed
- `destroy_file_picker()` now handles arguments

## [1.15.2]
### Changed
- Update deps

## [1.15.1] - 2024-04-10
### Fixed
- File browser search bar

## [1.15.0] - 2024-04-04
### Added
- Added a function to add hover actions for widgets

## [1.14.1]
### Changed
- Set Apache 2 license headers

## [1.14.0] - 2024-04-03
### Added
- Added global `file_picker_dialog` variable
- There can now only be one file picker open at a time
- Added `destroy_file_picker()`

## [1.13.0] - 2024-03-22
### Added
- Pinning functionality for `PropertyCollapsableFrame`

## [1.12.0] - 2024-01-19
### Changed
- Open last known directory instead of nothing when `current_file` is unset

## [1.11.2] - 2023-12-04
### Changed
- Update deprecated ImageFont methods

## [1.11.1] - 2023-10-13
### Added
- Add `identifier` for tests

## [1.11.0] - 2023-08-28
### Added
- Use `InfoIconWidget`
- Be able to generate rotated text to image

## [1.10.0] - 2023-08-02
### Changed
- Optimization: remove text to image

## [1.9.0] - 2023-07-24
### Added
- Multi file selection

## [1.8.7] - 2023-05-17
### Fixed
- Fix file picker filter

## [1.8.6] - 2023-05-15
### Fixed
- Fix file picker auto extension

## [1.8.5] - 2023-03-30
### Fixed
- Fix file picker crash

## [1.8.4] - 2023-03-27
### Fixed
- Fix extensions filtering for the file picked.

## [1.8.3] - 2023-03-10
### Fixed
- Fixed info window overrunning the width and height of the window

## [1.8.2] - 2023-02-27
### Fixed
- Auto-add the extension in the file picker

## [1.8.1] - 2023-02-27
### Fixed
- Fixed issue in validation logic for directories

## [1.8.0] - 2023-02-15
### Added
- Added `get_test_data()`

## [1.7.2] - 2023-01-25
### Changed
- Added `file_picker` to the `file_pickers` package init

## [1.7.1] - 2023-01-13
### Changed
- Use null defaults instead of lambdas in `file_picker`

## [1.7.0] - 2022-12-20
### Added
- Added `background_pattern`

## [1.6.1] - 2022-12-19
### Added
- Filepicker: Added ability to pass bookmarks
- Filepicker: Added ability to override apply string
- Filepicker: Added ability to give a validation failure callback

## [1.6.0] - 2022-12-09
### Changed
- Filepicker: set `show_grid_view` to False by default

## [1.5.0] - 2022-11-16
### Added
- Added a loader widget

## [1.4.2] - 2022-11-03
### Fixed
- Fixed file matching bug in File Picker

## [1.4.1] - 2022-10-28
### Fixed
- Re-publish

## [1.4.0] - 2022-09-26
### Changed
- File Picker can now select directories

## [1.3.0] - 2022-09-26
### Added
- Add File Picker

## [1.2.0] - 2022-07-14
### Added
- PropertyCollapsableFrame: function to get the root frame
- PropertyCollapsableFrame: be able to enable or disable the frame

## [1.1.1] - 2022-07-07
### Fixed
- PropertyCollapsableFrame: fix first mouse hovered

## [1.1.0] - 2022-07-01
### Added
- utils: add PropertyCollapsableFrame

## [1.0.2] - 2022-06-16
### Added
- create_label_with_font will stringify given text parameter rather throw

## [1.0.1] - 2022-06-13
### Added
- create_button_from_widget which unifies button click behavior

## [1.0.0] - 2022-04-19
### Added
- Init commit.
