# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.3.7]
### Fixed
- Fixed the tracebacks logged when the mod layer is muted: the edit target stays where it is instead of switching to the muted mod layer

## [1.3.6]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [1.3.5]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.3.4]
### Changed
- Updated LayerManagerCore calls

## [1.3.3]
### Changed
- Applied new lint rules

## [1.3.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.3.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.3.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.2.2]
- Use updated `lightspeed.layer_manager.core` extension

## [1.2.1]
### Changed
- Update to Kit 106

## [1.2.0]
### Changed
- Monkey patch `Usd.EditContext` for ignore switch when `Usd.EditContext` is used

## [1.1.2]
### Changed
- Set Apache 2 license headers

## [1.1.1] - 2024-02-02
### Changed
- Make warning less annoying. Only show notification for sub-mods.

## [1.1.0] - 2024-02-02
### Changed
- Code cleanup
- Add the ability to grab a non-default context name via settings

## [1.0.0] - 2023-10-10
### Changed
- Code cleanup

## [0.1.0] - 2021-11-12
### Added
- Created
