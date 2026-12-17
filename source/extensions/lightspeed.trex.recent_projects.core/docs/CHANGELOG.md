# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.3.0]
### Added
- Added the `app_name_override` setting, so an app can share another Toolkit app's recent projects; the headless Toolkit shares the windowed one's

## [1.2.0]
### Added
- Added listing the recent projects whose files still exist, newest first

### Fixed
- Adding a project to a full recent list keeps the newest projects instead of dropping the one just added

## [1.1.6]
### Changed
- Cache successful recent project validation results in `recent_saved_file.json` using file fingerprints while retrying invalid entries.
- Include recent-entry game and capture metadata in schema-2 validation cache inputs.
- Save recent-project data through a same-directory temporary file and atomic replacement.

## [1.1.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.1.4]
### Changed
- Use `is_layer_from_capture` path-based detection in `get_path_detail` to identify and skip opening capture sublayers

## [1.1.3]
### Changed
- Hardened file validation: added `UsdFileSignature` enum for magic-byte checks, per-sublayer path resolution and validation in `get_path_detail`, `OSError` guards in `save_recent_file`, backup-on-corrupt logic in `get_recent_file_data`, and a unified `_validate_usd_layer` helper

## [1.1.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.0.0]
### Added
- Init commit
