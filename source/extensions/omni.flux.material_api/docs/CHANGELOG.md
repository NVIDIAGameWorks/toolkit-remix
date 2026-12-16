# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [0.3.2]
### Fixed
- Create the USD resolver at startup before the MDL backend, so the material library's background preload cannot deadlock the app by creating it while a Python call waits for it.

## [0.3.1]
### Fixed
- Initialize the MDL backend during extension startup before dependent material consumers run.

## [0.3.0]
### Added
- Added optional per-refresh reuse of parsed shader metadata.

## [0.2.5]
### Changed
- Updated Sdr shader metadata lookups for Kit SDK 110's USD API.
- Updated extension metadata for Kit SDK 110 compatibility.

## [0.2.4]
### Changed
- Applied new lint rules

## [0.2.3]
### Changed
- Modernize python style and enable more ruff checks

## [0.2.2]
### Changed
- Switched to ruff for linting and formatting

## [0.2.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [0.2.0]
## Added
- Added missing automodule directives for documentation

## [0.1.2]
## Fixed
- Fixed issue where mdl description with apostrophes would not be escaped and break data formatting

## [0.1.1]
## Changed
- tweaked "IsHidden" behavior to only count "hidden" metadata and not "unused"

## [0.1.0]
### Added
- Created. Extracted python api from omni.kit.property.materials-1.10.17 + omni.kit.property.usd-4.2.16.
