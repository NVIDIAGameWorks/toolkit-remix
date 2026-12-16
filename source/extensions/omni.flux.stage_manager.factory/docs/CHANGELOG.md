# Changelog
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [9.0.0]
### Added
- Added view filters for canonical tree rows and combined them with context filters in proxy projection.

### Changed
- Sort grouped trees by the rendered row label.
- Renamed the prepared name accessors to `relative_unique_stage_name` and `prepare_relative_unique_stage_name()`.
- `filter_items_by_category()` accepts prepared context predicates grouped by category.

### Fixed
- Reject view filters in context filter fields in the base interaction validator.

### Removed
- Removed `display_name_ancestor` from `StageManagerTreeItem`. Rows use `prefix_depth` to select a prefix.

## [8.0.0]
### Changed
- `StageManagerTreeItem.build_widget` builds the name field from `omni.flux.prim_name.widget`.
- `StageManagerTreeItem.build_widget` takes the USD context name and gives it to the name field.

### Removed
- Removed the nickname API from `StageManagerTreeItem`. Use `omni.flux.prim_name.core` for display and edit actions.

## [7.1.0]
### Added
- Added a pure, overridable action-item query using filtered model selection and optional row-only targeting.

### Changed
- Tightened selection-preservation assertions and removed mock-only action-query coverage.

## [7.0.2]
### Changed
- Exposed interaction Select All behavior for app shortcuts and removed the tree-local Ctrl+A listener.

## [7.0.1]
### Added
- Added Ctrl+A selection for selectable prim rows retained by the active Stage Manager tab and user filters,
  including hierarchy parents and collapsed descendants.

## [7.0.0]
### Added
- Added typed, refresh-owned display-name and group-membership preparation to `StageManagerItem`.
- Added a tree-model capability for declaring whether context ancestors are required.

### Changed
- Renamed the interaction ancestor policy from `include_invalid_parents` to `allow_context_ancestors` and combined it
  with each tree model's requirement during context preparation.
- Extended filter predicate builders with cooperative context-refresh cancellation and prepared display names before
  sparse context culling.
- Eliminated redundant per-item work, published visible-row counts, and consolidated filtering and tree preparation into
  cooperatively paced worker transactions.

## [6.0.0]
### Changed
- Improved Stage Manager filter responsiveness with stable proxy hierarchies while preserving selection and expansion.
- Renamed the refresh-local filter predicate builder contract to `build_filter_predicate()`.

## [5.0.1]
### Fixed
- Allow Stage Manager listener callbacks to unsubscribe safely while an event is being dispatched.

## [5.0.0]
### Added
- Added duplicate-aware path/hash indexes and `clear_items()` support for immediate, state-preserving tab refreshes.
- Added configured-sampling refresh telemetry with before/after filter counts from visible context/filter requests through post-refresh selection framing.

### Changed
- Moved context traversal, filtering, tree construction, and indexing into cancellable worker phases while keeping publication and UI work on the main thread.
- Made refresh state local to each worker, skipped inactive filter work, and rejected stale results.
- Moved context collection into the interaction pipeline and expansion restoration into the scrolling widget; live interaction selection is reapplied after publication.
- Updated extension contracts to use the `selection` property, filter-plugin registration, `prepare_filter_predicate()`, `set_context_items()`, and `_build_items(items, cancel_event)`.

### Fixed
- Cancel superseded context requests before their initial frame can publish stale data, while allowing user-filter
  refreshes to proceed during delegate-only redraws.
- Preserve explicit refresh-task cancellation, stop active model workers before destruction, and allow immediate
  reactivation to schedule queued context work.

### Removed
- Removed `debounce_frames`, `StageManagerItem.tree_item`, model-side context collection, and legacy selection/predicate APIs.

## [4.12.4]
### Fixed
- Preserve Stage Manager tree selection across refreshes when selected prims are rebuilt.

### Changed
- Updated extension metadata for Kit SDK 110 compatibility.

## [4.12.3]
### Added
- Added `StageManagerFilterPlugin.filter_active` so filters can report whether they can affect the item set
- Included `StageManagerFilterPlugin.filter_active` in filter model serialization so modified-state checks can inspect it

### Fixed
- Fixed Stage Manager category filtering running inactive no-op filter predicates
- Fixed Stage Manager category filtering to skip inactive filters through `filter_active`

## [4.12.2]
### Added
- Add `FilterCategory.TAGS` for tag/label-based filters distinct from prim-type filters
- Added shared OR-category semantics for `FilterCategory.TAGS`
- Added `clear_subscriptions` hook to `StageManagerFilterPlugin` and `on_hidden` to `StageManagerInteractionPlugin`

### Fixed
- Fixed null telemetry guard in `StageManagerTreeModel.refresh_filtered_items`

## [4.12.1]
### Added
- Added `NONE` data type wildcard support for context/listener compatibility checks.

## [4.12.0]
### Added
- Added unit coverage for `StageManagerUtils.filter_items`, including a regression guard that asserts partitioned chunked executor dispatch.

### Changed
- Updated `filter_items` to use adaptive chunk partitioning from `AdaptiveTaskBudget`, preserving refresh wins while improving frame pacing under large filter loads.

### Removed
- Removed `max_workers` from `StageManagerUtils.filter_items`; worker scheduling is now managed internally by `AdaptiveTaskBudget`.
- Removed `percent_available_core_usage` from `StageManagerInteractionPlugin` and dropped `set_max_workers` from `StageManagerTreeModel`.

## [4.11.0]
### Added
- REMIX-4575: Added `selection` property and `set_selection` method to `StageManagerTreeModel` to store live tree selection state in the model

## [4.10.2]
### Fixed
- REMIX-5078: Fixed crash when building tree item widgets with expired prims after delete or restore

## [4.10.1]
### Changed
- Applied new lint rules

## [4.10.0]
### Added
- Added `filter_items_by_category` method to layer filter predicates

## [4.9.3]
### Changed
- Removed unnecessary string-quoted type annotation

## [4.9.2]
### Changed
- Using a shared string field for the nickname in the Stage Manager

## [4.9.1]
### Changed
- Modernize python style and enable more ruff checks

## [4.9.0]
### Added
- Added `_build_item()` factory method to `StageManagerTreeModel` for item creation

### Changed
- Enabled `frame_selection=True` in `ScrollingTreeWidget` initialization for automatic expansion/scroll behavior
- Moved expansion state management from `StageManagerInteractionPlugin` to `ScrollingTreeWidget`
- Removed manual expansion state tracking (`_item_expansion_states`, `_update_expansion_states_deferred`)
- Simplified `StageManagerTreeItem` by delegating `parent`/`children` management to base class
- Removed `add_child()` method in favor of direct `parent` property assignment
- Changed `_build_items()` to use `_build_item()` for item creation

## [4.8.1]
### Changed
- Switched to ruff for linting and formatting

## [4.8.0]
### Added
- Added a nickname attribute to the tree items

## [4.7.0]
### Changed
- Refactored `StageManagerInteractionPlugin` to use the new `ScrollingTreeWidget` component
- Decoupled scroll-frame and tree-view coordination logic into a reusable widget

## [4.6.0]
### Fixed
- Fixed stage manager not properly framing viewport selected items in the Skeleton Window

## [4.5.1]
### Added
- Added a delay to the refresh function to ensure the items are rendered before the refresh is called

## [4.5.0]
### Added
- Added `find_items_async` method to `StageManagerTreeModel` for non-blocking item searches
- Added `_is_expansion_task_cancelled` property for expansion task cancellation checks

### Changed
- Improved `_update_expansion_states_deferred` to run `items_dict` building in a background thread

## [4.4.0]
### Added
- Added `additional_filters` to the interaction plugins

## [4.3.1]
### Fixed
- Fixed stage manager not scrolling to the previous scroll position correctly

## [4.3.0]
### Added
- Refactor to expose `StageManagerFactory`
- Add `StageManagerMenuMixin`

## [4.2.0]
## Added
- Added a `cleanup` pattern to the stage manager context and listener plugins

## Fixed
- Fixed stage manager not refreshing to USD Notices

## [4.1.1]
## Added
- Integrating Omniverse Context Menu in the Stage Manager

## [4.1.0]
## Added
- Added telemetry to the stage manager refresh function

## [4.0.1]
## Fixed
- Fixed Test assets to large to work without LFS

## [4.0.0]
## Changed
- Updated Pydantic to V2

## [3.6.2]
### Changed
- Removed a refresh call back to the interaction plugin

## [3.6.1]
### Added
- Added a refresh call back to the interaction plugin

## [3.6.0]
### Added
- Added `sort_items()` to `StageManagerTreeModel`
- Exposed `display_name_ancestor` as a property for `StageManagerTreeItem`

## [3.5.1]
## Changed
- Update to Kit 106.5

## [3.5.0]
### Added
- Added the ability for tree items to define their own `build_widget` method
- Added `display_name_ancestor` to the tree items constructor
- Added `get_unique_names` method to the Stage Manager Utils

## [3.4.0]
### Added
- Added the ability to cap the number of workers used for filtering

### Changed
- Force delegates to redraw on window resize
- Added a short delay between showing the loading screen and processing the context items to ensure the screen is displayed correctly

### Fixed
- Fixed Vertical Spacers in the interaction plugin tree UI

## [3.3.0]
### Changed
- Refactored row background to use a TreeView instead of a VStack

## [3.2.0]
## Added
- Added a `is_child_valid` method that is distinct from `is_valid` to tree items
- Added a `include_invalid_parents` option to the interaction plugin schema

## Changed
- Renamed `internal_filters` to `internal_context_filters` in the interaction plugin
- Renamed `filter_predicates` to `user_filter_predicates ` in the interaction plugin

## [3.1.1]
### Fixed
- Fixed tests flakiness

## [3.1.0]
### Added
- Added `debounce_frames` field for interaction plugins to debounce the item refresh function overloads
- Added `_queue_update` method to the interaction plugin to queue an update with debouncing

### Removed
- Removed `_queue_update_context_items`.

## [3.0.0]
### Added
- Added a loading overlay when the interaction plugin data is loading

### Changed
- Use asynchronous data filtering and refreshing methods in the interaction plugin
- Use flat list to represent the StageItems instead of a recursive tree
- Changed filtering to be threaded & async to avoid locking up the UI and parallelize work
- Changed the Tree Plugins `_build_items` and `_build_item` methods to use the flat list instead of the tree structure

## [2.0.2]
### Fixed
- Fixed the `filter_items` method from the `StageManagerUtils` that didn't use filtered children

## [2.0.1]
### Changed
- Added the ability to interaction plugins' `_update_expansion_states_deferred` method to not scroll to item on invocation

## [2.0.0]
### Added
- Introduced new `StageManagerItem` dataclass to transfer data between the context and interaction/tree/filter plugins
- Added `context_filters` to the interaction plugin
- Added a `_context_items_changed` event to the interaction plugin
- Added a 2-pass pipeline for data filtering (context filtering & user-filtering)
- Added `_build_items` and `_build_item` methods to the tree plugin to customize how items are refreshed

### Changed
- Moved `tree` definition from the schema to an abstract property in the interaction plugin
- Renamed `required_filters` to `internal_filters` in the interaction plugin
- Moved the tree refresh call to the `_context_items_changed` listener of the interaction plugin
- Simplified the alternating colors drawing logic in the interaction plugin
- Centralized the refresh logic in the tree plugin
- Filtering is now down in an upside-down manner to make sure we keep parent prims that have valid children

### Fixed
- Added missing `@omni.usd.handle_exception` decorators to the interaction plugin
- Fixed bugs hidden by the missing decorators
- Fixed circular imports due to absolute import paths

## [1.6.1]
### Added
- Added auto scroll to selection functionality

## [1.6.0]
### Added
- Added the ability to left-align column titles

### Changed
- Made the background of the interaction plugin tree alternating colors
- Bubble the `_item_clicked` event in the delegate when the widgets trigger the event

## [1.5.0]
### Changed
- Refresh interaction plugin widgets on tree model item changed
- Renamed `build_result_ui` to `build_overview_ui`

## [1.4.0]
### Added
- Added the ability to deactivate interaction plugins for performance optimizations

## [1.3.0]
### Added
- Added listener plugins

### Changed
- Changed the `GENERIC` data type to `NONE`

## [1.2.0]
### Changed
- Split context plugins setup between `setup()` and `get_items()`
- Add the ability not to display filters
- Changed interactions to not have `context_filters` separate from `filters`
- Centralized compatibility check for interaction plugins
- Filter context items at the interaction-level while allowing tree models to also filter afterwards (for recursive item creation)

## [1.1.1]
### Changed
- Added the ability to set the context from the core to the interaction plugin

### Fixed
- Fixed model serialization

## [1.1.0]
### Changed
- Implemented plugin base classes

## [1.0.0]
### Added
- Created
