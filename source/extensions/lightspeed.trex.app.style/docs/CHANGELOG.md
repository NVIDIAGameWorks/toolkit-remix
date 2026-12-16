# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.0.0]
### Changed
- Moved prim name labels, nickname indicators, and inline editor styles into the app theme.

### Fixed
- Gave the ancestor prefix of a prim name its own font. Only the parts of the name that show a nickname are italic.

### Removed
- Removed `StringField::StageManagerTreeItemNoNickname`, `StringField::StageManagerTreeItemNickname`, and
  `StringField::StageManagerTreeItemEditable`. Use `Label::PrimName` and `Label::PrimNameWithNickname` for names.
  Use `Label::PrimNamePrefix` and `Label::PrimNamePrefixWithNickname` for ancestor prefixes.
  Use `StringField::PrimNameEditor` for the inline editor.

## [1.30.0]
### Added
- Added the `AddOnBadgeBuiltIn`, `AddOnBadgeInstalled`, and `AddOnBadgeAvailable` styles for the Add-Ons window status badges.
- Added the `Monospace` label style, which uses the JetBrains Mono font of the default resources extension.

## [1.29.1]
### Fixed
- Styled color-picker SVG handles, Current preview borders, and native Rectangle swatches with the application palette while retaining Kit ColorWidget styles for Gradient controls.

## [1.29.0]
### Added
- Added the bold `CellLabelBold` style for the Job Queue target count.
- Added the `QueueFooterBackground` style for the Job Queue summary row, matching the toolbar band.

## [1.28.0]
### Added
- Added the MDI vector-square-edit Asset Modifiers action style using the established neutral action palette.

## [1.27.4]
### Removed
- Removed the unused `WorkflowInputName` label style. ComfyUI workflow rows use the shared property label style.

## [1.27.3]
### Changed
- Centralized Curve Editor channel colors under semantic style names, with brighter selected RGB labels.

## [1.27.2]
### Added
- Added active and hovered link-icon styles for grouped transform editing.

## [1.27.1]
### Changed
- Changed the sectioned combo box section style: the name is smaller and faded, and a faded thin line runs beside it.

## [1.27.0]
### Added
- Added shared ComfyUI connection-banner styles for disconnected, connecting, connected, and error states.
- Added the MDI target retarget action style using the established neutral action palette.
- Added consistent hierarchical job-queue, details, log-viewer, Apply-mode, and action styles.
- Added shared styles for job queue controls and final-stack ComfyUI workflows.
- Added `StringField::LazyValue` for shared lazy-value field styling.

### Changed
- Used the standard application label style for Job Details metadata.

### Fixed
- Strengthened enabled, hovered, and active Apply/Decline colors while keeping unavailable actions in the shared faded-white disabled palette.

## [1.24.1]
### Changed
- Added a shared viewport background style for Kit 110 HdRemix fallback rendering.
- Updated extension metadata for Kit SDK 110 compatibility.
- REMIX-5117: Renamed `FloatSliderField*` style keys to `DragField*` - shared by both float and int drag delegates

### Fixed
- Restored TreeView header background styling so table headers match the dark panel theme on Kit SDK 110.

## [1.24.0]
### Added
- REMIX-4628: `ProjectOverrideActiveIndicator` named style for the gold "project-wide override is active" indicator dot, and `ProjectOverrideValueField` (no-hover variant of `PropertiesWidgetField`) for value fields inside project-override sections.

## [1.23.0]
### Added
- Added property transfer state indicator, disabled ellipsis, and disabled layer-label styles.

## [1.22.5]
### Changed
- Added brighter disabled ComboBox styling.

## [1.22.4]
### Changed
- Added `Label::FilterCheckboxLabel` style for brighter checkbox label text in the custom tags filter
- Added disabled-state styling for `Label::FilterSectionAction` bulk filter actions

## [1.22.3]
### Added
- Added `OpenInBrowser` icon style with default, hovered, and disabled states for the ComfyUI browser button
- Added Stage Manager tree item named styles for nickname and editable field states

## [1.22.2]
### Changed
- REMIX-5117: Renamed `FloatSliderField*` style keys to `DragField*` â€” shared by both float and int drag delegates

## [1.22.1]
### Added
- Added disabled state styles for `ArrowLeft` and `ArrowRight` image icons

## [1.22.0]
### Added
- Added `Rectangle::ColorGradientBarOverlay` and `ImageWithProvider::ColorGradientBar` styles for the `ColorGradientWidget`

## [1.21.4]
### Changed
- Removed the asterisk icon

## [1.21.3]
### Fixed
- REMIX-4810: Fixed ComboBox dropdown becoming see-through when the header item is hovered

## [1.21.2]
### Changed
- Modernize python style and enable more ruff checks

## [1.21.1]
### Added
- Added PropertiesPaneSelectionTreeFieldItem

## [1.21.0]
### Added
- Added Restore:disabled icon style

## [1.20.1]
### Changed
- Replaced StagePrimPickerItem Button styles with Label style (TreeView now handles hover/selection)

## [1.20.0]
### Added
- Added BackdropRenamePopup window and background styles

## [1.19.2]
### Added
- Added Edit icon styles for properties panel actions
- Added PropertiesWidgetValue label style

## [1.19.1]
### Added
- Added sidebar icons with hover, selected, and disabled states for Logic Graph button

## [1.19.0]
### Added
- Added styling for StagePrimPicker dropdown and field components

## [1.18.0]
### Added
- Added Logic Graph Icon to style so they can be used in the Stage Manager

## [1.17.0]
### Added
- Added left-aligned label style for SdfPathButton

## [1.16.0]
### Added
- Added styles for disabled state trashcan

## [1.15.0]
## Added
- Added styles for the new filter icons

## [1.14.0]
### Added
- Added styles for the ComfyUI window

## [1.13.1]
### Fixed
- Fixed module import to handle uninitialized Kit gracefully during docs build

## [1.13.0]
### Added
- Added styles for new sidebar navigation icons (Home, Project Setup, Modding, Package Mod, Ingestion, AI Tools)
- Added Background_GREY_26, Background_GREY_60, Background_GREY_50, and Color_WHITE_60 styles

### Changed
- Updated window shadow opacity for improved visual consistency

## [1.12.1]
### Added
- Added styles for top bar title in modding tabs

## [1.12.0]
### Added
- Added styles for the new particle system action icon

## [1.11.0]
### Added
- Added particle icon

## [1.10.2]
### Added
- Added hovered styles for the version labels

## [1.10.1]
### Fixed
- Fixed Test assets to large to work without LFS

## [1.10.0]
### Added
- Added missing automodule directives for documentation

## [1.9.1]
### Added
- Added white Remix Categories icon

## [1.9.0]
### Added
- Added styles for the updated properties panels ghost icons

## [1.8.5]
### Changed
- Update to Kit 106.5

## [1.8.4]
### Added
- Added missing `EyeOffDisabled` style

## [1.8.3]
### Added
- Added `Material` icon for the Stage Manager

## [1.8.2]
### Fixed
- Fixed styling for the layers panel

## [1.8.1]
### Fixed
- Fixed remix categories icon color

## [1.8.0]
### Added
- Added styles for the updated home page

## [1.7.1]
### Added
- Added hidden and shown icons for remix categories

## [1.7.0]
### Added
- Added Custom Tags styles for the Stage Manager virtual items

## [1.6.0]
### Added
- Added Custom Tags styles for the Stage Manager

## [1.5.1]
### Added
- Added remap skeleton button icon styles

## [1.5.0]
### Added
- Added CategoriesFrame ScrollingFrame style

## [1.4.2]
### Fixed
- conform disclosure icon meaning so down arrow means expanded

## [1.4.1]
#### Fixed
- Fixed tests flakiness

## [1.4.0]
### Added
- Added loading overlay styles
- Added Timer icon style

## [1.3.8]
### Added
- Added experimental feature style

## [1.3.7]
### Added
- Added missing style for Stage Manager Dome Lights

## [1.3.6]
### Added
- Added styling for the "Focus in Viewport" widget

## [1.3.5]
### Added
- Added styling for Stage Manager

## [1.3.4]
### Added
- Added Mixed style for Color and Slider widgets

## [1.3.3]
### Added
- Added Mixed style for PropertyFields

## [1.3.2]
### Added
- Added a style for the capture icon

## [1.3.1]
### Added
- Added static versions of the various light image styles

## [1.3.0]
### Added
- Added TransparentBackground style

## [1.2.3]
### Added
- Added styling for Categories Icon

## [1.2.2]
### Changed
- Changed repo link

## [1.2.1]
### Changed
- Update to Kit 106

## [1.2.0] - 2024-04-23
### Added
- Added styling for Teleport button

## [1.1.0] - 2024-04-02
### Added
- Added styling for FloatSliderField

## [1.0.1]
### Changed
- Set Apache 2 license headers

## [1.0.0] - 2024-02-28
### Added
- Created
