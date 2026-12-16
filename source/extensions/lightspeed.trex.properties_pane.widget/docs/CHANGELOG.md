# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.18.1]
### Removed
- Removed the unused `lightspeed.trex.material.core.shared` dependency; that extension is folded into `lightspeed.trex.material_replacements.core.shared`.

## [1.18.0]
### Added
- Added Object and Material section menu actions to transfer all property modifications to a layer, and selected-row transfers from property menus.

## [1.17.11]
### Fixed
- Revealed the working layer when returning to Editor through layouts or dock tabs while preserving row selection and the Layers section state.

### Changed
- Clarified Editor display, Layers section, and layer manager visibility callback names without changing behavior.
- Scheduled edit-target framing from the Properties pane and canceled pending work when its Layers section is hidden or the pane is destroyed.
- Required layer-tree widget 1.16.0 or newer for edit-target framing.

## [1.17.10]
### Fixed
- Show material particle properties from mesh selections using supported authoring paths shared by editing, pinning, and definition transfer.

## [1.17.9]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.17.8]
### Fixed
- Replaced fixed frame waits in end-to-end tests with waits for the expected UI state, so that slow CI runners no longer exceed the test timeout.

## [1.17.7]

### Fixed

- Cleared Object, Material, Particle, and Logic pins and property targets when their USD stage closes, including hidden or collapsed panels.

## [1.17.6]
### Added
- Added end-to-end coverage for the Material Properties panel with a replacement mesh whose materials are bound on GeomSubsets.

## [1.17.5]
### Fixed
- Shared selected prims across Properties panels within each refresh.

## [1.17.4]
### Added
- Added end-to-end coverage for synchronized inter-field link toggles, initial X-to-Y/Z copying, grouped Position
  visuals, immediate first-field typing, undo, and unlinking.

## [1.17.3]
### Added
- Added Material Properties header menu actions to expand or collapse all material property groups.
- Extended property section header menus with expand and collapse all actions for object, particle, and logic property groups.

## [1.17.2]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.
- Matched other viewport-backed tests by excluding known Kit SDK 110 OpenGL interop shutdown noise.

### Fixed
- Disabled empty horizontal scrolling in the Properties pane.

## [1.17.1]
### Fixed
- Added regression coverage for replacement xform edits that must not author overrides until a value changes.

## [1.17.0]
### Added
- Added property editor menu actions to transfer authored property modifications to another replacement layer.
- Added transfer action affordances to material and particle property section headers.

## [1.16.1]
### Fixed
- Fixed Selection panel instance frame buttons so they focus the active viewport

## [1.16.0]
### Fixed
- Normalized particle multi-selection so particle targets win over create-only targets and instance-backed selections dedupe by prototype path

## [1.15.5]
### Changed
- Update call sites to use renamed `LayerManagerCore` API: `get_layer_of_type()` and `get_layers_of_type()` (was `get_layer()` / `get_layers()`)

## [1.15.4]
### Changed
- Applied new lint rules

## [1.15.3]
### Changed
- Reverted back to Label identifier for item_prim with new NicknameField

## [1.15.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.15.1]
### Changed
- Updated tests to use new StringField identifier for item_prim

## [1.15.0]
### Added
- Added automatic expansion of mod.usda layer in LAYERS panel

## [1.14.4]
### Changed
- Replaced decorator-based visibility filtering with window_visible early-return checks

## [1.14.3]
### Changed
- Enabled horizontal scrollbar in the Properties pane

## [1.14.2]
### Changed
- Integrated LogicGraphCore for consistent graph root prim detection

## [1.14.1]
### Changed
- Code formatting improvements

## [1.14.0]
### Added
- Added logic graph properties panel for OmniGraph node editing

## [1.13.0]
### Changed
- Renamed the extension to lightspeed.trex.properties_pane.widget

## [1.12.0]
### Added
- Added workspace integration for dockable Properties window

### Changed
- Refactored to use context.get_stage() instead of caching stage reference
- Updated UI styling and spacing for workspace layout

## [1.11.0]
### Changed
- Adjusted spacing for the new vertical modding tabs

## [1.10.1]
### Fixed
- Fixed logic to enable particle system creation on prims

## [1.10.0]
### Added
- Added the ability to create particle systems on valid target prims

## [1.9.0]
### Changed
- Add properties pane

## [1.8.0]
### Changed
- Expand the layers panels by default

## [1.7.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.7.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.6.1]
## Changed
- Update variables and resource locations for extension testing matrix (ETM) compliance

## [1.5.0]
## Changed
- Disabled the selection history

## [1.6.0]
### Fixed
- Fixed Object Property pinning

### Added
- Pin label checking in tests

### Changed
- Property pinning now works with generic USD selection

## [1.4.1]
## Changed
- Added check for frame visibility in refresh

## [1.4.0]
### Changed
- Material property widget & pinning now driven by USD stage selection
- Direct material prim selection now populates the material property widget
- Fixed test bug where tests couldn't re-run without failing

## [1.3.2]
### Changed
- Update to Kit 106.5

## [1.3.1]
### Fixed
- Fixed widgets refreshing when collapsed

## [1.3.0]
### Changed
- Allow the widgets to display information even when the selection panel is collapsed

## [1.2.13]
### Changed
- update to use omni.kit.test public api

## [1.2.12]
### Fixed
- Fixed tests flakiness

## [1.2.11]
### Changed
- Clarified naming

## [1.2.10]
### Fixed
- Fixed case where panel was not cleared when selection cleared.

## [1.2.9]
### Fixed
- Adding layer validation tests

## [1.2.8]
### Fixed
- Fixed layer validation

## [1.2.7]
### Fixed
- Fixed layer validation for new layer

## [1.2.6]
### Changed
- Added a layer type check in validation

## [1.2.5] - 2024-07-11
### Changed
- Added `_ItemInstanceMesh` as a last option type for `_get_selection_name_by_type()`
- Simplified `_get_selection_name_by_type()`

## [1.2.4]
### Changed
- Added another fetch for drop down

## [1.2.3]
### Changed
- Changed repo link

## [1.2.2]
### Changed
- Update to Kit 106

## [1.2.1]
### Changed
- Set Apache 2 license headers

## [1.2.0] - 2024-03-25
### Added
- Attribute pinning

### Fixed
- Properties pane clearing when nothing is selected

## [1.1.1] - 2024-03-13
### Changed
- Moved e2e test to its own directory

## [1.1.0] - 2022-10-16
### Added
- Refresh only when the frame is no collapsed
- Added tests

## [1.0.1] - 2022-08-10
### Changed
- Rename function

## [1.0.0] - 2022-06-09
### Added
- Created
