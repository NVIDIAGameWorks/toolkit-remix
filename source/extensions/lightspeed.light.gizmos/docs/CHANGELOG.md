# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.4.4]
### Fixed
- Kept light icons visible after the viewport is resized.

## [1.4.3]
### Removed
- Removed screenshot-based light gizmo tests, reference images, and test display overrides.

### Added
- Added real viewport tests for light icon shape, size, visibility, and selection.

## [1.4.2]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.4.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.4.0]
### Added
- `Spotlight Cones` toggle under the Lights section, backed by `/persistent/app/viewport/manipulator/spotlightConeVisible` (visualization implemented in `lightspeed.ui_scene.light_manipulator`)

## [1.3.1]
### Fixed
- REMIX-3969: Hide light gizmos when the light's parent prim is absent from the active capture's composition (parent has only `over` opinions, no `def` or `class` defining specifier); eliminates viewport clutter and substantial FPS loss in projects with multi-capture light overrides

## [1.3.0]
### Changed
- Replaced the built-in viewport Lights row with a custom Lights section
- Grouped the light gizmo, manipulator, and intensity-control toggles under that custom Lights section

## [1.2.1]
### Changed
- Modernize python style and enable more ruff checks

## [1.2.0]
## Changed
- Generalized viewport gizmo selection to support particles

## [1.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.0.9]
## Changed
- Update to Kit 106.5

## [1.0.8]
### Fixed
- Fixed tests flakiness

## [1.0.7]
### Changed
- Changed repo link

## [1.0.6]
### Changed
- Update to Kit 106

## [1.0.5]
### Changed
- Set Apache 2 license headers

## [1.0.4] - 2024-03-14
### Fixed
- Returning early if there is no stage when creating light gizmos

## [1.0.3] - 2024-02-21
### Changed
- Moved e2e test to its own directory

## [1.0.2] - 2024-01-24
### Changed
- Improved listener and skip event that are not from a property

## [1.0.1] - 2023-12-09
### Added
- Improved light icons

## [1.0.0] - 2023-12-01
### Added
- The initial version
