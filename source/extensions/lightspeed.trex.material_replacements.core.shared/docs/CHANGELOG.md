# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [4.1.0]
### Added
- `get_material_inputs` reports `overridden_by`, the DDS texture the game loads instead of a material value, such as an albedo, roughness, metallic, emissive or subsurface color

## [4.0.0]
### Changed
- Renamed from `lightspeed.trex.texture_replacements.core.shared`; `TextureReplacementsCore` is now `MaterialReplacementsCore`. A refactor, not a new extension
- `ReplaceTexturesCommand` writes every shader input type, not only String and Asset
- `replace_texture_with_data_models` refuses an edit target outside the mod and inputs inside a placement
- Texture reads skip unset inputs, keep missing file paths and return paths as strings

### Added
- Moved in unchanged: `get_material_layer_stack` and `get_materials_from_prim` from the removed `lightspeed.trex.material.core.shared`, and the material panel's `create_material_overrides`, `remove_material_overrides`, `convert_materials` and `has_material_override`
- Added `get_prim_materials`, which gives each material's source and type, the prim's own material and the parent that covers it, and `MaterialTypeRequestModel` for the REST material actions
- Added `get_material_inputs`, which returns each visible input with its value, MDL default, label, description, group and `enable_if`, or only the inputs that match `search` and `textures`
- Added the dependency on `lightspeed.trex.asset_replacements.core.shared` for its capture check
- Added `set_material_inputs`, `MaterialValue` and `material_values` for typed batches in one undo step. They refuse an edit target outside the mod, inputs inside a placement, values outside the MDL hard range or declared choices, and non-numbers in a vector

## [3.0.1]
### Changed
- Point REST routing documentation at `lightspeed.trex.service.core`, which now serves the texture routes

## [3.0.0]
### Changed
- Added guarded texture-input discovery and atomic native undoable replacement batches, removing `use_undo_group` while preserving USD values, validating target-layer baselines, and rejecting duplicate shader-input targets.

## [2.0.4]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.0.3]
### Added
- Optional `target_layer` argument on `TextureReplacementsCore.replace_textures` so `ChangeProperty`, `RemoveProperty`, and `RemoveOverride` target a specific layer.

## [2.0.2]
### Changed
- Modernize python style and enable more ruff checks

## [2.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.2.4]
## Fixed
- Fixed Kit 106.5 issue where non-existing attributes aren't created

## [1.2.3]
## Fixed
- Fixed validator shader input logic for 106.5

## [1.2.2]
## Fixed
- Fixed shader input logic for 106.5

## [1.2.1]
## Changed
- rename trex prim utility names for clarity

## [1.2.0]
## Added
- Added the ability to remove properties when replacing textures
- Added the ability to use or not an undo group

## Changed
- Update texture validator to pass when None (remove replacement)

## [1.1.4]
## Changed
- Update to Kit 106.5

## [1.1.3]
## Changed
- update to use omni.kit.test public api

## [1.1.2]
### Fixed
- Fixed tests flakiness

## [1.1.1]
### Fixed
- Fixed hot-reload by allowing reuse of the validators

## [1.1.0]
### Added
- Added ability to filter get assets on a specific layer

## [1.0.1]
### Changed
- Don't use pydantic for typing to fix documentation

## [1.0.0] - 2023-11-06
### Added
- Created
