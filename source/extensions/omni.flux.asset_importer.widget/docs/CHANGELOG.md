# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.8.0]
### Added
- Filtered known incompatible Asset Library assets from browsing and search using a bundled static exclusion list.

### Fixed
- Prevented excluded Asset Library assets from being added through Shift-range selection.
- Excluded ten Asset Library assets that consistently log a source metadata hashing error during ingestion.

## [2.7.2]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [2.7.1]
### Changed
- Declared scan-folder items as leaves under the shared tree child-capability contract.

## [2.7.0]
### Changed
- Moved scanner UI ownership from core to the widget, with explicit exports, actionable invalid-input feedback, safe repeated scans, synchronized result-row scrolling, correct multi-row checkbox state, and single-pass core validation for dropped files.

## [2.6.10]
### Fixed
- Accepted uppercase USD extensions in file selection and drag-and-drop.

## [2.6.9]
### Added
- Provided a shared Normal Map Convention selector for material and model ingestion, with optional preservation of
  imported conventions and placement outside file-selection widgets

## [2.6.8]
### Fixed
- Kept scan-folder E2E tests on the intended local directory when Kit SDK 110's file picker returns a parent path.

### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.6.7]
### Changed
- File drop events are now received from the centralized drop router instead of subscribing directly to the window drop stream

## [2.6.6]
### Fixed
- In mass-ingestion (e.g. IngestCraft), drag-and-drop now adds files only to the visible tab (Model(s) or Material(s)), not to both lists.

## [2.6.5]
### Changed
- Applied new lint rules

## [2.6.4]
### Changed
- Modernize python style and enable more ruff checks

## [2.6.3]
### Changed
- Switched to ruff for linting and formatting

## [2.6.2]
## Fixed
- Fixed validation check for add button

## [2.6.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.6.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [2.5.14]
## Fixed
- Updated validation check to properly display error popup

## [2.5.13]
## Changed
- Changed texture validation to use lowercase on extension check

## [2.5.12]
## Changed
- Update to Kit 106.5

## [2.5.11]
### Fixed
- Fixed tests flakiness

## [2.5.10]
### Changed
- Updating tests for scan folder button

## [2.5.9] - 2024-09-03
### Added
- Added validation dialog to ingestion drag-drop
- Added validation of directories being dropped for ingestion
### Changed
- Refactored validation code into separate `ingestion_checker.py` file

## [2.5.8]
### Added
- Adding scan folder buttons

## [2.5.7]
### Changed
- Updating with centralized texture set logic

## [2.5.6] - 2024-06-04
### Changed
- File extension check now uses `get_invalid_extensions()` for textures
- Improved the `validation_failed_callback` error message

## [2.5.5]
### Changed
- Use updated `TEXTURE_TYPE_INPUT_MAP`

## [2.5.4]
### Changed
- Use updated `TextureTypes`

## [2.5.3]
### Changed
- Update deps

## [2.5.2]
### Changed
- Set Apache 2 license headers

## [2.5.1] - 2024-01-20
### Fixed
- Fixed dpi scale

## [2.5.0] - 2023-12-14
### Added
- Add height texture support

## [2.4.0] - 2023-12-06
### Added
- Add Asset Browser

## [2.3.0] - 2023-11-02
### Added
- Added common `item`
- Centralize validity of a file
- Add a file listener that check validity of files in realtime
- Show invalid files in red
- Add item changed event

## [2.2.1] - 2023-10-19
### Fixed
- Fixed tests for Kit 105.1

## [2.2.0] - 2023-10-06
### Added
- Add DEL keybind to remove items for `FileImportListWidget` and `TextureImportListWidget`

### Changed
- Fixed Texture Type detection for files having the same name and different roots
- Fixed Texture Type detection for files with no keywords

## [2.1.0] - 2023-08-28
### Added
- Add external drag and drop

## [2.0.0] - 2023-08-16
### Changed
- Use OmniURL instead of Pathlib
- Improved REGEX expressions for auto texture detection
- Fixed "Convention" layout

### Added
- Added multi-selection for `FileImportListWidget` file picker
- Added CTRL+A to select all items for `FileImportListWidget` and `TextureImportListWidget`

## [1.4.2] - 2023-08-04
### Fixed
- `--no-window` on the test

## [1.4.1] - 2023-08-02
### Added
- Support for OTH texture import

## [1.4.0] - 2023-07-24
### Changed
- Show file name rather than full path in texture list (show path in tooltip)
- Change Diffuse -> Albedo for technical correctness
- Implement user-pref for normal convention

## [1.3.0] - 2023-05-17
### Changed
- Added filtering to the importer widgets to only allow selecting valid file types.

## [1.2.0] - 2023-05-01
### Added
- Added texture importer tests.

## [1.1.0] - 2023-04-27
### Added
- Added texture importer widget.

### Changed
- Change the asset importer scroll bar to match the texture importer.

## [1.0.0] - 2023-03-17
### Added
- Init commit.
