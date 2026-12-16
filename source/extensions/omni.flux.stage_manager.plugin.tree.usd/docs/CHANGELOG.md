# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [6.0.0]
### Added
- Canonical USD rows use `PrimNameCore.get_label()` with the same prim path and prefix depth as the name field.

### Changed
- Set the prefix depth directly on grouped rows in place of the ancestor-name constructor argument.

## [5.0.0]
### Added
- Added `VirtualGroupsItem.name_path`. It binds the name field of a row to a prim that is not the row data.

### Changed
- `VirtualGroupsItem.display_text_fn` takes a prim path, not a prim.
- `VirtualGroupsItem.build_widget` builds the name field from `omni.flux.prim_name.widget`.
- `VirtualGroupsItem.build_widget` takes the USD context name and gives it to the name field.

### Removed
- Removed `nickname_field` and `show_nickname_key` from the tree items.

## [4.0.1]
### Fixed
- Used shared schema-aware light classification to group supported derived and versioned light schemas by light type.

## [4.0.0]
### Changed
- Changed grouped tree models to consume sparse context inputs and refresh-prepared display names, Material bindings,
  and Custom Tag memberships instead of rediscovering them in the model worker, while reusing stable Prim-path hashes
  and lazy icon-map lookup during tree preparation.

## [3.0.0]
### Changed
- Updated context-menu payloads to accept proxy rows while continuing to provide canonical items to USD actions.

## [2.7.0]
### Changed
- Read USD facts and build Prim, Light, Material, Tag, and Skeleton groups in cancellable model workers.
- Declared the direct Pydantic runtime dependency.

### Fixed
- Keep skeleton naming, parent wiring, and custom-tag helper lifetimes local to each refresh worker.

## [2.6.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.6.4]
### Changed
- Replaced style dict references with named styles in `VirtualGroupsItem` to fix import-time errors

## [2.6.3]
### Fixed
- REMIX-5078: Fixed crash when resolving prim icon type on expired prims after delete or restore

## [2.6.2]
### Changed
- Applied new lint rules

## [2.6.1]
### Changed
- Removed unnecessary string-quoted type annotations

## [2.6.0]
### Added
- Added NicknameField to the tree items

## [2.5.1]
### Changed
- Modernize python style and enable more ruff checks

## [2.5.0]
### Added
- Added `_build_item()` factory methods to `VirtualGroupsModel`, `LightGroupsModel`, `MaterialGroupsModel`, and derived models

### Changed
- Updated all group models (`LightGroupsModel`, `MaterialGroupsModel`, `VirtualGroupsModel`, etc.) to use `_build_item()` for item creation
- Replaced `add_child()` calls with direct `parent` property assignment throughout

## [2.4.1]
### Changed
- Switched to ruff for linting and formatting

## [2.4.0]
## Added
- Added a nickname attribute to the tree items

## [2.3.1]
### Changed
- Updated to use centralized `get_prim_type_icons()` from `omni.flux.utils.common`

## [2.3.0]
## Added
- Added icon support for prims tab

## [2.2.0]
## Added
- Support for context menu

## [2.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.11.1]
- Made Lights Groups Tree Plugin items icons more consistent with the other tree items

## [1.11.0]
- Added alphabetical sorting for the tree items

## [1.10.0]
- Added `MaterialGroupsTreePlugin` plugin
- Added matching `MaterialGroupsItem`, `MaterialGroupsModel`, `MaterialGroupsDelegate` classes

## [1.9.2]
## Changed
- Apply new display name style to lights tab

## [1.9.1]
## Changed
- Apply new display name style to skeleton tab

## [1.9.0]
## Added
- Added `CustomTagGroupsTreePlugin` and related classes

## Changed
- Changed the VirtualTree item class to display virtual groups using a specific style

## [1.8.0]
## Changed
- All USD Tree Models now get a `context_name` in their constructor

## [1.7.0]
## Added
- Added a skeleton tree plugin

## [1.6.1]
### Fixed
- Fixed tests flakiness

## [1.6.0]
### Changed
- Make set_context_name() an explicit method for plugins

## [1.5.0]
### Changed
- Use the updated `context_data` data structure and filter utils function

## [1.4.1]
### Fixed
- Added missing `is_virtual` property in the `VirtualGroupsItem` class

## [1.4.0]
### Changed
- Use updated refresh logic and `build_items` & `build_item` methods to build the tree on refresh

## [1.3.2]
### Changed
- Display light type icons for every item

## [1.3.1]
### Fixed
- Clear the items on refresh before re-adding new items

## [1.3.0]
### Added
- Added `LightGroupsTreePlugin` plugin
- Added matching `LightGroupsItem`, `LightGroupsModel`, `LightGroupsDelegate` classes

## [1.2.0]
### Added
- Added `StageManagerUSDTreeItem`, `StageManagerUSDTreeModel` & `StageManagerUSDTreeDelegate` USD bases

## [1.1.0]
### Added
- Added the `PrimGroupsTreePlugin`

### Changed
- Implemented the added virtual function

## [1.0.0]
### Added
- Created
