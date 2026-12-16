# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [4.3.0]
### Added
- `get_reference_with_data_model` can also list the references the children of a prim's model hold, as children of the prim, and give each reference's file on disk

## [4.2.0]
### Added
- Added `LightsCore.get_instance_light_path`, which gives a new light's path in the instance its parent was given in

### Changed
- `TexturesResponseModel` returns texture paths as strings

### Fixed
- Texture reads skip unset inputs and keep unresolved file paths

## [4.1.0]
### Added
- Added `Setup.frame_prim_paths_with_data_model`, which frames prims in the viewport as Focus in Viewport does
- Added `SetSelectionRequestModel`, which takes the prims to select as a list in a request body

## [4.0.0]
### Added
- Added `Setup.set_prim_xform`, which sets a prim's transform with the rules of the viewport gizmo and refuses an edit target outside the mod layer, the `Setup.get_xform_with_data_model` and `Setup.set_xform_with_data_model` wrappers, and the `extended_selection` option of `GetPrimsQueryModel`

### Changed
- `LightsCore` accepts a path in an instance and acts on the same prim in its model, instead of a refusal
- Renamed `PrimReferencePathParamModel` to `ExistingPrimPathParamModel`, which the reference and transform routes share
- `AssetReplacementsValidators.is_valid_mesh` takes a `context_name` and accepts a prim in an instance whose model exists
- `replace_reference_with_data_model` and `append_reference_with_data_model` refuse an edit target outside the mod layer, as `set_prim_xform` does

## [3.5.0]
### Added
- Added `LightsCore`, which lists, changes, adds and deletes the lights the game draws, with the values it uses

## [3.4.5]
### Fixed
- Restored empty source ancestors when undoing layer transfers that prune the last override.

## [3.4.4]
### Fixed
- Fixed the instance path of a nested replacement prim: one capture-root match gives the instance hash and the path below it.

## [3.4.3]
### Added
- Added validated light copy and paste operations for mesh asset, descendant, and instance destinations, with console success and failure messages.

## [3.4.2]
### Fixed
- Reduced repeated instance, scope, and capture-classification work during bulk selection.

## [3.4.1]
### Added
- Added selective reference removal and replacement to `Setup`, and optional stage and ancestor-cache keywords on the reference validators for single-pass traversals.

## [3.4.0]
### Changed
- Optimized capture-layer checks with caller-scoped layer caching.

## [3.3.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [3.3.4]
### Added
- Added asset-replacement core methods for transferring authored USD specs between replacement layers.

## [3.3.3]
### Added
- Added shared typed replacement asset validation helpers

## [3.3.2]
### Added
- Added a shared `replace_reference` core method for remove-and-add reference replacement flows.

### Fixed
- Fixed reference replacement undo so remove-and-add operations are grouped atomically while callers with an outer undo group can opt out.

## [3.3.1]
### Fixed
- Fixed skinned replacement assets with large uniform bind-space scale appearing oversized in the Toolkit viewport while preserving runtime scale.

## [3.3.0]
### Added
- REMIX-1926: Added `copy_replacement_overrides_to_path` to copy replacement-layer override specs for a prim and all its descendants to a new path, across the replacement layer and all its sublayers

## [3.2.1]
### Changed
- Update call sites to use renamed `LayerManagerCore` API: `get_layer_of_type()` and `get_layers_of_type()` (was `get_layer()` / `get_layers()`)

## [3.2.0]
### Added
- Added `remove_prim_reference_overrides` method for selectively removing only reference arc overrides while preserving attribute opinions

### Fixed
- Fixed `remove_reference` skipping child cleanup for cross-layer references to prevent double-press delete behavior

## [3.1.7]
### Fixed
- Fixed AttributeError in validators when called with no stage loaded

## [3.1.6]
### Changed
- Applied new lint rules

## [3.1.5]
### Changed
- Modernize python style and enable more ruff checks

## [3.1.4]
### Changed
- Switched to ruff for linting and formatting

## [3.1.3]
### Changed
- Updated TYPE_CHECKING import references for renamed selection_tree.widget extension (no runtime dependency)

## [3.1.2]
### Changed
- Updated dependency from lightspeed.error_popup.window to omni.flux.utils.dialog

## [3.1.1]
### Changed
- Added ability for the `get_textures_from_material_path` function to take a shader prim as input directly

## [3.1.0]
### Changed
- Use prim utils method to get prototypes

## [3.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [3.0.0]
## Changed
- Updated Pydantic to V2

## [2.5.6]
### Changed
- Adding prim selection after removing overrides

## [2.5.5]
### Changed
- Updated test to use new `cube.usda` material

## [2.5.4]
### Fixed
- Fixed some validators and core functions with bugs discovered during testing

## [2.5.3]
### Changed
- rename trex prim utility names for clarity

## [2.5.2]
### Changed
- Update to Kit 106.5

## [2.5.1]
### Changed
- Fix for skel logic if not fully defined.

## [2.5.0]
### Changed
- Changed `get_default_output_directory_with_data_model` to add the ability to specify which default path to use

## [2.4.0]
### Changed
- Separated skeleton logic into its own module

### Added
- created a class to help with skel remapping operations

## [2.3.6]
### Changed
- update to use omni.kit.test public api

## [2.3.5]
### Fixed
- Fixed tests flakiness

## [2.3.4]
### Changed
- Fixed `replace_reference_with_data_model` function crash

## [2.3.3]
### Changed
- Clarified naming

## [2.3.2]
### Fixed
- Fixed `append_reference_with_data_model` function crash

## [2.3.1]
### Fixed
- Fixed `select_prim_paths_with_data_model` function crash

## [2.3.0]
### Changed
- Changed `prim_is_from_a_capture_reference` to work with any prim, not just meshes

## [2.2.0] - 2024-08-06
### Added
- Asset within project directory checker
- USD (+ metadata) copier
- Added option to not ignore invalid paths for `was_the_asset_ingested()`

## [2.1.4]
### Fixed
- Fixed hot-reload by allowing reuse of the validators

## [2.1.3]
### Added
- Added function for adding attribute

## [2.1.2]
### Changed
- Remove parent prim override if there are no changed attrs

## [2.1.1]
### Changed
- Changed repo link

## [2.1.0]
### Added
- Added ability to filter get assets on a specific layer

## [2.0.1]
### Changed
- Don't use pydantic for typing to fix documentation

## [2.0.0] - 2022-11-16
### Added
- Added `with_data_model` functions equivalents for existing functions
- Added data models representing the various requests and responses possible
- Added validators for the data models

## [1.1.4]
### Changed
- Update to Kit 106

## [1.1.3]
### Fixed
- Updated some typing

## [1.1.2]
### Changed
- Set Apache 2 license headers

## [1.1.1] - 2024-03-13
### Changed
- Moved unit test to its own directory

## [1.1.0] - 2022-08-10
### Added
- Expose some API as static

## [1.0.1] - 2022-08-08
### Added
- Support for Geometry Subsets

## [1.0.0] - 2022-06-09
### Added
- Created
