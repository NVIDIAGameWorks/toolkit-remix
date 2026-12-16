# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.5.0]
### Added
- Added `Setup.is_undo_history_held` and subscriptions for the start and end of an undo-history hold.

## [1.4.0]
### Added
- Added `Setup.get_stage_units`, which returns the meters in one stage unit, as the game draws the project, and the up axis

## [1.3.0]
### Added
- Added `Setup.holding_undo_history()`: while it holds the undo history, `Setup.undo` and `Setup.redo` raise `UndoHistoryHeldError` and change nothing
- Added `has_dirty_layers` (layers only, for auto-save), `has_unsaved_changes` (layers or Kit's pending-edit flag, for project switches) and an awaitable project save
- Added `outlast_cancellation`: waits for a task until it is done, however often the wait is cancelled, and logs the task's failure
- Added `Setup.wait_for_mute_records`: waits until Kit has written each layer's mute into the root layer, at most 5 seconds

### Changed
- `Setup.undo` and `Setup.redo` take a number of steps and return how many they applied

## [1.2.3]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.2.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.2.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.2.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.1.1]
### Changed
- Changed repo link

## [1.1.0]
### Removed
- Removed duplicate function from `lightspeed.layer_manager.core`

## [1.0.2]
### Changed
- Update to Kit 106

## [1.0.1]
### Changed
- Set Apache 2 license headers

## [1.0.0] - 2024-02-28
### Added
- Created
