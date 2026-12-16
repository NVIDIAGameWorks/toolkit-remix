# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.8.11]
### Changed
- Removed the version pin on the property widget builder dependency.

## [1.8.10]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.8.9]
### Changed
- Use property widget major version 4 and its setter outcome contract.

## [1.8.8]
### Changed
- Use property widget major version 3 and its shared row clipboard interface.

## [1.8.7]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.8.6]
### Changed
- Update call sites to use renamed `LayerManagerCore` API: `get_layer_of_type()` and `get_layers_of_type()` (was `get_layer()` / `get_layers()`)

## [1.8.5]
### Changed
- Call `LayerManagerCore.is_valid_layer_type()` directly as a static method; remove local throwaway `LayerManagerCore` instantiation in validation path

## [1.8.4]
### Changed
- Applied new lint rules

## [1.8.3]
### Changed
- Modernize python style and enable more ruff checks

## [1.8.2]
### Changed
- Switched to ruff for linting and formatting

## [1.8.1]
### Changed
- Replaced decorator-based visibility filtering with subscription lifecycle management

## [1.8.0]
### Changed
- Renamed the extension to lightspeed.trex.project_setup.widget

## [1.7.3]
### Changed
- Updated dependency from lightspeed.error_popup.window to omni.flux.utils.dialog

## [1.7.2]
### Changed
- Adjusted spacing for the new vertical modding tabs

## [1.7.1]
### Fixed
- Fixed Test assets to large to work without LFS

## [1.7.0]
### Changed
- Update the documentation for Pydantic V2 compatbility

## [1.6.4]
### Changed
- Updated test to use `deps` instead of `.deps` dir

## [1.6.3]
### Changed
- Use left-aligned properties widget
- Changed minor parts of the layout to be more consistent

## [1.6.2]
### Changed
- Update to Kit 106.5

## [1.6.1]
### Changed
- Updated the look of the "Loading..." panel

## [1.6.0]
### Removed
- removed "Open Wizard" button from property panel

## [1.5.7]
### Changed
- Improved Mod File button labels

## [1.5.6]
### Changed
- update to use omni.kit.test public api

## [1.5.5]
### Fixed
- Fixed tests flakiness

## [1.5.4]
### Changed
- Setting visibility of capture window on property destruction

## [1.5.3]
### Changed
- Validation for mod file import

## [1.5.2]
### Changed
- Update to Kit 106

## [1.5.1] - 2024-04-24
### Fixed
- Capture list popup height calculation

## [1.5.0] - 2024-04-16
### Changed
- Cursor now visibly changes over scroll bars

## [1.4.0] - 2024-04-12
### Changed
- Project Wizard Window now references global instance

## [1.3.2]
### Changed
- Set Apache 2 license headers

## [1.3.1] - 2024-03-13
### Changed
- Moved e2e test to its own directory

## [1.3.0] - 2024-02-16
### Added
- Added a refresh button for the capture file list

## [1.2.0] - 2024-02-12
### Added
- Enabled headers for the captures list

## [1.1.1] - 2024-01-29
### Fixed
- Fix capture window size with scaled DPI screen

## [1.1.0] - 2023-10-16
### Added
- Added tests + fix selected item not centered in the scroll frame

## [1.0.0] - 2023-05-18
### Added
- Created
