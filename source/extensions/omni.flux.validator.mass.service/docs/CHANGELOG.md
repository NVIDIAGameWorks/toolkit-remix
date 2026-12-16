# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.1.9]
### Changed
- README: the request fields are described for REST clients

## [2.1.8]
### Fixed
- Kept current-process ingests out of the undo history, where failing importer undos stalled later ingests. Undo recording pauses during such an ingest, and starting one clears redo

## [2.1.7]
### Changed
- Send the schema update test's request through the running REST server instead of `httpx`, which the prebundle no longer ships

## [2.1.6]
### Fixed
- Describe the ingestion schema update's JSON fields so MCP exposes the required request body without changing the REST payload format

## [2.1.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.1.4]
### Changed
- Modernize python style and enable more ruff checks

## [2.1.3]
## Fixed
- Fixed ValidationSchema error when multiple input files are provided

## [2.1.2]
## Fixed
- Fixed ValidationSchema to fix MCP missing reference issue

## [2.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [2.0.0]
## Changed
- Updated Pydantic to V2

## [1.1.2]
### Added
- Added tests for all mass validator service endpoints

## [1.1.1]
### Fixed
- Fixed tests flakiness

## [1.1.0]
### Changed
- Use generic factory instead of service-specific factory

## [1.0.0]
### Added
- Init commit.
