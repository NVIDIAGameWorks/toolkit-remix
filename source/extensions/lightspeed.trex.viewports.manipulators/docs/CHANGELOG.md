ï»¿# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.7.5]
### Fixed
- Ignored the result of a viewport pick request that HdRemix completes after the viewport is destroyed.

## [1.7.4]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.7.3]
### Fixed
- Released owned transform manipulators and models when viewport layers are removed.

## [1.7.2]
### Fixed
- Kept camera pointer drags moving beyond screen edges by using native cursor capture and restoring the prior cursor mode afterward.
- Avoided restoring an unknown cursor mode when reading the native cursor mode fails at drag start.
- Preserved the original cursor mode when another camera drag starts before cursor cleanup.

## [1.7.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.
- Restored the direct utilities dependency required by viewport camera and navigation helpers.

### Fixed
- Kept Remix selection highlighting responsive while HdRemix finishes initializing.
- Kept viewport manipulator extension tests headless while preserving light-gizmo selection coverage.

## [1.7.0]
### Changed
- Disabled tumble and look gestures for pseudo-orthographic perspective inspection cameras so navigation pans and zooms smoothly
- Redirected camera manipulator gestures from the capture game camera to the perspective camera before movement, canceling safely if the redirect fails
- Keep pseudo-orthographic perspective inspection cameras locked to their Top, Front, or Right axis during viewport gestures

## [1.6.6]
### Fixed
- Mark viewport prim and camera interactions as active so dependent property panels can defer refresh until release

## [1.6.5]
### Fixed
- Preserved viewport selection merge order across reset, merge, and invert picking modes so multi-selection defaults stay stable downstream

## [1.6.4]
### Changed
- Applied new lint rules

## [1.6.3]
### Changed
- Modernize python style and enable more ruff checks

## [1.6.2]
### Changed
- Switched to ruff for linting and formatting

## [1.6.1]
## Changed
- Skip Broken Unit Test. Moved the skip from extension.toml to the test file

## [1.6.0]
## Changed
- Generalized viewport gizmo selection to support particles

## [1.5.1]
## Fixed
- Remove unused dependency

## [1.5.0]
## Fixed
- Use non-legacy manipulators

## [1.4.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.4.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.3.6]
## Changed
- Update variables and resource locations for extension testing matrix (ETM) compliance

## [1.3.5]
## Changed
- Increase delay time to fix flaky test

## [1.3.4]
## Changed
- Update to Kit 106.5

## [1.3.3]
## Changed
- update to use omni.kit.test public api

## [1.3.2]
### Fixed
- Fixed tests flakiness

## [1.3.1]
### Fixed
- Fixed tests

## [1.3.0]
### Changed
- Switch back to the legacy manipulator

## [1.2.4]
### Changed
- Update to Kit 106

## [1.2.3] - 2024-01-05
### Changed
- OM-122163: Upgrade manipulator to adopt omni.kit.manipulator.prim renaming

## [1.2.2]
### Changed
- Set Apache 2 license headers

## [1.2.1] - 2024-03-22
### Changed
- Moved HdRemix related functionality and settings to the corresponding 'lightspeed.hydra.remix.core' extension

## [1.2.0] - 2024-01-19
### Added
- GPU-based mesh selection and highlighting via HdRemix, dxvk-remix
  for better performance compared to the original, Hydra Engine approach
- A setting to switch between GPU-based and Hydra Engine select / highlight

## [1.1.0] - 2023-12-11
### Added
- Global selection manager

## [1.0.0] - 2023-05-18
### Added
- Created
