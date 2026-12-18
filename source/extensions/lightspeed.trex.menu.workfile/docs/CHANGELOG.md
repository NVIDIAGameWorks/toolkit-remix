# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.8.1]
### Changed
- The Agentic Remix prompt installs the in-game overlay (ARC) from the first page in the `agentic_remix_arc_urls` setting that opens, which replaces `agentic_remix_arc_url`. The agent checks the pages before it clones, because git asks for a GitHub sign-in at a repository that doesn't exist

## [1.8.0]
### Added
- The Agentic Remix add-on builds a setup prompt from the open project, with checkboxes for the in-game overlay (ARC) and ComfyUI. The agent also turns on the view tools in the game's `rtx.conf`, and tells the user to update a game runtime older than 1.7
- The Agentic Remix add-on has a link that shows the headless Toolkit, which uses less VRAM, in File Explorer

### Changed
- The prompt box scrolls, so an add-on's description and checkboxes stay in view, and the Add-Ons window is larger
- Every link in the Add-Ons window and in the Agentic Remix setup prompt comes from a setting of this extension

## [1.7.0]
### Added
- Added the `Add-Ons` menu with one entry for each add-on: Agentic Remix and the ACE Mod Kit. Each entry opens the Add-Ons window, which shows the state of each add-on, links to its setup page, and copies a starter prompt filled from the open project

## [1.6.0]
### Changed
- Replaced the deprecated app-ready event subscription and menu callbacks with Events 2.0 and actions.

## [1.5.4]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.5.3]
### Fixed
- Fixed duplicate Undo/Redo menu hotkeys so a single shortcut press no longer triggers two operations

## [1.5.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.5.1]
### Fixed
- Fixed save dialog error

## [1.5.0]
### Changed
- Migrated from custom burger menu to standard Kit menubar integration
- Menu items now appear in File, Edit, and Help menus

### Removed
- Removed burger menu UI and delegate
- Removed obsolete burger menu tests

## [1.4.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [1.4.0]
## Changed
- Update the documentation for Pydantic V2 compatbility

## [1.3.0]
## Changed
- Rename Experimental Features to Optional Features

## [1.2.1]
## Changed
- Update to Kit 106.5

## [1.2.0]
### Changed
- Removed the "Reload Last Stage" entry
- Renamed "Unload Stage" to "Close Project"

## [1.1.2]
### Fixed
- Fixed tests flakiness

## [1.1.1]
### Changed
- Rename `Feature Flags` to `Experimental Features`

## [1.1.0]
### Added
- Added `Feature Flags` entry to the menu

## [1.0.5] - 2024-08-13
### Added
- Added "unload stage" and "reload last stage" menu items

## [1.0.4]
### Changed
- Changed repo link

## [1.0.3]
### Changed
- Update to Kit 106

## [1.0.2]
### Changed
- Set Apache 2 license headers

## [1.0.1] - 2024-03-13
### Changed
- Moved e2e test to its own directory

## [1.0.0] - 2024-02-28
### Added
- Created
