# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [4.0.0]
### Changed
- Use prefix depth in place of the ancestor-name constructor argument for Meshes and Categories rows.

## [3.0.2]
### Changed
- The Meshes model sets `name_path` to `mesh_HASH` for a header row with `mesh_HASH/mesh` data. The header shows and
  toggles the same nickname as the mesh instances and the Selection Tree.

## [3.0.1]
### Changed
- Sourced Remix category display names from the authoritative USD schema.

### Fixed
- Updated category grouping tests to import schema-owned category display names.

## [3.0.0]
### Changed
- Changed Category groups to require refresh-prepared display names and category memberships, and consumed sparse inputs
  in grouped Category and Mesh views.

## [2.3.0]
### Changed
- Read USD facts and build Remix Category and Mesh groups in cancellable model workers.
- Declared the direct Pydantic runtime dependency.

### Fixed
- Preserve ancestor labels for duplicate category and mesh names.

## [2.2.2]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.2.1]
### Changed
- Updated documentation index to include all submodules

## [2.2.0]
### Added
- Added fallback group header in `MeshGroupsModel` for deleted `mesh_HASH` prims so they remain visible in the Mesh tab after their capture reference is removed

## [2.1.1]
### Changed
- Modernize python style and enable more ruff checks

## [2.1.0]
### Added
- Added `_build_item()` factory method to `CategoryGroupsModel` and `MeshGroupsModel`

### Changed
- Updated `CategoryGroupsModel` and `MeshGroupsModel` to use model-level item recycling via `_build_item()` for parent group items, preserving tree expansion states across refreshes
- Child items now use `_build_item()` directly (non-recycled) to prevent duplicate item issues
- Replaced `add_child()` calls with direct `parent` property assignment for tree item hierarchy

## [2.0.2]
### Changed
- Switched to ruff for linting and formatting

## [2.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.3.0]
### Added
- Added alphabetical sorting for the tree items

## [1.2.2]
## Changed
- rename trex prim utility names for clarity

## [1.2.1]
### Changed
- Made mesh grouping always use parent/child hierarchy labeling for children

## [1.2.0]
### Fixed
- Fixed issue where a prim could not be added to more than 1 category

## [1.1.0]
### Added
- Created with stage manager mesh tab

## [1.0.0]
### Added
- Created
