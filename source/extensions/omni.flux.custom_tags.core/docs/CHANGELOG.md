# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.3.0]
### Added
- `get_tag_path`, `validate_tag_name`, and the batch methods `add_prims_to_tag` and `remove_prims_from_tag`

### Changed
- Every tag write is one undo step in the root layer; a failed one is undone in full
- `create_tag` and `rename_tag` refuse empty, non-identifier and reserved names and return the name made; `delete_tags` and the batch methods return whether the edit was made
- `get_prim_tags` also takes a prim path
- Adding or removing several prims at once writes the tag once instead of once per prim, so big batches no longer take minutes

### Fixed
- Redo writes tag edits to the root layer, and undoing the tag window's Apply keeps the tags prims already had

## [1.2.6]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.2.5]
### Added
- `prim_has_any_tag`: returns True if a prim belongs to any of the given tag collections (OR logic)
- `refresh_stage`: re-fetches the stage from the USD context (needed when stage opens after core construction)

## [1.2.4]
### Changed
- Applied new lint rules

## [1.2.3]
### Changed
- Modernize python style and enable more ruff checks

## [1.2.2]
### Changed
- Switched to ruff for linting and formatting

## [1.2.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.2.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.1.0]
### Added
- Added `get_tag_prims` method and associated tests

## [1.0.0]
### Added
- Created
