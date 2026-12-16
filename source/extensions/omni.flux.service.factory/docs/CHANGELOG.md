# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [3.1.0]
### Added
- A new endpoint version can replace endpoints with different operation IDs across router prefixes. HTTP 406 lists the paths that serve the requested version.

### Fixed
- `set_api_version` raises `ValueError` when `replaces` is not iterable.

## [3.0.0]
### Changed
- Replaced `fast-version` with the `versioning` module: requests default to the latest endpoint version, and older versions are deprecated.

## [2.0.4]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.0.3]
### Changed
- Applied new lint rules

## [2.0.2]
### Changed
- Modernize python style and enable more ruff checks

## [2.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.3.2]
## Changed
- update to use omni.kit.test public api

## [1.3.1]
### Fixed
- Fixed tests flakiness

## [1.3.0]
### Changed
- Use generic factory instead of service-specific factory

## [1.2.1]
### Fixed
- Fixed documentation

## [1.2.0]
### Added
- Added `validate_param` function to validate path parameters in a generic way using Pydantic models
- Added `describe_query_param` function to add a description to query parameters
- Added `APIRouter` to combine the Kit router with the fast_version router & allow versioning of endpoints

## [1.1.2]
### Changed
- Update deps

## [1.1.1]
### Changed
- Set Apache 2 license headers

## [1.1.0] - 2024-02-29
### Changed
- Force to use IP 127.0.0.1 by default

## [1.0.0] - 2023-11-20
### Added
- Created
