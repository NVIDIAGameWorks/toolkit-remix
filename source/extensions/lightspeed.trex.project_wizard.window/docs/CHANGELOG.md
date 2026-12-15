# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.3.0]
### Added
- Expose the existing wizard Cancel action and native window flags to workflow owners so required capture repair can require Cancel without changing normal Create or Open dismissal.

## [2.2.6]
### Fixed
- Fixed delayed Open-with-Capture feedback and repeated input with progress, duplicate-submit protection, failure recovery, and diagnostic logging.
- Kept project-loading feedback progressing through stage handoff and covered reopening a capture in one app session.

## [2.2.5]
### Changed
- Updated Project Wizard Create workflow coverage to exercise capture double-click as the primary action.

## [2.2.4]
### Changed
- Removed redundant Project Wizard lifecycle initialization.

## [2.2.3]
### Fixed
- Prevented completion subscribers from invalidating Project Wizard event dispatch when they unsubscribe.

## [2.2.2]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [2.2.1]
### Changed
- Added a progress popup while the wizard probes projects for RTX IO packages and broken references.
- Refined the RTX IO extraction prompt copy and action handling for open/edit flows.

## [2.2.0]
### Changed
- REMIX-5202: Skip redundant open_stage when project is already loaded and Pass payload through subscribe_wizard_completed to callers

## [2.1.7]
### Changed
- Modernize python style and enable more ruff checks

## [2.1.6]
### Changed
- Removed wizard window creation to avoid potential race conditions

## [2.1.5]
### Changed
- Simplified need_deps* methods to provide schema object directly

## [2.1.4]
### Changed
- Updated dependency from lightspeed.error_popup.window to omni.flux.utils.dialog

## [2.1.3]
### Changed
- Refactored wizard window creation to initialize during construction

## [2.1.2]
## Added
- Added a project path arg when getting the instance

## [2.1.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [2.1.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [2.0.2]
## Fixed
- Center the UAC dialog

## [2.0.1]
## Changed
- Update to Kit 106.5

## [2.0.0]
## Added
- Split the Project Wizard into multiple wizards (Open & Create)

## [1.2.5]
## Changed
- update to use omni.kit.test public api

## [1.2.4]
### Fixed
- Fixed tests flakiness

## [1.2.3]
### Changed
- Changed repo link

## [1.2.2]
- Use updated `lightspeed.layer_manager.core` extension

## [1.2.1]
### Changed
- Update to Kit 106

## [1.2.0] - 2024-04-12
### Changed
- Now has a single global instance initialized and destroyed in `extension.py`
- Hide and show wizard functionality driven by file picker open and close events

## [1.1.1]
### Changed
- Set Apache 2 license headers

## [1.1.0] - 2024-02-26
### Added
- Show a message that UAC will run

## [1.0.1] - 2023-09-06
### Fixed
- Fixed tests for updated setup page

## [1.0.0] - 2023-05-18
### Added
- Created
