# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.1.6]
### Fixed
- `remove_material_override()` clears the prim's material binding and deletes only the binding's targets that are child materials of the prim, the overrides the panel creates, instead of the material the prim renders with. A child material that another prim still binds is kept.

## [1.1.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.1.4]
### Changed
- Update call sites to use renamed `LayerManagerCore` API: `get_layer_of_type()` and `get_layers_of_type()` (was `get_layer()` / `get_layers()`)

## [1.1.3]
### Changed
- Applied new lint rules

## [1.1.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.0.6]
### Changed
- Moved `get_materials_from_prim_paths()` to flux and changed this LSS version into a wrapper

## [1.0.5]
### Changed
- Changed repo link

## [1.0.4]
- Use updated `lightspeed.layer_manager.core` extension

## [1.0.3]
### Changed
- Update to Kit 106

## [1.0.2]
### Changed
- Set Apache 2 license headers

## [1.0.1] - 2024-02-28
### Added
- Created
