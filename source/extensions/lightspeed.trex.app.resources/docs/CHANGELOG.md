# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [1.32.1]
### Changed
- Removed the Stage Manager refresh rules for nickname property edits.

## [1.32.0]
### Added
- Added the JetBrains Mono Regular font and its license.

## [1.31.1]
### Removed
- Removed Job Details from the StageCraft layout. It opens floating at its default size from the Window menu.

## [1.31.0]
### Added
- Added Asset Modifiers and a docked Job Queue to the StageCraft layout, and the MDI `vector-square-edit` icon.

## [1.30.5]
### Added
- Added a `cube_subsets.usda` ingested test asset whose mesh binds its materials through GeomSubsets only.

## [1.30.4]
### Changed
- Limited the Stage Manager Categories tab top bar to Search and Additional Filters.
- Moved Asset State from the Stage Manager filter bar to the Additional Filters menu.

## [1.30.3]
### Changed
- Renamed the bundled Stage Manager ancestor policy to `allow_context_ancestors` while preserving the Skeleton
  interaction's explicit sparse-tree veto.

## [1.30.2]
### Added
- Added ComfyUI protocol, disconnected-state, and retarget icons and reorganized the TextureCraft layout used by AI Tools around Setup, Workflow, Job Queue, a full-height Job Details column, and Stage Manager submission.

### Changed
- Added shared job-queue icons and removed default Stage Manager references to the retired AI job action.

## [1.30.1]
### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [1.30.0]
### Added
- Added one shared texture conversion concurrency control to the material and model ingestion UIs; it updates `max_workers` for both `ConvertToDDS` and `ConvertToOctahedral`.

## [1.29.2]
### Fixed
- Kept Profiler menu entries visible when profiler extensions are enabled in the production app.

## [1.29.1]
### Changed
- REMIX-4628: Stage Manager `default_schema.json` Prims tab now ignores `/ProjectSettings` so project-scoped settings prims (e.g., `CameraClippingOverride`) do not appear in the scene tree.

## [1.29.0]
### Added
- Added a check icon for property transfer layer indicators.

## [1.28.10]
### Changed
- Moved packaging test fixtures into centralized application resources

## [1.28.9]
### Fixed
- Added custom tag collection and visibility force-refresh rules to every Stage Manager interaction that can filter by them

## [1.28.8]
### Fixed
- Fixed ingested asset metadata hashes to match LF-normalized USD fixtures

## [1.28.7]
### Added
- Added a centralized nested referenced light test project fixture

## [1.28.6]
### Fixed
- Loaded USD MDL support with Remix resources so Packman-provided core materials can resolve

## [1.28.5]
### Changed
- Added `CustomTagsFilterPlugin` to all Stage Manager tabs in the default schema (Prims, Meshes, Materials, Lights, Skeletons, Categories, Tags)

## [1.28.4]
### Changed
- Updated default layouts to use the `AI Tools (Experimental)` window title

### Removed
- Removed `ai_texture.json` validation schema

## [1.28.3]
### Added
- Added `open-in-browser` icon

## [1.28.2]
### Changed
- Updated Stage Manager schema for Remix interaction plugin proxies

## [1.28.1]
### Added
- Added AI Tools action widget to Stage Manager schema

## [1.28.0]
### Changed
- Changed AI Tools default layout

## [1.27.7]
### Changed
- Restored the Edit/Preferences menu item in the production menu filter.

## [1.27.6]
### Changed
- Removed deprecated `percent_available_core_usage` from the default Stage Manager schema to match the updated filtering API.

## [1.27.5]
### Changed
- Updated Stage Manager schema to use the lightspeed-specific `GeometryPrimsFilterPlugin` for the All Prims interaction

## [1.27.4]
### Changed
- Updated interactions to refresh on nickname change

## [1.27.3]
### Added
- Added nickname attribute to refresh rules for the Stage Manager
- Added italic font

## [1.27.2]
### Added
- Added pencil icon for edit actions

### Changed
- Aligned LogicGraphDeleteIcon for improved visual consistency

## [1.27.1]
### Fixed
- Fixed Logic Graph Editor window title to "Logic Graph"

## [1.27.0]
### Added
- Added Logic Graph dedicated layout configuration file
- Added Logic Graph Editor window to the default stagecraft layout

## [1.26.2]
### Changed
- Updated menubar_ignore so the Ov Property Window options is no longer visible

## [1.26.1]
### Changed
- Added styling for StagePrimPicker UI components

## [1.26.0]
### Added
- Added LogicGraphWidgetPlugin Widget to the Stage Manager via schema configuration

## [1.25.0]
### Added
- Added a central icon dictionary for the Stage Manager

## [1.24.0]
### Added
- Added DeleteRestoreAction Widget to the action column of the Stage Manager's Prims Page via schema configuration

## [1.23.2]
### Added
- Added filter svg icons
- Added `AdditionalFilterPlugin` to Stage Manager Schema

## [1.23.1]
### Changed
- Hidden Edit/Preferences menu item for streamlined interface

## [1.23.0]
### Added
- Added icons for the ComfyUI window

## [1.22.1]
### Changed
- Updated default layout configurations with graph editor window

## [1.22.0]
### Added
- Added new sidebar icons for workspace navigation (AI Tools, Home, Ingestion, Modding, Package Mod, Project Setup)
- Added default layout configurations for Home Page, IngestCraft, Packaging, StageCraft, and TextureCraft
- Added menubar filter configuration file for production-ready menu filtering

### Changed
- Updated menu-burger icon for improved visual consistency

## [1.21.0]
### Added
- Added search field to the all of the Stage Manager tabs

## [1.20.0]
### Added
- Added particle deletion icon

### Changed
- Change Actions column width to 120px to accommodate the new particle system action icon

## [1.19.0]
### Changed
- Added particle svg icon

## [1.18.0]
### Changed
- Show cameras in "All Prims" tab by default

## [1.17.2]
### Fixed
- Fixed location of deployed runtime to match docs and be available to users

## [1.17.1]
### Fixed
- Fixed Test assets too large to work without LFS

## [1.17.0]
### Added
- Added missing automodule directives for documentation

## [1.16.2]
### Changed
- Update final variables and resource locations for extension testing matrix (ETM) compliance

## [1.16.1]
### Changed
- Update variables and resource locations for extension testing matrix (ETM) compliance

## [1.16.0]
### Added
- Added material to `cube.usda`

### Changed
- Changed `project_example` to use `deps` instead of `.deps` dir

## [1.15.7]
### Added
- Added force refresh for categories on all Stage Manager tabs with mesh prims

## [1.15.6]
### Added
- Added Remix Categories action to the Categories tab
- Added new Remix Categories icons

## [1.15.5]
### Changed
- Stage Manager: Added LSS Materials Tab interaction plugin wrapper

## [1.15.4]
### Added
- Added ingested images to test project

## [1.15.3]
### Fixed
- Fixed the Mixed icon to be colorable in the styles

## [1.15.2]
### Fixed
- Added prim path that should be ignored in the Stage Manager schema

## [1.15.1]
### Changed
- Use updated scale attribute

## [1.15.0]
### Added
- Stage Manager: Added Materials Tab
- Added `circle-opacity.svg` icon to represent materials

## [1.14.2]
### Added
- Stage Manager: Added `force_refresh_rules` for the categories and custom tags tabs

## [1.14.1]
### Added
- Validation: Added default output directory endpoint for the contexts

## [1.14.0]
### Added
- Added an icon for project with no thumbnails

## [1.13.0]
### Added
- Stage Manager: Added a mesh/instance tab

### Changed
- Stage Manager: Changed the prims columns display names for consistency

## [1.12.0]
### Added
- Stage Manager: Added custom tags interaction tab
- Added Stage Manager icon for Custom Tags

## [1.11.0]
### Added
- Stage Manager: Added custom tags columns
- Added Stage Manager icons for Custom Tags

## [1.10.0]
### Added
- Stage Manager: Added a skeleton interaction tab
- Add skeleton related icons

## [1.9.1]
### Fixed
- conform disclosure icon meaning so down arrow means expanded

## [1.9.0]
### Added
- Added Timer Icon

### Fixed
- Fixed `ignore_prim_paths` for the lights interaction

## [1.8.0]
### Added
- Added IsCapture widget & filter to the AllPrims interaction

## [1.7.0]
### Changed
- Use added `context_filters` instead of hidden filters

### Fixed
- Fixed `ignore_prim_paths` missing a prim for updated filtering logic

## [1.6.10]
### Added
- Updated `default_schema` widget to include the `FocusInViewportActionWidgetPlugin`

## [1.6.9]
### Changed
- Updated `default_schema` widget to use renamed `IsVisibleActionWidgetPlugin`

## [1.6.8]
### Added
- Another image for testing

## [1.6.7]
### Added
- Mixed icon

## [1.6.6]
### Changed
- Updated `default_schema` filters

## [1.6.5]
### Added
- Added a capture icon (database)
- Added the capture state widget to the States column

### Changed
- Split the state column into States & Actions

## [1.6.4]
### Changed
- Ignore cameras prim paths in the stage manager schema

## [1.6.3]
### Added
- Added layer type for validation tests

## [1.6.2]
### Changed
- Added more interactions to the Stage Manager schema

## [1.6.1] - 2024-07-19
### Changed
- Changed `project_example` structure so that the assets are within the project

## [1.6.0]
### Added
- Added a default Stage Manager schema

## [1.5.2]
### Fixed
- Fix ingested asset hash

## [1.5.1]
### Added
- Categories icon

## [1.5.0] - 2024-04-23
### Added
- Teleport icon

## [1.4.1]
### Changed
- Set Apache 2 license headers

## [1.4.0] - 2024-03-12
### Changed
- Create the USD context if it doesn't exist

## [1.3.0] - 2023-09-11
### Changed
- Updated model/material ingestion schema for mass ingestion

## [1.2.0] - 2023-08-08
### Added
- New icons
- Updated model ingestion schema for new feature

## [1.1.0] - 2023-05-18
### Added
- Added data for ingestion

## [1.0.0] - 2023-05-18
### Added
- Created
