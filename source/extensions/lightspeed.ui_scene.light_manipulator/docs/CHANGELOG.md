# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.3.8]
### Fixed
- Preserved selected-light manipulators and spotlight cones when hierarchy changes rebuild the viewport layer, including light restoration.

## [1.3.7]
### Fixed
- Kept light manipulators visible after the viewport is resized.

## [1.3.6]
### Fixed
- Stopped each light model's stage event observer explicitly on destroy and cleared its cached xform prim, instead of relying on the subscription handle being dropped.
- Made manipulator and model teardown release every handle even when an earlier step raises, so one failing handle can no longer strand a live stage event subscription.
- Logged light manipulator teardown failures instead of silently suppressing them.

## [1.3.5]
### Removed
- Removed screenshot-based light manipulator tests, reference images, and test display overrides.

### Added
- Added tests for light handles and spotlight cones through real viewport actions.

## [1.3.4]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.3.3]
### Fixed
- Released the stage event subscription and USD listener of each light model when its manipulator is destroyed. Before, each manipulator rebuild leaked models that handled every stage event for the rest of the session.

## [1.3.2]
### Fixed
- Used native light-selection membership instead of copying the selected-path list.

## [1.3.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.3.0]
### Added
- Spotlight cone wireframe for DiskLight and SphereLight manipulators when `shaping:cone:angle` is authored and < 90 degrees
- Inner-cone wireframe drawn when `shaping:cone:softness > 0`, matching Remix's penumbra geometry
- Cone visual extent auto-computed per light from a global display threshold setting (default 0.1 lux)
- Intensity-arrow visual length scales with the Cone Threshold preference so the arrow and cone wireframe lengths update together when the display threshold is adjusted
- Viewport Display dropdown (eye icon) -> `Custom Manipulators > Light Manipulator` submenu exposing Cone Threshold (lux), Cone Subdivisions, Outer Cone Color, and Inner Cone Color as persistent settings
- `ShapingMixin` exposes a `softness` item alongside `cone_angle`

### Changed
- Deferred spotlight cone manipulator geometry rebuilds until active Object Properties edits complete
- Skipped cone-capable light manipulator rebuilds after drag-end when no spotlight cone is authored
- Clarified spotlight cone brightness helper docs to avoid implying absolute luminance units
- Validated spotlight cone color settings before rebuilding cone geometry
- Selected cone-capable light manipulators update cone rendering immediately when shaping is authored
- Re-exported photometric helper functions from the package API

## [1.2.1]
### Fixed
- Bracketed interactive light manipulator drags with the shared USD notice coalescer so deferred UI listeners flush once after release

## [1.2.0]
### Changed
- Added persistent viewport toggles for light manipulator visibility and intensity controls
- Integrated the manipulator toggles into the unified viewport Lights menu
- Kept menubar and viewport-manipulator dependencies lazy or optional so isolated tests do not load Remix startup paths
- Added direct coverage and golden images for the new manipulator visibility states

## [1.1.5]
### Changed
- Applied new lint rules

## [1.1.4]
### Changed
- Modernize python style and enable more ruff checks

## [1.1.3]
### Changed
- Switched to ruff for linting and formatting

## [1.1.2]
## Fixed
- Cleanup unnecessary calls to hdremix selection class

## [1.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.0.7]
## Fixed
- Fixed crash when stage is not available

## [1.0.6]
## Changed
- Update to Kit 106.5

## [1.0.5]
### Fixed
- Fixed tests flakiness

## [1.0.4]
### Added
- Added light manipulator for CylinderLight

## [1.0.3]
### Changed
- Fixed test deps

## [1.0.2]
### Added
- Added light manipulator for SphereLight

## [1.0.1]
### Fixed
- Fixed dependencies

## [1.0.0]
### Added
- Added light manipulators for RectLight, DistantLight and DiskLight
