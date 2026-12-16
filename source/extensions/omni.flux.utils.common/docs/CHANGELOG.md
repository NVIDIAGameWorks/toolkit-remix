# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [5.2.0]
### Added
- Added `default_light_attributes()` with the light creator's new-light defaults

## [5.1.1]
### Changed
- Migrated deprecated event stream subscriptions to Events 2.0 (`carb.eventdispatcher`).

## [5.1.0]
### Added
- Added source-aware asset path resolution using the layer contributing an attribute's default value, preserving resolved identities and reporting unanchored relative paths.
- Added `EditResult` and the `EditResultType` enum to share accepted (default), clamped, rejected, and deferred outcomes between editor models and their callers.

## [5.0.0]
### Changed
- Changed `get_light_type()` to accept a USD prim and classify derived and versioned light schemas; renamed the existing string lookup to `get_light_type_from_type_name()` without changing its mappings.

## [4.4.0]
### Added
- Added `weak_callback()` for bound-method subscriptions that do not retain their owner.

## [4.3.0]
### Added
- Added `TaskTracker`, which runs at most one task per key and keeps the key taken until the task settles, even after cancellation.

## [4.2.0]
### Added
- Added the Remix Asset Modifiers context submenu labels.

## [4.1.0]
### Added
- Added `get_bound_material()`, which returns no material for a mesh whose faces are all bound through GeomSubsets

### Fixed
- `get_materials_from_prim_paths()` no longer returns the material a mesh fully covered by GeomSubsets inherits from its parent prim

## [4.0.1]
### Fixed
- Fixed `OmniUrl` JSON serialization with `serialize_as_any=True` on pydantic 2.12 and later

## [4.0.0]
### Added
- Added `WorkerYieldBudget` for cooperative GIL releases in synchronous worker loops.

### Removed
- Removed the adaptive task-partitioning API.

## [3.15.0]
### Added
- Added `path_utils.get_local_path` to convert a local path or `file://` URL to a filesystem path and return `None` for a remote URL.

## [3.14.4]
### Changed
- Updated `async_wrap` for Python 3.12 and extension metadata for Kit SDK 110 compatibility.

### Fixed
- Fixed adaptive task partitioning so overhead caps do not reduce task count below the configured minimum.

## [3.14.2]
### Changed
- Added an opt-in `create_folder_symlinks()` path replacement mode for validated link recreation.
- Added a shared link-path replacement confirmation check for safe prompt gating before replacement.
- Added junction-aware replacement so Windows junction links are removed without traversing their targets.

## [3.14.1]
### Added
- Added latest-progress worker helpers for long-running UI tasks.

## [3.14.0]
### Added
- Added shared scalar typing aliases for numeric property bounds and particle legacy helpers

## [3.13.3]
### Added
- Added `defer_usd_notices()` for scoped interactive USD notice coalescing

## [3.13.2]
### Added
- Added AI Tools menu items for job submission and layout switching.

### Changed
- Appended ellipses to submenu-style menu item labels.

## [3.13.1]
### Added
- Added `interactive_usd_notices` to coalesce per-stage `Usd.Notice.ObjectsChanged` traffic during interactive drags and flush deferred listeners once on release

## [3.13.0]
### Added
- Added `unique_prim_sequence()` for consistent last-occurrence USD prim dedupe with optional prototype normalization.

## [3.12.1]
### Fixed
- Added a `highlight` option to `open_file_using_os_default()` so callers can open a directory directly on Windows instead of always opening its parent and selecting it.

## [3.12.0]
### Added
- Added `AdaptiveTaskBudget` to compute adaptive task/chunk partitions for large background filtering workloads.

### Changed
- Added EMA-driven overhead tuning (`max_overhead_ratio` plus warmup gating) to stabilize task counts and reduce UI stutter under heavier predicate mixes.

## [3.11.0]
### Added
- Centralized OS drag-and-drop router (`WidgetDropRouter`) with `get_mouse_position` and `is_point_inside_widget` hit-testing utilities

## [3.10.1]
### Changed
- Applied new lint rules

## [3.10.0]
### Added
- Added `get_proto_from_prim()` utility to get the prototype prim for a given prim

## [3.9.0]
### Added
- Added `elide_path` utility and `ElideModes` enum for truncating path strings with configurable ellipsis placement

## [3.8.2]
### Changed
- Modernize python style and enable more ruff checks

## [3.8.1]
### Changed
- Switched to ruff for linting and formatting

## [3.8.0]
### Added
- Added `PRIM_NICENAME` and `RENAME_PRIM_NICENAME` and `REMOVE_PRIM_NICENAME` menu items for renaming prim nicknames

## [3.7.1]
### Changed
- Updated `is_broken_symlink()` to check for missing files when verifying broken symlinks

## [3.7.0]
### Added
- Added `get_prim_type_icons()` and `ICONS_SETTING_PATH` for centralized prim type icon mappings via extension.toml settings

## [3.6.0]
### Added
- Added MenuItem enums for Assign, Edit, Remove Remix Logic Graphs

## [3.5.1]
### Changed
- Refactored symlink utilities to `is_broken_symlink()` and `get_path_or_symlink()` for improved clarity

### Fixed
- Fixed Windows OSError when checking symlinks on non-reparse point directories and missing files.

## [3.5.0]
### Added
- Event now returns list of callback results for two-way communication

### Changed
- Improved Event and EventSubscription documentation

## [3.4.0]
### Changed
- Updated the `git` module to use PyGit2 instead of system Git

### Added
- Added many `git` utility methods

## [3.3.3]
### Changed
- Remove broken symlinks when creating symlinks
- Added `get_resolved_symlink` to check if a path is a broken symlink

## [3.3.2]
### Changed
- Remove broken symlinks when creating symlinks
- Added `is_a_broken_symlink` to check if a path is a broken symlink
- Modernize typing and minor cleanup

## [3.3.1]
### Added
- Added `MenuGroups` with IDs for all groups a Menu/Context Menu can have.

## [3.3.0]
### Added
- Added `version.py` module to get the app version and distribution

## [3.2.0]
### Added
- Added `get_git_branch` and `get_git_hash` functions as part of a new `git` module

## [3.1.1]
### Fixed
- Fixed Test assets to large to work without LFS

## [3.1.0]
### Changed
- Update the documentation for Pydantic V2 compatbility

## [3.0.0]
### Changed
- Updated Pydantic to V2

## [2.24.0]
### Added
- Added 'materials.py' utility module

## [2.23.1]
### Changed
- Changed `sudo` function to throw an exception when user declines UAC dialog

## [2.23.0]
### Added
- Added the `api` module to send HTTP requests

## [2.22.0]
### Added
- Added the ability for an OmniURL item to return the omni client entry

## [2.21.0]
### Changed
- Replaced Windows command for `open_file_using_os_default`

### Fixed
- Fixed missing function in `__all__`

## [2.20.0]
### Changed
- Simplified `sudo` function on Windows

## [2.19.1]
### Fixed
- Fixed tests flakiness

## [2.19.0]
### Added
- Added `lights` module to get a LightType enum from USD Lux light classes

## [2.18.0]
### Added
- Added the ability to write lists to metadata

## [2.17.0] - 2024-06-04
### Added
- Added `get_invalid_extensions()`

## [2.16.1]
### Changed
- Fixed docstring

## [2.16.0] - 2024-03-14
### Changed
- Made `omni.kit.window.file` an optional dependency and added fallback method

## [2.15.1]
### Changed
- Set Apache 2 license headers

## [2.15.0] - 2024-02-27
### Added
- Add `uac` and `symlink` utils

## [2.14.1] - 2024-02-09
### Added
- Add `limit_recursion` decorator used to limit recursive calls
- Add unit tests for `limit_recursion`
- Add `Serializer` object which acts as an interface and registry for custom serialization/deserialization routines
- Add unit tests for `Serializer`

## [2.14.0] - 2024-01-12
### Added
- `get_omni_prims()`: List of internal Omniverse Kit prims

## [2.13.0] - 2023-12-15
### Added
- `open_file_using_os_default()`: Open files in OS native programs

## [2.12.0] - 2023-12-06
### Changed
- Return the result of OmniUrl delete
- `write_file()`: check that we can write in the directory

## [2.11.0] - 2023-11-15
### Added
- Hash to OmniUrl

## [2.10.0] - 2023-10-31
### Added
- Add `decorators` utils
- Add `copy` feature for event

## [2.9.0] - 2023-10-23
### Added
- Add `get_udim_sequence()`, `is_udim_texture()`, `texture_to_udim()`

## [2.8.1] - 2023-10-10
### Added
- Extend OmniURL interface to support querying if path is a file or directory

## [2.8.0] - 2023-10-03
### Changed
- Raise `IOError` when there is a read error

## [2.7.0] - 2023-08-17
### Added
- Added `cleanup_file()`
- Added ability for `OmniUrl` to be used as a Pydantic Type

## [2.6.1] - 2023-08-04
### Fixed
- `--no-window` on the test

## [2.6.0] - 2023-06-09
### Added
- Added `get_new_hash()` and `deferred_destroy_tasks()`

## [2.5.2] - 2023-04-04
### Fixed
- Fix linux omniUrl tests

## [2.5.1] - 2023-03-29
### Fixed
- Fixe test dependency for ETM

## [2.5.0] - 2023-03-29
### Added
- Added OmniUrl to provide a pathlib like wrapper around Omni client urls

## [2.4.0] - 2023-03-27
### Added
- Added functions for hashing files and storing metadata adjacent to files.

## [2.3.0] - 2023-02-24
### Added
- improved cross platform compatibility of "is_absolute_path" in `path_utils`
- added unit test for "is_absolute_path"

## [2.2.0] - 2023-02-22
### Changed
- Changed test structure to match unit/e2e format

## [2.1.0] - 2023-02-08
### Added
- Add "read_file", "read_json_file", "write_file", "write_json_file" in `path_utils`

## [2.0.0] - 2023-01-17
### Added
- Add layer utils
- Add `__all__` attributes to all modules which might break some imports

## [1.2.0] - 2022-09-26
### Added
- Add path utils

## [1.1.1] - 2022-07-08
### Fixed
- Fix doc to generate docstring from `__init__`

## [1.1.0] - 2022-07-01
### Changed
- Centralize event and event subscription in utils common + format/lint

## [1.0.1] - 2022-06-15
### Changed
- Fixed icon path in build file

## [1.0.0] - 2022-06-13
### Added
- Init commit. Moved async_wrap from widget utils, created reset_default_attrs
