# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.4.8]
### Fixed
- Released the owned preview viewport and its listeners when the layout is destroyed.

## [1.4.7]
### Fixed
- Propagated ingestion window and preview-panel visibility to the viewport so hidden previews defer renderer initialization and resume when shown.
- Preserved the ingestion preview pause across window visibility changes until every running ingestion core finishes.

### Changed
- Removed the preview E2E test and its test-only plugin dependencies.

## [1.4.6]
### Fixed
- Restored the embedded "Show in viewport" panel by creating its viewport in the current mass-ingestion frame.

### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.4.5]
### Fixed
- Destroyed the Mass Validation child widget when tearing down the mass-ingestion layout

## [1.4.4]
### Changed
- Tab page visibility is now the single source of truth for drop routing; removed redundant list widget visibility sync

## [1.4.3]
### Fixed
- Visibility sync for Model(s) / Material(s) tabs so drag-and-drop goes to the correct list in mass-ingestion.

## [1.4.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.4.1]
### Changed
- Replaced decorator-based visibility filtering with window_visible early-return checks

## [1.4.0]
### Added
- Added WorkspaceWidget interface implementation
- Added skip_when_widget_is_invisible decorator for performance optimization
- Added unit tests for visibility filtering

## [1.3.2]
### Changed
- Removed dependency on base layout class and refactored to standalone widget

## [1.3.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.3.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.2.5]
## Changed
- Update to Kit 106.5

## [1.2.4]
### Fixed
- Fixed tests flakiness

## [1.2.3]
### Changed
- Changed repo link

## [1.2.2]
### Changed
- Use updated constant

## [1.2.1]
### Changed
- Update to Kit 106

## [1.2.0]
### Changed
- Implement the `show()` function

## [1.1.1]
### Changed
- Set Apache 2 license headers

## [1.1.0] - 2024-01-21
### Changed
- Nuke the splitters (too bugged)

## [1.0.1] - 2023-12-11
### Changed
- Minor change for API rename (ViewportUI)

## [1.0.0] - 2022-06-09
### Added
- Created
