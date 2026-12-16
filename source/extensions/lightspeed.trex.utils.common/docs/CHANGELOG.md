# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.8.0]
### Changed
- Made `camera.compute_world_range` public, so the asset core reads prim bounds as the viewport frames them

## [2.7.0]
### Added
- Extended property-transfer filtering to handle batches with shared source-layer eligibility.

## [2.6.0]
### Added
- Added shared particle selection and named creation targets that resolve instance bindings to supported mesh and material authoring paths.

## [2.5.4]
### Fixed
- Used shared schema-aware light classification when identifying light prims, including derived and versioned light schemas.

## [2.5.3]
### Fixed
- Avoided redundant prim-stack and parent-reference reads during traversal.

## [2.5.2]
### Changed
- Allowed shared prim classifiers to reuse a caller-precomputed prim path.

## [2.5.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.5.0]
### Added
- Added session-layer pseudo-orthographic perspective camera helpers for Remix inspection views
- Added shared helpers for capture game-camera authority, perspective camera copying, and navigation redirection

### Fixed
- Blocked camera-mutating actions with a warning when capture game-camera redirection fails
- Copied perspective camera render attributes and close clipping to pseudo-orthographic inspection cameras
- Copied composed game-camera schema values and world transforms when redirecting navigation to the perspective camera
- Used authored transform operation values when reading camera translation

## [2.4.0]
### Added
- Added transferable USD spec filtering utilities.

## [2.3.2]
### Added
- Added a shared USD light utility for typed and schema-applied light prim detection

## [2.3.1]
### Fixed
- Fixed reference child discovery for over-only mesh prims with authored Remix reference children

## [2.3.0]
### Added
- Added `is_ghost_prim`, `find_prim_with_references`, and `has_replacement_ref_edits` shared prim detection utilities
- Added `is_empty_mesh_prim` utility to detect `mesh_HASH` prims whose capture reference has been removed

## [2.2.3]
### Changed
- Applied new lint rules

## [2.2.2]
### Changed
- Modernize python style and enable more ruff checks

## [2.2.1]
### Changed
- Switched to ruff for linting and formatting

## [2.2.0]
### Added
- Added is_mesh_asset and is_light_asset utility functions for asset type validation

## [2.1.0]
### Added
- Added is_in_mesh_group and is_in_light_group utility functions for prim path validation

## [2.0.3]
## Added
- Added `is_a_prototype` to check for mesh_HASH paths only

## [2.0.2]
## Fixed
- Fixed crash when layer identifier is a pathlib.Path

## [2.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.5.1]
## Fixed
- Added typing to `get_reference_file_paths` and added to `__all__`

## [1.5.0]
## Added
- Added `get_reference_file_paths` to `prim_utils.py`

## [1.4.0]
## Changed
- Renamed trex prim utility names for clarity

## [1.3.2]
### Added
- Added dialog utils

## [1.3.1]
### Added
- Added user_utils.py
- Added `get_user_key` to user utils

## [1.3.0]
### Added
- Added `is_layer_from_capture` to asset utils

## [1.2.2]
### Added
- Added option to not ignore invalid paths for `is_asset_ingested()`

## [1.2.1]
### Changed
- Changed repo link

## [1.2.0]
### Added
- Added ability to filter by layer in `get_prim_paths` and `filter_prims_paths`

## [1.1.1]
### Changed
- Don't use pydantic for typing to fix documentation

## [1.1.0]
### Added
- Added `asset_utils`
- Added `prim_utils`

### Changed
- Renamed `file_path` to `file_utils`

## [1.0.2]
### Changed
- Update to Kit 106

## [1.0.1]
### Changed
- Set Apache 2 license headers

## [1.0.0] - 2024-02-28
### Added
- Created
