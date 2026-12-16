# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [4.0.1]
### Changed
- Removed the version pin on the Flux widget utilities dependency.

## [4.0.0]
### Added
- Added type-compatible Paste Selected, shared availability explanations, and per-property setter feedback for rejected or clamped values while keeping copy, menu, and deferred-only actions silent.

### Fixed
- Released the test fixture's delegate and owned paste dialog during cleanup.
- Preserved anchored source strings for material validation callbacks and dialog-owned completion for deferred edits.

### Changed
- Kept clipboard matching, failure logging, and notifications in the existing helper with one returned `PasteSummary`, row-declared types, and setter outcomes; passed anchored asset strings to models that own destination formatting, validation, and authoring, with consolidated real USD workflow coverage.

## [3.1.0]
### Added
- Added `CallbackValueModel`, a value model for one typed value that its owner reads and writes through callbacks.

## [3.0.1]
### Fixed
- Fixed copying unauthored virtual vector defaults so pasting receives scalar channel values instead of repeated full vectors.

## [3.0.0]
### Changed
- Centralized property clipboard handling in `AttributeCopyPasteHelper` using `source_rows`/`target_rows` keywords and `set_row_values`, with one synchronous paste undo group, hidden editable primaries, effective model defaults, distinct unlinked components, normalized last-source asset paths, and destination-relative USD asset paste. Export `TestItem` directly from its test module. Expose shared read-only `is_virtual` and simplify menu checks. Removed distributed row serialization/application, value-model paste hooks, and support for old clipboard envelopes.

## [2.12.10]
### Fixed
- Avoid an unnecessary redraw when a property widget first measures an unchanged name column.

### Changed
- Make initial column layout regression test exports and documentation explicit.

## [2.12.9]
### Fixed
- Groups without children no longer expand in the shared tree delegate.

## [2.12.8]
### Changed
- Coordinated linked drag-field rows across property widget rebuilds and active-row changes.

## [2.12.7]
### Changed
- Exposed PropertyWidget tree column sizing options while preserving default minimum column widths

## [2.12.6]
### Added
- Added shared expand-all and collapse-all helpers for property widget `ItemGroup` rows.

### Changed
- Made `ItemGroup` row content toggle expansion in the property widget tree without selecting the group children.

### Fixed
- Cleared the property widget's delegate expansion callback during destroy to avoid retaining destroyed widgets.
- Guarded bulk group expansion calls after the property widget has been destroyed.

## [2.12.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

### Fixed
- Kept fixed-label-column property fields inside the property panel while resizing.

## [2.12.4]
### Changed
- Added tooltip support to shared item group name models so grouped outlet rows can reuse generic static labels.

## [2.12.3]
### Changed
- Added default property edit interaction hooks to shared item models so delegates can use explicit model calls

## [2.12.2]
### Fixed
- Updated drag widget e2e coverage to expect soft bounds to allow typed values outside the drag range

## [2.12.1]
### Fixed
- REMIX-4585: `Item.apply_serialized_data` now opens a paste window around the deserialize loop so multichannel USD value models can refresh sibling caches between sequential channel writes

## [2.12.0]
### Added
- Added hidden row handling in property trees so externally hidden items stay filtered, refreshed, and protected from claim-hidden companion row resets

## [2.11.3]
### Fixed
- Hardened property widget tree UI test helpers to reduce timing flakiness while validating the refactored drag widget behavior

## [2.11.2]
### Changed
- Added shared batch-edit defaults to item models so drag delegates can opt into grouped undo without widget-specific type checks

## [2.11.1]
### Changed
- REMIX-5117: Updated test imports to use renamed `FloatDragField` delegate (was `FloatSliderField`)

## [2.11.0]
### Added
- Edit group item support for multi-attribute grouped field builders (e.g. curve editor buttons)
- Delegate now routes `USDAttributeEditGroupItem` through edit-group-specific field builders

## [2.10.5]
### Changed
- Applied new lint rules

## [2.10.4]
### Changed
- Added return type annotation `-> list[Item]` to `Model.get_item_children()` for clearer typing

## [2.10.3]
### Changed
- Modernize python style and enable more ruff checks

## [2.10.2]
### Changed
- Updated tests to use `TreeItemBase.parent` setter for adding children (compatibility with omni.flux.utils.widget 1.24.0)

## [2.10.1]
### Changed
- Switched to ruff for linting and formatting

## [2.10.0]
### Added
- Added `expanded` parameter to `ItemGroup` for default expansion state in PropertyWidget

## [2.9.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.9.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [2.8.0]
## Added
- Added the ability to left-align the property names

## [2.7.2]
## Changed
- Update to Kit 106.5

## [2.7.1]
### Fixed
- Fixed tests flakiness

## [2.7.0]
### Changed
- Refactored ItemModels to clarify relationship with base omni.ui classes
- Rename `BaseItemModel` to `_SetValueCallbackManager` to clarify responsibility. Behavior can still be modified via the model, and without needing to subclass BaseItemModel.

## [2.6.1]
### Changed
- Use generic centralized LayerTree model

## [2.6.0]
### Changed
- Use centralized LayerTree widget

## [2.5.2] - 2024-04-24
### Added
- Added tests for property widget

### Changed
- Adjusted `Item.__repr__` for easier debugging

## [2.5.1]
### Changed
- Update deps

## [2.5.0] - 2024-04-02
### Added
- Added `FieldBuilder` object used to provide the `Delegate` ways to customize UI widgets created per-item
- Added `FieldBuilderRegistry` used to assist in creating `FieldBuilder` instances
### Changed
- Update `Delegate` to optionally accept `list[FieldBuilder]` in init to customize widgets per-item
- Update `TestDelegate` to use new `FieldBuilder` for UI creation

## [2.4.4]
### Changed
- Set Apache 2 license headers

## [2.4.3] - 2024-03-25
### Changed
- Update `ItemModel` repr to improve debugging

## [2.4.2] - 2024-02-09
### Added
- Add copy/paste functionality for items within the property treeview
- Add serialization methods for `Item` and `ItemModel` to handle copy/paste serialization round trips
- Add e2e and unit tests for copy/paste functionality

### Changed
- Update TreeView selection logic for left/right clicks

## [2.4.1] - 2024-01-19
### Changed
- Keep widget focus when editing a value
- Modify how "virtual" attributes are presented

## [2.4.0] - 2023-06-01
### Added
- Pre and post callback during `set_value` for items
- Add `block_set_value()` to be able to block the `set_value()` function to be executed

### Fixed
- fix `__repr__` crash

## [2.3.2] - 2023-03-13
### Fixed
- Fixed missing key exception in the delegate

## [2.3.1] - 2023-01-13
### Fixed
- Fixed expansion being forced on unknown items

## [2.3.0] - 2023-01-13
### Added
- Added expansion state recovery on item changed

## [2.2.0] - 2022-11-01
### Changed
- Added dummy method for layer override indicators

## [2.1.0] - 2022-07-08
### Added
- Be able to set the default column widths of the tree
- Now the items can have a hierarchy
- Be able to set a "display" function (`set_display_fn()`) to display the value differently

## [2.0.0] - 2022-07-08
### Changed
- Refactor everything to use a treeview

## [1.1.0] - 2022-06-20
### Changed
- widget builder now supports multiple stages and use multiple property panels
- widget builder now supports vec2, vec4, string types

## [1.0.2] - 2022-06-13
### Changed
- destroy() implementations now use reset_default_attrs helper

## [1.0.1] - 2022-06-13
### Changed
- Fix crash when multiple property panels have a field with the same attribute name

## [1.0.0] - 2022-04-19
### Added
- Init commit.
