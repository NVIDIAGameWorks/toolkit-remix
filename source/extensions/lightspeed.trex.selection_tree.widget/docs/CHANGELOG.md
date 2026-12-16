# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.0.0]
### Changed
- Model items no longer store a name field.
- The Selection Tree uses `omni.flux.prim_name.widget` for name fields.
- The name fields use the USD context of the Selection Tree.
- Removed the asset nickname toggle icon. Click the indicator next to a prim name to show or hide its nickname.
- The name field in each row now receives its own mouse and hover events.
- A long row name now elides instead of scrolling. Removed the horizontal scroll slider and the fade gradient at the
  right edge of the row.
- The name field tooltip is the prim path, as in every other name field. The row tooltip outside the name keeps the
  item type and the reference file path.

### Fixed
- Fixed a Stage Manager selection that the Selection Tree cleared after a click that did not change the Selection Tree selection.

## [1.10.6]
### Fixed
- Fixed the selection of a nested replacement prim to select the correct capture instance, and the selection of a nested light instance to keep its path.

## [1.10.5]
### Fixed

- Fixed nested mesh names to retain the owning mesh asset in the selection tree.

## [1.10.4]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.10.3]
### Added
- Added Copy Light and Paste Light actions for mesh asset, descendant, and instance selections to the Property Panel selection-tree context menu.

## [1.10.2]
### Fixed
- Reduced repeated selection-tree lookups and discarded obsolete deferred selections.

## [1.10.1]
### Fixed
- Fixed replacement light selection to survive Kit 110 tree refreshes and asset row clicks.

### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.10.0]
### Added
- Added transfer actions for reference modifications and live stage-light definitions.

## [1.9.12]
### Fixed
- Fixed nested USD light detection to use the shared typed and schema-applied light utility

## [1.9.11]
### Fixed
- Fixed selection tree item selection for nested referenced USD lights under mesh replacement hierarchies

## [1.9.10]
### Fixed
- Preserved selection order when deduplicating tree-sync paths so order-only viewport changes no longer get reshuffled by the selection tree

## [1.9.9]
### Fixed
- REMIX-1926: Fixed duplicated prims not inheriting child prim property overrides from the replacement layer

## [1.9.8]
### Changed
- Update test setup to use renamed `LayerManagerCore.set_edit_target_layer_of_type()` (was `set_edit_target_layer`)

## [1.9.7]
### Fixed
- Fixed selection panel showing no hierarchy or properties for certain imported USD assets by adding regex-based prototype resolution fallback

## [1.9.6]
### Changed
- Renamed restore tooltip from "Restore the original asset" to "Revert all modifications"

## [1.9.5]
### Changed
- Applied new lint rules

## [1.9.4]
### Fixed
- REMIX-3187, REMIX-2383: Fixed expanded tree items (lights group, xform nodes) collapsing after a prim or reference deletion

## [1.9.3]
### Changed
- Changed to use the NicknameField matching the Stage Manager

## [1.9.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.9.1]
### Changed
- Switched to ruff for linting and formatting

## [1.9.0]
### Changed
- Changed the listener to refresh the selection tree items when the nickname attribute changes
- Changed the listener to not be bound to a specific stage
- Added nickname display and toggle functionality

## [1.8.2]
### Fixed
- Fixed `scroll_to_item` to handle None values for `all_visible_items`

## [1.8.1]
### Changed
- Removed unused import

## [1.8.0]
### Changed
- Changed the restore button mouse release so that it uses new shared messagebox

## [1.7.0]
### Changed
- Renamed the extension to lightspeed.trex.selection_tree.widget

## [1.6.2]
### Fixed
- Fixed layout to make sure the add new reference icon triggers the callback

## [1.6.1]
### Fixed
- Fixed Test assets to large to work without LFS

## [1.6.0]
### Changed
- Update the documentation for Pydantic V2 compatbility

## [1.5.6]
### Changed
- Adding selection to referenced asset to check that selection after reset is correct

## [1.5.5]
### Fixed
- Fix selection to retarget insstance after duplicating prims

## [1.5.4]
### Changed
- Updated test to use `deps` instead of `.deps` dir

## [1.5.3]
### Changed
- Changed `__get_model_from_prototype_path()` to exclude prims that are simultaneously materials
- The Selection Tree will no longer activate solely with mesh prims that are also materials
- Moved `__reference_file_paths()` to generic `prim_utils.py` from `model.py`

## [1.5.2]
### Changed
- Update to Kit 106.5

## [1.5.1]
### Fixed
- Fix a bug where light prototypes cannot be reselected in tree
- Fix naming for item identifiers for test readability

## [1.5.0]
### Changed
- Changed `get_selection` to use USD selection instead of the tree selection for better reliability

## [1.4.4]
### Changed
- update to use omni.kit.test public api

## [1.4.3]
### Fixed
- Fixed flaky test

## [1.4.2]
### Fixed
- Fix unnecessary selection of instance occurring after prim deletion

## [1.4.1]
### Fixed
- Fixed flaky test

## [1.4.0]
### Added
- Use specific icons for light types
- Added more info to tooltips

### Changed
- Made it harder to unintentionally deselect via the selection panel
- Applied Group selection behavior to both group types
- Cleaned up selection expansion logic and add typing
- Made it so clicking top group has no side effect since it can't be selected

### Fixed
- Fixed behavior where panel was not cleared completely on model change
- Fixed bug where add light button was triggered by shift selecting across it
- Only show light prims under "stage lights"

## [1.3.3]
### Fixed
- Fixed case where signals emitted before secondary selection was cleared on model change.

## [1.3.2] - 2024-08-05
### Added
- Added asset not in project directory popup

### Fixed
- Improved flakey tests

## [1.3.1] - 2024-07-16
### Added
- Copy menu hash disabling if there is no hash for the asset

## [1.3.0] - 2024-06-26
### Added
- Added shift-selection support
- Secondary selections for instance items
- Added `get_instance_selection()`

### Changed
- Instance items are no longer included as primary selections
- Removed `get_selection_by_type()`

## [1.2.7] - 2024-07-02
### Changed
- Removed the delete and duplicate button icons for asset reference light items in the selection tree

## [1.2.6]
### Changed
- Added omni.flux.commands as a test dependency

## [1.2.5]
### Changed
- Changed repo link

## [1.2.4]
### Changed
- Cleanup extension + fix default attrs

## [1.2.3] - 2024-06-10
### Added
- Right click menu for selection tree items

## [1.2.2]
### Changed
- Use updated `lightspeed.layer_manager.core` extension

## [1.2.1]
### Changed
- Update to Kit 106

## [1.2.0] - 2024-04-16
### Changed
- Cursor now visibly changes over scroll bars

## [1.1.1]
### Changed
- Set Apache 2 license headers

## [1.1.0] - 2024-03-20
### Added
- Model tree emptied event and subscription method

## [1.0.6] - 2024-03-13
### Changed
- Moved e2e test to its own directory

## [1.0.5] - 2024-02-07
### Added
- Added duplicate button for stage lights in selection tree

## [1.0.4] - 2023-10-20
### Fixed
- Fixed tests

## [1.0.3] - 2023-10-16
### Fixed
- Fixed item not centralized on selection on the scroll frame

## [1.0.2] - 2023-09-18
### Fixed
- Support adding stage lights to meshes
- Remove support for adding references to capture lights

## [1.0.1] - 2022-08-08
### Added
- Geometry subset support to selection tree

## [1.0.0] - 2022-06-09
### Added
- Created
